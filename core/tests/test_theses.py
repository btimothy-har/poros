"""Theses, their claims and the verdicts: through the API, with the pass of a turn, and what the
database holds to."""

import json
from datetime import UTC, datetime, timedelta
from io import StringIO
from typing import Any

import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import Client

from poros.thinking import theses
from poros.thinking.models import Claim, Thesis, Verdict
from poros.warehouse.identity.models import Security
from tests.conftest import InTurn

# A morning in New York, where the day is the same.
WRITTEN = datetime(2027, 1, 4, 15, tzinfo=UTC)
# The claims' first due day has ended in New York.
LATER = datetime(2027, 1, 6, 15, tzinfo=UTC)
CLAIMS = [
    {"statement": "Invented 1", "due": "2027-01-05", "probability": "0.65"},
    {"statement": "Invented 2", "due": "2027-03-31", "probability": "0.5"},
    {"statement": "Invented 3", "due": "2028-01-05", "probability": "0.0001"},
]
THESIS = {"security": 1, "view": "An invented view", "wrong_if": "Invented", "claims": CLAIMS}
RULING = {"outcome": "came_true", "evidence": "Invented evidence"}


class Clock:
    now = WRITTEN


@pytest.fixture(autouse=True)
def clock(db: None, monkeypatch: pytest.MonkeyPatch) -> Clock:  # noqa: ARG001
    for number in (1, 2):
        Security.objects.create(id=number, admitted_at=WRITTEN)
    clock = Clock()
    monkeypatch.setattr(theses, "now", lambda: clock.now)
    return clock


def post(agent: Client, path: str, body: object) -> tuple[int, Any]:
    answer = agent.post(f"/seats/{path}", body, content_type="application/json")
    return answer.status_code, answer.json()


def listed(agent: Client, query: str = "") -> list[Any]:
    found: list[Any] = agent.get(f"/seats/theses{query}").json()
    return found


def written(in_turn: InTurn, **changes: object) -> Thesis:
    """A thesis that the seat `writer` handed in, in a turn of its own."""

    def act(agent: Client) -> None:
        assert post(agent, "theses", THESIS | changes)[0] == 201

    in_turn("writer", act)
    return Thesis.objects.latest("id")


def test_a_thesis_comes_back_in_the_list_of_its_seat_and_of_no_other(in_turn: InTurn) -> None:
    thesis = written(in_turn)
    lists: list[list[Any]] = []
    in_turn("writer", lambda agent: lists.append(listed(agent)))
    in_turn("other", lambda agent: lists.append(listed(agent, "?replaced=true")))
    numbers = [claim.id for claim in Claim.objects.order_by("id")]
    own = {
        "id": thesis.id,
        "written_at": "2027-01-04T15:00:00Z",
        "turn_id": thesis.turn_id,
        "replaces": None,
        "replaced_by": None,
        "claims": [
            {"id": number, "verdict": None, **claim}
            for number, claim in zip(numbers, CLAIMS, strict=True)
        ],
    }
    assert lists == [[THESIS | own], []]


def with_second(**changes: str) -> dict[str, object]:
    return {"claims": [CLAIMS[0], CLAIMS[1] | changes]}


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"claims": []}, "1 to 10 claims, and this one 0", id="no claim"),
        pytest.param({"claims": CLAIMS[:1] * 11}, "1 to 10 claims, and this one 11", id="eleven"),
        pytest.param(with_second(due="2027-01-04"), "claim 2 is due on 2027-01-04", id="today"),
        pytest.param(with_second(due="2028-01-06"), "over 366 days after today", id="too far"),
        pytest.param(with_second(due="2027-02-30"), "due date of claim 2", id="no such day"),
        pytest.param(with_second(probability="0"), "probability of claim 2", id="0"),
        pytest.param(with_second(probability="1"), "probability of claim 2", id="1"),
        pytest.param(with_second(probability="0.0"), "probability of claim 2", id="0.0"),
        pytest.param(with_second(probability="1.0"), "probability of claim 2", id="1.0"),
        pytest.param(with_second(probability="0.5x"), "probability of claim 2", id="0.5x"),
        pytest.param({"security": 3}, "security 3 is not admitted", id="not admitted"),
        pytest.param({"view": "x" * 10_001}, "a view has 10,000", id="long view"),
        pytest.param({"wrong_if": "x" * 2_001}, "prove it wrong has 2,000", id="long wrong_if"),
        pytest.param(
            with_second(statement="x" * 501), "statement of claim 2 has 500", id="long statement"
        ),
    ],
)
def test_a_thesis_that_breaks_a_rule_is_refused_whole_and_told_which(
    in_turn: InTurn, changes: dict[str, object], reason: str
) -> None:
    answers: list[tuple[int, Any]] = []
    in_turn("writer", lambda agent: answers.append(post(agent, "theses", THESIS | changes)))
    [(status, said)] = answers
    assert status == 422
    assert reason in said["detail"]
    assert not Thesis.objects.exists()
    assert not Claim.objects.exists()


def test_a_replaced_thesis_leaves_the_list_and_its_claims_are_still_ruled_on(
    in_turn: InTurn, clock: Clock
) -> None:
    old = written(in_turn)
    new = written(in_turn, replaces=old.id)
    claim = Claim.objects.filter(thesis=old).earliest("id")
    clock.now = LATER
    in_turn("judge", lambda agent: post(agent, f"claims/{claim.id}/verdict", RULING))

    def act(agent: Client) -> None:
        assert [thesis["id"] for thesis in listed(agent)] == [new.id]
        first, second = listed(agent, "?replaced=true")
        assert (first["id"], first["replaced_by"], second["replaces"]) == (old.id, new.id, old.id)
        assert first["claims"][0]["verdict"]["outcome"] == "came_true"

    in_turn("writer", act)


def test_a_thesis_replaces_only_a_current_one_of_its_seat_on_its_security(
    in_turn: InTurn,
) -> None:
    old = written(in_turn)
    said: list[tuple[int, Any]] = []

    def try_with(**changes: object) -> Any:
        body = THESIS | {"replaces": old.id} | changes
        return lambda agent: said.append(post(agent, "theses", body))

    in_turn("other", try_with())
    in_turn("writer", try_with(security=2))
    assert Thesis.objects.count() == 1
    written(in_turn, replaces=old.id)
    in_turn("writer", try_with())
    assert said == [
        (422, {"detail": f"you have no thesis {old.id} to replace"}),
        (
            422,
            {"detail": f"thesis {old.id} is about security 1, and one about 2 cannot replace it"},
        ),
        (422, {"detail": f"thesis {old.id} has been replaced already"}),
    ]
    assert Thesis.objects.count() == 2


def test_a_second_thesis_on_a_security_is_refused_and_told_the_current_one(
    in_turn: InTurn,
) -> None:
    first = written(in_turn)
    current = written(in_turn, replaces=first.id)
    said: list[tuple[int, Any]] = []
    in_turn("writer", lambda agent: said.append(post(agent, "theses", THESIS)))
    reason = (
        f"thesis {current.id} is your current one about security 1: "
        "to take its place, name it in `replaces`"
    )
    assert said == [(422, {"detail": reason})]
    assert Thesis.objects.count() == 2
    # Another security, and another seat, have a place of their own.
    written(in_turn, security=2)
    in_turn("other", lambda agent: said.append(post(agent, "theses", THESIS)))
    assert said[-1][0] == 201


def test_the_database_refuses_a_second_first_thesis(in_turn: InTurn) -> None:
    thesis = written(in_turn)
    thesis.pk = None
    with pytest.raises(IntegrityError, match="thinking_thesis_one_first"), transaction.atomic():
        thesis.save(force_insert=True)


def test_a_judge_reads_a_claim_without_probability_or_view_and_the_writer_sees_its_verdict(
    in_turn: InTurn, clock: Clock
) -> None:
    written(in_turn)
    claim = Claim.objects.earliest("id")
    clock.now = LATER
    known = {
        "id": claim.id,
        "statement": "Invented 1",
        "security": 1,
        "written_on": "2027-01-04",
        "due": "2027-01-05",
    }
    verdict = RULING | {"seat": "judge", "ruled_at": "2027-01-06T15:00:00Z"}

    def judges(agent: Client) -> None:
        assert agent.get(f"/seats/claims/{claim.id}").json() == known | {"verdict": None}
        status, ruled = post(agent, f"claims/{claim.id}/verdict", RULING)
        assert (status, ruled) == (201, verdict | {"turn_id": ruled["turn_id"]})
        assert agent.get(f"/seats/claims/{claim.id}").json() == known | {"verdict": ruled}

    turn = in_turn("judge", judges)
    lists: list[list[Any]] = []
    in_turn("writer", lambda agent: lists.append(listed(agent)))
    [[thesis]] = lists
    found = [claim["verdict"] for claim in thesis["claims"]]
    assert found == [verdict | {"turn_id": turn}, None, None]


@pytest.mark.parametrize(
    ("seat", "place", "changes", "reason"),
    [
        pytest.param("writer", 0, {}, "is your seat's own", id="the writer"),
        pytest.param("judge", 1, {}, "is due on 2027-03-31", id="not due"),
        pytest.param("judge", 0, {"outcome": "maybe"}, "came_true, did_not, cannot_tell", id="?"),
        pytest.param("judge", 0, {"evidence": "x" * 2_001}, "evidence has 2,000", id="too long"),
    ],
)
def test_a_verdict_that_breaks_a_rule_is_refused_and_not_stored(
    in_turn: InTurn, clock: Clock, seat: str, place: int, changes: dict[str, str], reason: str
) -> None:
    written(in_turn)
    claim = Claim.objects.order_by("id")[place]
    clock.now = LATER
    said: list[tuple[int, Any]] = []
    address = f"claims/{claim.id}/verdict"
    in_turn(seat, lambda agent: said.append(post(agent, address, RULING | changes)))
    [(status, answer)] = said
    assert status == 422
    assert reason in answer["detail"]
    assert not Verdict.objects.exists()


def test_a_second_verdict_is_refused_and_the_first_stays(in_turn: InTurn, clock: Clock) -> None:
    written(in_turn)
    claim = Claim.objects.earliest("id").id
    clock.now = LATER
    in_turn("judge", lambda agent: post(agent, f"claims/{claim}/verdict", RULING))
    said: list[tuple[int, Any]] = []
    other = RULING | {"outcome": "did_not"}
    in_turn("other", lambda agent: said.append(post(agent, f"claims/{claim}/verdict", other)))
    refusal = f"claim {claim} has a verdict already, and it is never changed"
    assert said == [(422, {"detail": refusal})]
    assert Verdict.objects.get().outcome == "came_true"


def test_the_days_are_new_yorks_for_writing_and_for_ruling(in_turn: InTurn, clock: Clock) -> None:
    # 23:59 on 4 January in New York, and the 5th in UTC.
    clock.now = datetime(2027, 1, 5, 4, 59, tzinfo=UTC)
    written(in_turn)
    claim = Claim.objects.earliest("id").id
    answers: list[int] = []

    def rules(agent: Client) -> None:
        assert agent.get(f"/seats/claims/{claim}").json()["written_on"] == "2027-01-04"
        clock.now = datetime(2027, 1, 6, 4, 59, 59, tzinfo=UTC)
        answers.append(post(agent, f"claims/{claim}/verdict", RULING)[0])
        clock.now += timedelta(seconds=1)
        answers.append(post(agent, f"claims/{claim}/verdict", RULING)[0])

    in_turn("judge", rules)
    assert answers == [422, 201]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE thinking_thesis SET view = 'x'",
        "UPDATE thinking_claim SET due = '2027-01-01'",
        "UPDATE thinking_verdict SET outcome = 'did_not'",
        "DELETE FROM thinking_thesis",
        "DELETE FROM thinking_claim",
        "DELETE FROM thinking_verdict",
        "TRUNCATE thinking_thesis CASCADE",
        "TRUNCATE thinking_claim CASCADE",
        "TRUNCATE thinking_verdict",
    ],
)
def test_the_database_refuses_to_change_or_delete_any_of_it(
    in_turn: InTurn, clock: Clock, statement: str
) -> None:
    written(in_turn)
    claim = Claim.objects.earliest("id").id
    clock.now = LATER
    in_turn("judge", lambda agent: post(agent, f"claims/{claim}/verdict", RULING))
    with connection.cursor() as cursor:
        # Else the test's own open transaction stands in the way of TRUNCATE.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        with pytest.raises(IntegrityError, match="is refused"), transaction.atomic():
            cursor.execute(statement)


def test_the_command_shows_a_seats_theses_and_one_with_its_claims_and_verdicts(
    in_turn: InTurn, clock: Clock
) -> None:
    old = written(in_turn)
    new = written(in_turn, replaces=old.id, claims=CLAIMS[:1])
    claim = Claim.objects.latest("id").id
    clock.now = LATER
    turn = in_turn("judge", lambda agent: post(agent, f"claims/{claim}/verdict", RULING))

    def shown(*arguments: str) -> str:
        out = StringIO()
        call_command("waker", *arguments, stdout=out)
        return out.getvalue()

    lines = [json.loads(line) for line in shown("theses", "writer").splitlines()]
    assert [(line["thesis"], line["replaced_by"], line["claims"]) for line in lines] == [
        (old.id, new.id, 3),
        (new.id, None, 1),
    ]
    thesis = json.loads(shown("thesis", str(new.id)))
    assert (thesis["view"], thesis["wrong_if"]) == ("An invented view", "Invented")
    ruled_at = "2027-01-06T15:00:00+00:00"
    verdict = RULING | {"seat": "judge", "turn": turn, "ruled_at": ruled_at}
    assert thesis["claims"] == [{"claim": claim, **CLAIMS[0], "verdict": verdict}]

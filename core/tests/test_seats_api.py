"""The API that the agent in the sandbox calls: what it takes, and as whose."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from django.test import Client
from pytest_django.fixtures import Settings

from poros.thinking.models import Submission, Turn, Version
from poros.thinking.turns import Caps, Waker, add_update
from poros.trading.models import Event, Plan
from poros.warehouse.identity.models import Security

ENGINES = "an-invented-token-of-the-engines-own"
PROPOSAL = {
    "security": 1,
    "thesis": "Invented",
    "conviction": "low",
    "horizon": 20,
    "entry_good_for": 3,
    "target": "101.250000000000000001",
}

type Act = Callable[[str], object]


@pytest.fixture(autouse=True)
def security_and_token(db: None, settings: Settings) -> None:  # noqa: ARG001
    settings.API_TOKEN = ENGINES
    Security.objects.create(id=1, admitted_at=datetime(2027, 1, 1, tzinfo=UTC))


def submit(proposal: dict[str, object], token: str) -> int:
    agent = Client(headers={"Authorization": f"Bearer {token}"})
    return agent.post("/seats/plans", proposal, content_type="application/json").status_code


class NoUpdateError(Exception):
    """Ends the waker's loop when it would wait."""


class Agent:
    """A program that does one thing in each turn, with the turn's pass."""

    def __init__(self, act: Act) -> None:
        self.act = act

    def start(self, _version: Version, api_pass: str, _arguments: list[str], _text: str) -> "Agent":
        self.api_pass = api_pass
        return self

    def lines(self) -> Iterator[str]:
        self.act(self.api_pass)
        yield '{"type": "result", "subtype": "success"}'

    def exit_code(self) -> int:
        return 0

    def ask_to_end(self) -> None: ...
    def remove(self) -> None: ...
    def clear(self) -> None: ...


@pytest.fixture
def in_turns(tmp_path: Path) -> Callable[..., None]:
    """Give each of the named seats a turn, in which the agent acts with its pass."""

    def run(act: Act, *seats: str) -> None:
        def pause(_seconds: float) -> None:
            raise NoUpdateError

        for seat in seats:
            definition = "model: invented\neffort: low\nresume: true\nprompt: Invented\n"
            (tmp_path / f"{seat}.yaml").write_text(definition)
            add_update(tmp_path, seat, "Invented")
        with pytest.raises(NoUpdateError):
            Waker(Agent(act), Caps(9, 30, 9), tmp_path, [], lambda _said: None).run(pause)
        assert set(Turn.objects.values_list("reason", flat=True)) == {None}

    return run


def test_a_plan_is_stored_under_the_seat_of_its_turn_with_the_turn_on_record(
    in_turns: Callable[..., None],
) -> None:
    answers: list[int] = []
    in_turns(lambda api_pass: answers.append(submit(PROPOSAL, api_pass)), "steady", "fresh")
    assert answers == [201, 201]
    assert [(plan.seat, str(plan.target)) for plan in Plan.objects.order_by("id")] == [
        ("steady", "101.250000000000000001"),
        ("fresh", "101.250000000000000001"),
    ]
    steady, fresh = Turn.objects.order_by("id")
    assert list(Submission.objects.order_by("plan").values_list("plan__seat", "turn")) == [
        ("steady", steady.id),
        ("fresh", fresh.id),
    ]


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"seat": "fresh"}, id="a seat of its own choice"),
        pytest.param({"security": 2}, id="an unknown security"),
        pytest.param({"target": 101.25}, id="a price as a number"),
    ],
)
def test_a_plan_that_the_sandbox_may_not_write_is_refused(
    in_turns: Callable[..., None], changes: dict[str, object]
) -> None:
    answers: list[int] = []
    in_turns(lambda api_pass: answers.append(submit(PROPOSAL | changes, api_pass)), "steady")
    assert answers == [422]
    assert not Plan.objects.exists()


def test_the_pass_of_an_ended_turn_is_refused_also_while_another_turn_runs(
    in_turns: Callable[..., None],
) -> None:
    passes: list[str] = []
    answers: list[int] = []

    def act(api_pass: str) -> None:
        passes.append(api_pass)
        answers.append(submit(PROPOSAL, passes[0]))

    in_turns(act, "steady", "fresh")
    assert answers == [201, 401]
    assert submit(PROPOSAL, passes[1]) == 401


def test_neither_the_engines_token_nor_a_pass_opens_the_others_part_of_the_api(
    in_turns: Callable[..., None],
) -> None:
    answers: list[int] = []

    def act(api_pass: str) -> None:
        answers.append(submit(PROPOSAL, ENGINES))
        answers.append(submit(PROPOSAL, api_pass))
        address = f"/api/plans/{Plan.objects.get().id}"
        agent = Client(headers={"Authorization": f"Bearer {api_pass}"})
        event = {"kind": "price_read", "day": "2027-01-04", "open": "12.5", "target": None}
        answers.append(agent.get(address).status_code)
        sent = agent.post(f"{address}/events", event, content_type="application/json")
        answers.append(sent.status_code)

    in_turns(act, "steady")
    assert answers == [401, 201, 401, 401]
    assert not Event.objects.exists()

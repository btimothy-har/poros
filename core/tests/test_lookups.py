"""A seat looks up a company through the API: what it gets, what is filed, bought and on record."""

import gzip
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import StringIO
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from django.core.management import call_command
from django.test import Client
from pytest_django.fixtures import Settings

from poros.thinking import lookups
from poros.thinking.models import Conversation, Lookup, Turn, Update, Version
from poros.warehouse.identity.models import Flag
from poros.warehouse.identity.register import admit, close_code, open_code
from tests.conftest import KEY, Provider

MORNING = datetime(2027, 1, 4, 9, tzinfo=UTC)
# Written by hand, because the spaces and the numbers have to reach the archive as they are.
ANSWER = b"""{
  "Invented": {"Name": "Invented A Inc", "Exact": "1234567890.123456789012345678901",
    "Number": 0.10000000000000000000000000001, "Ending": 12.50, "Power": 1E+2},
  "Reports": {"quarterly": {
    "2026-03-31": {"total": "1.00"}, "2026-09-30": {"total": "3.00"},
    "2026-06-30": {"total": "2.00"}}},
  "Shares": {"0": {"date": "2025", "count": 7}, "1": {"date": "2026", "count": 8}},
  "Deals": [{"date": "2026-01-02"}, {"date": "2026-01-05"}],
  "Nothing": null
}"""
LONG = {"Filings": {"first": "x" * 60_000, "second": "y" * 60_000}}

type Said = tuple[int, dict[str, Any]]


class World:
    """One provider, one clock, and a seat at a time with a turn that runs."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = MORNING
        self.answer = httpx.Response(200, content=ANSWER)
        self.asked: list[httpx.Request] = []
        monkeypatch.setattr(lookups, "now", lambda: self.now)

    def provide(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        # The moment of arrival names a capture's files.
        self.now += timedelta(seconds=1)
        return self.answer

    def turn(self, seat: str) -> str:
        """End the turn that runs, begin one of this seat, and give its pass."""
        Turn.objects.filter(state="running").update(state="ended", ended_at=self.now)
        api_pass = f"pass-of-{seat}"
        Turn.objects.create(
            update=Update.objects.create(seat=seat, text="Invented"),
            conversation=Conversation.objects.create(id=uuid4()),
            version=Version.objects.create(
                seat=seat, number=1, model="invented", effort="low", resume=True, prompt="Invented"
            ),
            pass_hash=sha256(api_pass.encode()).hexdigest(),
        )
        return api_pass


@pytest.fixture
def world(
    db: None,  # noqa: ARG001
    archive: Path,  # noqa: ARG001
    settings: Settings,
    provider: Provider,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    settings.LOOKUP_UNITS_A_DAY = "20"
    world = World(monkeypatch)
    provider(world.provide)
    admitted = datetime(2026, 12, 1, tzinfo=UTC)
    for code in ("AAA", "BBB"):
        admit(code, figi=f"INVENTED-{code}", cik=None, at=admitted)
    return world


@pytest.fixture
def ask(world: World) -> Callable[..., Said]:
    """Ask in the turn of the seat `steady`, unless a pass is given."""
    steady = world.turn("steady")

    def ask(api_pass: str = steady, **question: object) -> Said:
        agent = Client(headers={"Authorization": f"Bearer {api_pass}"})
        said = agent.post("/seats/fundamentals", question, content_type="application/json")
        return said.status_code, said.json()

    return ask


def files(archive: Path) -> dict[str, bytes]:
    folder = archive / "fundamentals"
    return {
        str(file.relative_to(folder)): file.read_bytes()
        for file in folder.rglob("*")
        if file.is_file()
    }


def test_the_whole_answer_is_filed_as_received_and_the_seat_gets_the_list_of_its_parts(
    world: World, ask: Callable[..., Said], archive: Path
) -> None:
    status, said = ask(security=1)
    assert (status, said["fetched_at"], said["content"]) == (200, "2027-01-04T09:00:01Z", None)
    none = {"periods": None}
    assert said["parts"][1:] == [
        {"name": "Reports", "characters": 114, **none},
        {
            "name": "Shares",
            "characters": 74,
            "periods": {"count": 2, "newest": "2026", "oldest": "2025"},
        },
        {
            "name": "Deals",
            "characters": 48,
            "periods": {"count": 2, "newest": "2026-01-05", "oldest": "2026-01-02"},
        },
        {"name": "Nothing", "characters": 4, **none},
    ]
    [request] = world.asked
    assert request.url.path == "/api/fundamentals/AAA.US"
    filed = files(archive)
    name = "1/20270104T090001.000000Z"
    assert set(filed) == {f"{name}.response.gz", f"{name}.manifest.json"}
    assert gzip.decompress(filed[f"{name}.response.gz"]) == ANSWER
    manifest = json.loads(filed[f"{name}.manifest.json"])
    del manifest["poros_version"]
    assert manifest == {
        "manifest_version": 3,
        "dataset": "fundamentals",
        "security_id": 1,
        "request": {
            "provider": "eodhd",
            "path": "/fundamentals/AAA.US",
            "params": {"fmt": "json"},
        },
        "requested_at": "2027-01-04T09:00:00.000000Z",
        "arrived_at": "2027-01-04T09:00:01.000000Z",
        "content_sha256": sha256(ANSWER).hexdigest(),
        "content_bytes": len(ANSWER),
    }


@pytest.mark.parametrize(
    ("question", "content"),
    [
        pytest.param(
            {"part": ["Reports", "quarterly", "2026-06-30"]}, {"total": "2.00"}, id="a deep part"
        ),
        pytest.param({"part": ["Deals", "1"]}, {"date": "2026-01-05"}, id="an entry of a list"),
        pytest.param({"part": ["Nothing"]}, None, id="a part that the provider left empty"),
        pytest.param(
            {"part": ["Invented"]},
            {
                "Name": "Invented A Inc",
                "Exact": "1234567890.123456789012345678901",
                "Number": "0.10000000000000000000000000001",
                "Ending": "12.50",
                "Power": "1E+2",
            },
            id="numbers, each with the provider's own characters",
        ),
        pytest.param(
            {"part": ["Shares"], "newest": 1},
            {"1": {"date": "2026", "count": "8"}},
            id="the newest by a date inside",
        ),
        pytest.param(
            {"part": ["Deals"], "newest": 1}, [{"date": "2026-01-05"}], id="the newest of a list"
        ),
    ],
)
def test_a_seat_gets_the_part_that_it_names(
    ask: Callable[..., Said], question: dict[str, object], content: object
) -> None:
    status, said = ask(security=1, **question)
    assert (status, said["content"], said["parts"]) == (200, content, None)


def test_the_newest_periods_come_first(ask: Callable[..., Said]) -> None:
    _, said = ask(security=1, part=["Reports", "quarterly"], newest=2)
    assert list(said["content"].items()) == [
        ("2026-09-30", {"total": "3.00"}),
        ("2026-06-30", {"total": "2.00"}),
    ]


def test_a_part_that_is_too_long_to_read_comes_as_the_list_of_its_own_parts(
    world: World, ask: Callable[..., Said]
) -> None:
    world.answer = httpx.Response(200, json=LONG)
    _, said = ask(security=1, part=["Filings"])
    assert said["content"] is None
    assert [(part["name"], part["characters"]) for part in said["parts"]] == [
        ("first", 60_002),
        ("second", 60_002),
    ]
    _, said = ask(security=1, part=["Filings", "first"])
    assert said["content"] == "x" * 60_000


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        pytest.param(
            {"part": ["Reports", "yearly"]},
            'there is no such part: ["Reports"] has none of the name "yearly"',
            id="a part that is not there",
        ),
        pytest.param(
            {"part": ["Reports"], "newest": 1},
            "this part has no periods, so it has no newest ones",
            id="the newest of a part without periods",
        ),
    ],
)
def test_a_part_that_cannot_be_had_is_a_reason_and_the_answer_is_still_filed(
    ask: Callable[..., Said], question: dict[str, object], reason: str
) -> None:
    said = ask(security=1, **question)
    assert said == (422, {"detail": reason, "fetched_at": "2027-01-04T09:00:01Z"})
    [lookup] = Lookup.objects.all()
    assert (lookup.source, lookup.units, lookup.reason) == ("provider", 10, reason)
    assert lookup.capture


def test_an_answer_is_bought_again_only_after_twelve_hours_and_the_first_stays(
    world: World, ask: Callable[..., Said], archive: Path
) -> None:
    ask(security=1)
    first = files(archive)
    arrived = world.now

    world.now = arrived + timedelta(hours=12, microseconds=-1)
    fresh = world.turn("fresh")
    status, said = ask(fresh, security=1, part=["Deals", "0"])
    assert (status, said["fetched_at"]) == (200, "2027-01-04T09:00:01Z")
    assert len(world.asked) == 1

    world.now = arrived + timedelta(hours=12)
    _, said = ask(fresh, security=1)
    assert said["fetched_at"] == "2027-01-04T21:00:02Z"
    assert len(world.asked) == 2
    assert len(files(archive)) == 4
    assert files(archive).items() >= first.items()

    first_capture = "fundamentals/1/20270104T090001.000000Z.manifest.json"
    fields = ("turn__version__seat", "security", "part", "source", "units", "capture", "reason")
    assert list(Lookup.objects.order_by("id").values_list(*fields)) == [
        ("steady", 1, None, "provider", 10, first_capture, None),
        ("fresh", 1, ["Deals", "0"], "archive", 0, first_capture, None),
        (
            "fresh",
            1,
            None,
            "provider",
            10,
            "fundamentals/1/20270104T210002.000000Z.manifest.json",
            None,
        ),
    ]


def test_an_answer_that_was_asked_for_by_another_code_is_not_served(
    world: World, ask: Callable[..., Said]
) -> None:
    ask(security=1)
    renamed = datetime(2026, 12, 2, tzinfo=UTC)
    close_code(1, "AAA", at=renamed, reason="invented", flags=[])
    open_code(1, "NEWA", at=renamed, reason="invented", flags=[])
    ask(security=1)
    assert [request.url.path for request in world.asked] == [
        "/api/fundamentals/AAA.US",
        "/api/fundamentals/NEWA.US",
    ]


def test_over_the_days_budget_only_the_archive_answers_until_midnight_gmt(
    world: World, ask: Callable[..., Said], settings: Settings
) -> None:
    settings.LOOKUP_UNITS_A_DAY = "19"
    world.now = datetime(2027, 1, 4, 23, 59, tzinfo=UTC)
    assert ask(security=1)[0] == 200
    refused = "the day's budget is used up until midnight GMT, and the archive has no young answer"
    assert ask(security=2) == (422, {"detail": refused, "fetched_at": None})
    assert ask(security=1)[0] == 200
    assert len(world.asked) == 1
    last = Lookup.objects.order_by("id")[1]
    assert (last.security, last.source, last.units, last.reason) == (2, None, 0, refused)

    world.now = datetime(2027, 1, 5, tzinfo=UTC)
    assert ask(security=2)[0] == 200


@pytest.mark.parametrize("budget", ["", "many", "-10"])
def test_without_a_budget_nothing_is_bought(
    world: World, ask: Callable[..., Said], settings: Settings, budget: str
) -> None:
    settings.LOOKUP_UNITS_A_DAY = budget
    status, said = ask(security=1)
    reason = "there is no young answer in the archive, and no budget is set"
    assert (status, said["detail"], world.asked) == (422, reason, [])


def echo(status: int) -> Callable[[httpx.Request], httpx.Response]:
    """The provider repeats the address, key and all."""
    return lambda request: httpx.Response(status, text=f"Invented: {request.url}")


def no_connection(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url}", request=request)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param(echo(404), "the provider does not know this security", id="unknown there"),
        pytest.param(echo(500), "the provider failed: HTTP 500", id="an error"),
        pytest.param(no_connection, "the provider failed: no answer (ConnectError)", id="down"),
        pytest.param(echo(200), "the provider failed: the answer holds the key", id="the key"),
        pytest.param(
            lambda _request: httpx.Response(200, content=b"[]"),
            "the provider's answer is no JSON object",
            id="no object",
        ),
    ],
)
def test_what_goes_wrong_at_the_provider_is_a_reason_on_record_without_address_or_key(
    ask: Callable[..., Said],
    provider: Provider,
    archive: Path,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
    answer: Callable[[httpx.Request], httpx.Response],
    reason: str,
) -> None:
    provider(answer)
    with caplog.at_level(logging.DEBUG):
        status, said = ask(security=1)
    assert (status, said["detail"]) == (422, reason)
    [lookup] = Lookup.objects.values()
    # Nobody knows whether the provider counted it, so it counts.
    assert (lookup["reason"], lookup["source"], lookup["units"]) == (reason, "provider", 10)
    manifests = [file.read_text() for file in archive.rglob("fundamentals/*/*.manifest.json")]
    everything = " ".join([str(said), str(lookup), caplog.text, *capfd.readouterr(), *manifests])
    assert [word for word in (KEY, "eodhd.com", "api_token") if word in everything] == []


def test_a_security_that_is_not_admitted_or_in_doubt_is_refused_before_any_request(
    world: World, ask: Callable[..., Said]
) -> None:
    Flag.objects.create(
        id=1, security_id=2, reason="figi_gone", details={}, since=MORNING - timedelta(days=1)
    )
    not_admitted = "security 3 is not admitted"
    in_doubt = "security 2 has no code now, or a person has to look at it first"
    assert ask(security=3) == (422, {"detail": not_admitted, "fetched_at": None})
    assert ask(security=2) == (422, {"detail": in_doubt, "fetched_at": None})
    assert world.asked == []
    records = Lookup.objects.order_by("id").values_list("security", "source", "units", "reason")
    assert list(records) == [(3, None, 0, not_admitted), (2, None, 0, in_doubt)]


def test_one_lookup_too_many_at_once_is_refused_without_waiting(
    world: World, ask: Callable[..., Said], provider: Provider, settings: Settings
) -> None:
    settings.LOOKUP_UNITS_A_DAY = "100"
    during: list[Said] = []

    def ask_again(request: httpx.Request) -> httpx.Response:
        # While this one waits for the provider. The fourth inside it has no place left.
        during.append(ask(security=1))
        return world.provide(request)

    provider(ask_again)
    assert ask(security=1)[0] == 200
    reason = "4 lookups are under way already: ask again when one has ended"
    assert during[0] == (422, {"detail": reason, "fetched_at": None})
    assert Lookup.objects.filter(reason=reason, source=None, units=0).count() == 1
    during.clear()
    provider(world.provide)
    assert [ask(security=1)[0] for _ in range(5)] == [200] * 5


def test_the_pass_of_an_ended_turn_looks_nothing_up(world: World, ask: Callable[..., Said]) -> None:
    world.turn("fresh")
    assert ask(security=1)[0] == 401
    assert (world.asked, Lookup.objects.count()) == ([], 0)


def test_the_command_shows_the_lookups_of_a_day_or_a_seat_and_todays_units(
    world: World, ask: Callable[..., Said]
) -> None:
    def shown(*arguments: str) -> tuple[list[tuple[str, int]], str]:
        out = StringIO()
        call_command("lookups", *arguments, stdout=out)
        *lines, last = out.getvalue().splitlines()
        found = [json.loads(line) for line in lines]
        return [(lookup["seat"], lookup["security"]) for lookup in found], last

    ask(security=1)
    world.now += timedelta(days=1)
    ask(security=2)
    ask(world.turn("fresh"), security=1)
    today = "units used today: 20"
    assert shown() == ([("steady", 2), ("fresh", 1)], today)
    assert shown("--day", "2027-01-04") == ([("steady", 1)], today)
    assert shown("--seat", "steady") == ([("steady", 1), ("steady", 2)], today)
    assert shown("--seat", "steady", "--day", "2027-01-05") == ([("steady", 2)], today)

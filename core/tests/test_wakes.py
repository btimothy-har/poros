"""What wakes a seat by its own file: the day's prices, and a claim that can be ruled on."""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import call_command
from django.db import IntegrityError
from django.test import Client as Browser

from poros.thinking import theses
from poros.thinking.models import Claim, Turn, Update
from poros.thinking.turns import Caps, Waker, add_update
from poros.thinking.wakes import Prices, PricesError, newest_prices
from poros.warehouse.identity.models import Security
from tests.conftest import MARKET_DATA, Agent, InTurn, NoUpdateError, use

MONDAY, TUESDAY, WEDNESDAY = (date(2027, 1, day) for day in (4, 5, 6))


def morning(day: date) -> datetime:
    """08:05 in New York, when the daily run brings the prices of the session before."""
    return datetime(day.year, day.month, day.day, 13, 5, tzinfo=UTC)


class World:
    """The clock, the newest prices, and the seats' files. Nothing is there in the beginning."""

    def __init__(self, seats: Path) -> None:
        self.now = morning(MONDAY)
        self.prices: Prices | None = None
        self.seats = seats
        self.said: list[str] = []

    def seat(self, name: str, *wakes_on: str) -> None:
        text = "model: invented\neffort: low\nresume: false\nprompt: Invented\n"
        if wakes_on:
            text += f"wakes_on: [{', '.join(wakes_on)}]\n"
        (self.seats / f"{name}.yaml").write_text(text)

    def prices_of(self, session: date) -> None:
        """It is the next morning, and the session's prices have just arrived."""
        self.now = morning(session + timedelta(days=1))
        self.prices = Prices(session, self.now)

    def read(self) -> Prices | None:
        return self.prices

    def run(
        self, act: Callable[[str], object] = lambda _pass: None, a_day: int = 100
    ) -> list[Update]:
        """Start a waker, let it work until it has no more to do, and give what it gave turns."""

        def pause(_seconds: float) -> None:
            raise NoUpdateError

        before = Turn.objects.count()
        waker = Waker(Agent(act), Caps(a_day, 30, 9), self.seats, [], self.said.append, self.read)
        with pytest.raises(NoUpdateError):
            waker.run(pause)
        turns = Turn.objects.order_by("id").select_related("update")
        return [turn.update for turn in turns][before:]


@pytest.fixture
def world(
    db: None,  # noqa: ARG001
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    Security.objects.create(id=1, admitted_at=morning(MONDAY))
    (tmp_path / "seats").mkdir()
    world = World(tmp_path / "seats")
    monkeypatch.setattr(theses, "now", lambda: world.now)
    return world


@pytest.fixture
def claims(world: World, in_turn: InTurn) -> Callable[..., list[Claim]]:
    """Hand in a thesis on Monday with a claim for each due day, in the order of the days given. Its
    turn does not count in the day's cap."""

    def write(*due: date, seat: str = "writer") -> list[Claim]:
        claims = [
            {"statement": f"Invented {n}", "due": str(day), "probability": "0.65"}
            for n, day in enumerate(due)
        ]
        thesis = {
            "security": 1,
            "price_assumes": "Invented",
            "view": "A view",
            "wrong_if": "Invented",
            "horizon": "2027-06-30",
            "claims": claims,
        }
        world.now = morning(MONDAY)
        turn = in_turn(seat, lambda agent: do(agent, "hand_in_thesis", **thesis))
        Turn.objects.filter(id=turn).update(started_at=datetime(2026, 1, 1, tzinfo=UTC))
        return list(Claim.objects.filter(thesis__turn=turn))

    return write


def do(agent: Browser, tool: str, **given: object) -> None:
    done, said = use(agent, tool, **given)
    assert done, said


def rule(api_pass: str) -> None:
    """Rule on the turn's claim, if it has one."""
    if claim := Turn.objects.latest("id").update.claim_id:
        agent = Browser(headers={"Authorization": f"Bearer {api_pass}"})
        do(agent, "rule_on_claim", claim=claim, outcome="did_not", evidence="Invented")


def given(updates: list[Update]) -> list[tuple[str, int | None]]:
    """Each one's seat, and its claim if it has one."""
    return [(update.seat, update.claim_id) for update in updates]


def test_a_seat_with_day_is_woken_once_when_the_days_prices_are_in_and_one_without_is_not(
    world: World,
) -> None:
    world.seat("daily", "day")
    world.seat("by-hand")
    world.prices_of(MONDAY)
    world.now = morning(WEDNESDAY)
    assert world.run() == []
    world.prices_of(TUESDAY)
    [update] = world.run()
    assert (update.seat, update.text) == (
        "daily",
        "It is 2027-01-06 in New York, and the day's prices are in. "
        "The newest session that has prices is 2027-01-05.",
    )
    assert world.run() == []


def test_a_day_that_had_no_turn_is_not_made_up_for_on_the_next(world: World) -> None:
    world.prices_of(MONDAY)
    world.now = morning(WEDNESDAY)
    world.seat("daily", "day")
    assert world.run() == []


def test_the_newest_sessions_arrival_is_read_and_not_that_of_an_old_one_that_came_later(
    clickhouse: Client,
) -> None:
    clickhouse.command(f"CREATE DATABASE {MARKET_DATA}")
    clickhouse.command(
        f"CREATE TABLE {MARKET_DATA}.daily_prices"
        " (date Date, arrived_at DateTime64(6, 'UTC')) ORDER BY date"
    )
    assert newest_prices() is None
    arrived = morning(TUESDAY)
    rows = [
        (MONDAY, arrived - timedelta(hours=1)),
        (MONDAY, arrived),
        (date(2010, 1, 4), morning(WEDNESDAY)),
    ]
    clickhouse.insert(f"{MARKET_DATA}.daily_prices", rows, column_names=("date", "arrived_at"))
    assert newest_prices() == Prices(MONDAY, arrived)


def test_while_the_prices_cannot_be_read_only_updates_by_hand_get_turns(
    world: World,
    clickhouse: Client,  # noqa: ARG001 - a store without the table
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(PricesError) as refused:
        newest_prices()
    assert str(refused.value) == "the prices cannot be read (DatabaseError)"
    monkeypatch.setattr(world, "read", newest_prices)
    world.seat("daily", "day")
    add_update(world.seats, "daily", "By hand")
    assert [update.text for update in world.run()] == ["By hand"]
    assert world.said.count(f"no seat is woken by its file: {refused.value}") == 1


def test_a_claim_wakes_one_seat_which_gets_what_the_tool_gives_and_neither_probability_nor_view(
    world: World, claims: Callable[..., list[Claim]], in_turn: InTurn
) -> None:
    [claim] = claims(TUESDAY)
    world.seat("judge", "claim")
    world.seat("judge-two", "claim")
    world.seat("daily", "day")
    world.prices_of(TUESDAY)
    day, update = world.run()
    assert given([day, update]) == [("daily", None), ("judge", claim.id)]
    heading, _, known = update.text.partition("\n\n")
    assert heading == f"Claim {claim.id} can be ruled on."
    got: list[Any] = []
    in_turn("other", lambda agent: got.append(use(agent, "read_claim", claim=claim.id)[1]))
    assert [json.loads(known)] == got
    assert set(got[0]) == {"id", "statement", "security", "written_on", "due", "verdict"}


@pytest.mark.parametrize(
    ("now", "session", "arrived", "judge"),
    [
        pytest.param(TUESDAY, MONDAY, TUESDAY, "judge", id="not due"),
        pytest.param(WEDNESDAY, MONDAY, TUESDAY, "judge", id="due, and its prices are not in"),
        pytest.param(
            WEDNESDAY, MONDAY, WEDNESDAY, "judge", id="due, and an older session came late"
        ),
        pytest.param(WEDNESDAY, TUESDAY, WEDNESDAY, "writer", id="its own seat's"),
    ],
)
def test_a_claim_wakes_nobody_while_it_is(
    world: World,
    claims: Callable[..., list[Claim]],
    now: date,
    session: date,
    arrived: date,
    judge: str,
) -> None:
    claims(TUESDAY)
    world.seat(judge, "claim")
    world.now, world.prices = morning(now), Prices(session, morning(arrived))
    assert world.run() == []


def test_a_claim_with_a_verdict_does_not_come_again(
    world: World, claims: Callable[..., list[Claim]]
) -> None:
    [claim] = claims(TUESDAY)
    world.seat("judge", "claim")
    world.prices_of(TUESDAY)
    assert given(world.run(rule)) == [("judge", claim.id)]
    world.prices_of(WEDNESDAY)
    assert world.run() == []


def fail(_pass: str) -> None:
    raise SystemExit


@pytest.mark.parametrize("stopped", [False, True], ids=["ended", "stopped"])
def test_a_claim_whose_turn_had_no_verdict_comes_again_on_later_days_and_is_then_given_up(
    world: World,
    claims: Callable[..., list[Claim]],
    stopped: bool,  # noqa: FBT001
) -> None:
    [claim] = claims(TUESDAY)
    world.seat("judge", "claim")
    world.prices_of(TUESDAY)
    states = [state(claim)]
    for _ in range(3):
        if stopped:
            with pytest.raises(SystemExit):
                world.run(fail)
        else:
            assert given(world.run()) == [("judge", claim.id)]
        assert world.run() == []
        states.append(state(claim))
        world.now += timedelta(days=1)
    assert world.run() == []
    assert states == [(0, "waits"), (1, "waits"), (2, "waits"), (3, "given up")]


def state(claim: Claim) -> tuple[int, str]:
    """How many turns the claim had, and what the command says of it."""
    shown = StringIO()
    call_command("waker", "claims", stdout=shown)
    [line] = map(json.loads, shown.getvalue().splitlines())
    assert (line["claim"], line["seat"], line["due"]) == (claim.id, "writer", "2027-01-05")
    return len(line["turns"]), line["state"]


def test_with_few_turns_hand_comes_first_then_the_day_then_the_claims_that_are_due_longest(
    world: World, claims: Callable[..., list[Claim]]
) -> None:
    late, first, second = claims(WEDNESDAY, TUESDAY, TUESDAY)
    world.seat("judge", "claim")
    world.seat("daily", "day")
    world.prices_of(WEDNESDAY)
    add_update(world.seats, "judge", "By hand")
    assert given(world.run(rule, a_day=3)) == [
        ("judge", None),
        ("daily", None),
        ("judge", first.id),
    ]
    # The cap's next day begins in New York's evening, before the next prices.
    Turn.objects.update(started_at=datetime(2026, 1, 1, tzinfo=UTC))
    assert given(world.run(rule, a_day=2)) == [("judge", second.id)]
    world.prices_of(WEDNESDAY + timedelta(days=1))
    assert given(world.run(rule, a_day=3)) == [("daily", None), ("judge", late.id)]


def test_of_two_seats_the_one_whose_last_claim_is_longest_ago_gets_the_next(
    world: World, claims: Callable[..., list[Claim]]
) -> None:
    one, two, three = claims(TUESDAY, TUESDAY, TUESDAY)
    world.seat("judge-a", "claim")
    world.seat("judge-b", "claim")
    world.prices_of(TUESDAY)
    assert given(world.run()) == [("judge-a", one.id), ("judge-b", two.id), ("judge-a", three.id)]


def test_the_database_refuses_a_second_update_of_a_seats_day(world: World) -> None:
    world.seat("daily", "day")
    world.prices_of(MONDAY)
    [update] = world.run()
    with pytest.raises(IntegrityError, match="thinking_update_one_a_day"):
        Update.objects.create(seat="daily", text="Invented", woken_on=update.woken_on)

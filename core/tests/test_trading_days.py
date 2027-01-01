"""The model `market_data.trading_days` and its checks, run as `make dbt` runs them, over invented
holidays and prices."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import call_command

from poros.warehouse.raw.tables import create_tables
from tests.conftest import MARKET_DATA
from tests.test_dbt import add_bars, build, dbt, failed_checks
from tests.test_load_calendar import MORNING, landed

LAST_YEAR = 2027
SATURDAY = 5


def weekday(day: date) -> date:
    """The day, or the Monday after a weekend."""
    while day.weekday() >= SATURDAY:
        day += timedelta(days=1)
    return day


def holiday(day: date | str, name: str = "Invented Day") -> dict[str, str]:
    return {"Date": str(day), "Holiday": name, "Type": "official"}


def usual_holidays(*lacking: int) -> list[dict[str, str]]:
    """Eight invented holidays on weekdays of every year, none in January, July or December."""
    return [
        holiday(weekday(date(year, month, 10)))
        for year in range(2005, LAST_YEAR + 1)
        if year not in lacking
        for month in (2, 3, 4, 5, 6, 8, 9, 10)
    ]


def early(day: str, written: Any = "13:00:00") -> dict[str, Any]:
    return {**holiday(day, "Invented Eve"), "EarlyClose": written}


@pytest.fixture
def store(clickhouse: Client) -> Client:
    create_tables(clickhouse)
    return clickhouse


def calendar(
    archive: Path,
    holidays: list[Any],
    early_closes: list[Any] = [],  # noqa: B006
    *,
    arrived: datetime = MORNING,
) -> None:
    landed(archive, holidays, early_closes, arrived=arrived)
    call_command("load", "exchange-details")


def days(client: Client, *wanted: str, columns: str = "is_session") -> list[tuple[Any, ...]]:
    listed = ", ".join(f"'{day}'" for day in wanted)
    query = (
        f"SELECT {columns} FROM {MARKET_DATA}.trading_days WHERE date IN ({listed}) ORDER BY date"
    )
    return [tuple(row) for row in client.query(query).result_rows]


def one(client: Client, query: str) -> tuple[Any, ...]:
    [row] = client.query(query.format(table=f"{MARKET_DATA}.trading_days")).result_rows
    return tuple(row)


def test_a_weekday_holiday_is_no_session_and_a_row_on_a_weekend_changes_nothing(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    # Saturday the 16th has a row, and Monday the 18th one for the day observed.
    added = [holiday("2027-01-16", "Invented Rest"), holiday("2027-01-18", "Invented Rest")]
    calendar(archive, usual_holidays() + added)
    build(tmp_path)
    columns = "is_session, holiday, early_close, close_known, closes_at"
    assert days(store, "2027-01-15", "2027-01-16", "2027-01-18", columns=columns) == [
        (True, "", False, False, datetime(2027, 1, 15, 21, 0)),  # noqa: DTZ001
        (False, "", False, None, None),
        (False, "Invented Rest", False, None, None),
    ]
    assert one(store, "SELECT min(date), max(date), count() = uniqExact(date) FROM {table}") == (
        date(2005, 1, 3),
        date(LAST_YEAR, 12, 31),
        1,
    )
    every_day = (date(LAST_YEAR, 12, 31) - date(2005, 1, 3)).days + 1
    assert one(store, "SELECT count() FROM {table}") == (every_day,)
    # The two queries of references/silver.md: how many sessions, and the third one after a day.
    span = "FROM {table} WHERE date > '2027-01-14' AND"
    assert one(store, f"SELECT countIf(is_session) {span} date <= '2027-01-20'") == (3,)
    third = f"SELECT date {span} is_session ORDER BY date LIMIT 1 OFFSET 2"
    assert one(store, third) == (date(2027, 1, 20),)


def test_a_close_is_in_utc_of_its_season_earlier_when_listed_and_assumed_in_a_year_without_any(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    calendar(archive, usual_holidays(), [early("2027-11-26"), early("2026-11-27", "13:00")])
    build(tmp_path)
    columns = "date, early_close, close_known, closes_at"
    wanted = ("2025-11-28", "2027-01-15", "2027-07-15", "2027-11-26")
    assert days(store, *wanted, columns=columns) == [
        (date(2025, 11, 28), False, False, datetime(2025, 11, 28, 21, 0)),  # noqa: DTZ001
        (date(2027, 1, 15), False, True, datetime(2027, 1, 15, 21, 0)),  # noqa: DTZ001
        (date(2027, 7, 15), False, True, datetime(2027, 7, 15, 20, 0)),  # noqa: DTZ001
        (date(2027, 11, 26), True, True, datetime(2027, 11, 26, 18, 0)),  # noqa: DTZ001
    ]
    assert days(store, "2026-11-27", columns=columns) == [
        (date(2026, 11, 27), True, True, datetime(2026, 11, 27, 18, 0))  # noqa: DTZ001
    ]


def test_a_year_that_the_capture_lacks_is_unknown_in_the_middle_and_left_out_at_the_end(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    # Too few to be a year that the provider has.
    begun = [holiday(weekday(date(LAST_YEAR + 1, month, 10))) for month in (2, 3, 4)]
    calendar(archive, usual_holidays() + begun)
    build(tmp_path)
    assert one(store, "SELECT max(date) FROM {table}") == (date(LAST_YEAR, 12, 31),)

    calendar(archive, usual_holidays(2010), arrived=MORNING + timedelta(days=1))
    assert failed_checks(tmp_path) == ["no_year_of_the_calendar_lacks_its_holidays"]
    assert days(store, "2009-07-15", "2010-07-15", "2011-07-15") == [(True,), (None,), (True,)]


@pytest.mark.usefixtures("store")
def test_a_calendar_cut_short_of_the_year_of_its_capture_fails_the_build(
    archive: Path, tmp_path: Path
) -> None:
    calendar(archive, usual_holidays(LAST_YEAR))
    assert failed_checks(tmp_path) == ["calendar_reaches_the_year_of_its_capture"]


def test_the_newest_capture_wins_and_a_holiday_that_it_adds_turns_that_day(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    calendar(archive, usual_holidays())
    build(tmp_path)
    assert days(store, "2027-01-07") == [(True,)]
    closure = [holiday("2027-01-07", "Invented Closure")]
    calendar(archive, usual_holidays() + closure, arrived=MORNING + timedelta(days=1))
    build(tmp_path)
    columns = "is_session, holiday, calendar_arrived_at"
    assert days(store, "2027-01-07", columns=columns) == [
        (False, "Invented Closure", datetime(2027, 1, 5, 13, 0))  # noqa: DTZ001
    ]


def bars(client: Client, code: str, *sessions: date) -> None:
    for session in sessions:
        next_morning = datetime(session.year, session.month, session.day, 1, 30, tzinfo=UTC)
        add_bars(client, session, (code, *[1] * 6), arrived=next_morning + timedelta(days=1))


MONDAY, TUESDAY, WEDNESDAY = (date(2027, 3, day) for day in (1, 2, 3))


@pytest.mark.parametrize(
    ("priced", "closed", "said"),
    [
        pytest.param((MONDAY, WEDNESDAY), [], "a session without a price of SPY", id="no price"),
        pytest.param(
            (MONDAY, TUESDAY, WEDNESDAY),
            [TUESDAY],
            "a price of SPY on no session",
            id="a price on a holiday",
        ),
    ],
)
def test_a_day_on_which_the_calendar_and_spys_prices_disagree_fails_the_build_and_is_named(
    archive: Path,
    store: Client,
    tmp_path: Path,
    priced: tuple[date, ...],
    closed: list[date],
    said: str,
) -> None:
    # An earlier build, over which the check may not be run: it has to read the table of this one.
    calendar(archive, usual_holidays(), arrived=MORNING - timedelta(days=1))
    dbt("build", tmp_path)
    calendar(archive, usual_holidays() + [holiday(day) for day in closed])
    bars(store, "SPY", *priced)
    # Another share has its bar on every day, so that the days count as loaded.
    bars(store, "AAA", MONDAY, TUESDAY, WEDNESDAY)
    run = dbt("build", tmp_path)
    assert run.returncode == 1, run.stdout
    assert f"2027-03-02: {said}" in run.stdout


def test_an_old_disagreement_with_spys_prices_warns_and_the_build_ends_well(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    calendar(archive, usual_holidays())
    long_after = [date(2027, 4, day) for day in (5, 6)]
    bars(store, "SPY", MONDAY, WEDNESDAY)
    sessions = [
        day
        for back in range((long_after[-1] - WEDNESDAY).days)
        if (day := long_after[-1] - timedelta(days=back)).weekday() < SATURDAY
    ]
    # April's 12th is a holiday of `usual_holidays`, and every other weekday since has its price.
    bars(store, "SPY", *(day for day in sessions if day != weekday(date(2027, 3, 10))))
    run = dbt("build", tmp_path)
    assert run.returncode == 0, run.stdout
    assert "2027-03-02: a session without a price of SPY" in run.stdout


@pytest.mark.parametrize(
    ("holidays", "early_closes", "check"),
    [
        pytest.param(
            [],
            [early("2027-11-26", "1:00 PM")],
            "every_early_close_of_a_session_can_be_read",
            id="a time that cannot be read",
        ),
        pytest.param(
            [holiday("soon")],
            [],
            "the_newest_calendar_has_every_day_and_time_typed",
            id="a holiday without a day",
        ),
    ],
)
@pytest.mark.usefixtures("store")
def test_a_value_of_the_calendar_that_cannot_be_read_fails_the_build(
    archive: Path,
    tmp_path: Path,
    holidays: list[Any],
    early_closes: list[Any],
    check: str,
) -> None:
    calendar(archive, usual_holidays() + holidays, early_closes)
    assert failed_checks(tmp_path) == [check]

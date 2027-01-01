"""The model `market_data.price_gaps` and its check, over invented members, holidays and prices."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client

from poros.warehouse.raw.tables import create_tables
from tests.conftest import MARKET_DATA, REFERENCE
from tests.test_dbt import add_bars, dbt
from tests.test_trading_days import calendar, usual_holidays

# Monday 1 to Friday 12 March 2027 are sessions, but for those that a test closes. The holidays of
# `usual_holidays` of that month are on Wednesday the 10th.
WEEKDAYS = [date(2027, 3, day) for day in (1, 2, 3, 4, 5, 8, 9, 11, 12)]


@pytest.fixture
def store(clickhouse: Client) -> Client:
    create_tables(clickhouse)
    return clickhouse


def members(client: Client, *numbers: int, until: date = date(2200, 1, 1)) -> None:
    """Members of the S&P 500, each under the code `AAA` and its number."""
    codes = [
        (f"AAA{n}", n, datetime(2015, 1, 1, tzinfo=UTC), datetime(2200, 1, 1, tzinfo=UTC))
        for n in numbers
    ]
    client.insert(f"{REFERENCE}.security_codes", codes)
    rows = [("sp-500", n, date(1957, 3, 4), until) for n in numbers]
    client.insert(f"{REFERENCE}.universe_members", rows)


def priced(client: Client, number: int, *days: date) -> None:
    for day in days:
        arrived = datetime(day.year, day.month, day.day, 1, 30, tzinfo=UTC) + timedelta(days=1)
        add_bars(client, day, (f"AAA{number}", *[1] * 6), arrived=arrived)


def spy(client: Client) -> None:
    """SPY's bars, without which the calendar's own check fails and the gaps are not built."""
    for day in WEEKDAYS:
        arrived = datetime(day.year, day.month, day.day, 1, 30, tzinfo=UTC) + timedelta(days=1)
        add_bars(client, day, ("SPY", *[1] * 6), arrived=arrived)


def gaps(client: Client) -> list[tuple[Any, ...]]:
    query = f"SELECT security_id, date, is_session FROM {MARKET_DATA}.price_gaps ORDER BY ALL"
    return [tuple(row) for row in client.query(query).result_rows]


def test_a_hole_on_a_session_is_counted_and_a_holiday_and_the_days_before_and_after_are_not(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    calendar(archive, usual_holidays())
    spy(store)
    members(store, 1, 2)
    # Security 3 left the universe on the 5th and came back on the 11th.
    members(store, 3, until=date(2027, 3, 5))
    store.insert(
        f"{REFERENCE}.universe_members", [("sp-500", 3, date(2027, 3, 11), date(2200, 1, 1))]
    )
    members(store, 4, until=date(2027, 3, 8))  # Left, and has no row from then on.
    priced(store, 1, *(day for day in WEEKDAYS if day != date(2027, 3, 2)))
    priced(store, 2, *(day for day in WEEKDAYS if day >= date(2027, 3, 8)))  # Listed then.
    priced(store, 3, *(day for day in WEEKDAYS if not 5 <= day.day < 11))
    priced(store, 4, *(day for day in WEEKDAYS if day < date(2027, 3, 8)))
    dbt("build", tmp_path)
    assert gaps(store) == [(1, date(2027, 3, 2), True)]


def test_a_gap_of_the_newest_days_fails_the_build_of_the_gaps_alone_and_is_named(
    archive: Path, store: Client, tmp_path: Path
) -> None:
    calendar(archive, usual_holidays())
    spy(store)
    members(store, 1, 2)
    priced(store, 1, *WEEKDAYS)
    # Older than a week, and then the newest day, on which the member has no row yet.
    priced(store, 2, *(d for d in WEEKDAYS if d not in (date(2027, 3, 2), date(2027, 3, 12))))
    run = dbt("build", tmp_path)
    assert run.returncode == 1, run.stdout
    failed = [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]
    assert failed == ["no_security_lacks_a_session_lately"]
    assert "2027-03-12: security 2 has no price" in run.stdout
    assert "2027-03-02: security" not in run.stdout
    assert gaps(store) == [(2, date(2027, 3, 2), True), (2, date(2027, 3, 12), True)]

    # Once the newest day is there, the old hole stays counted and fails nothing.
    priced(store, 2, date(2027, 3, 12))
    run = dbt("build", tmp_path)
    assert run.returncode == 0, run.stdout
    assert gaps(store) == [(2, date(2027, 3, 2), True)]


def test_a_day_of_which_the_calendar_says_nothing_is_kept_with_a_null(
    store: Client, tmp_path: Path
) -> None:
    members(store, 1)
    priced(store, 1, date(2027, 3, 1), date(2027, 3, 3))
    dbt("build", tmp_path)  # No calendar was captured.
    assert gaps(store) == [(1, date(2027, 3, 2), None)]

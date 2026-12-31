"""The dbt project in `dbt`, run as `make dbt` runs it, over invented rows.

It is tested from here, because the tables that it reads are `poros`'s.
"""

import os
import subprocess
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.conf import settings

from poros.warehouse.raw.tables import create_tables
from tests.conftest import EODHD_RAW, MARKET_DATA, REFERENCE

PROJECT = Path(__file__).parents[2] / "dbt"
MONDAY, TUESDAY, WEDNESDAY = (date(2027, 1, day) for day in (4, 5, 6))
NEWER = datetime(2027, 1, 9, 1, 30, tzinfo=UTC)
LONG_AGO, FOREVER = datetime(2015, 1, 1, tzinfo=UTC), datetime(2200, 1, 1, tzinfo=UTC)
PRICES = ("open", "high", "low", "close", "adjusted_close", "volume")


def dbt(command: str, folder: Path) -> subprocess.CompletedProcess[str]:
    store = settings.CLICKHOUSE
    address = f"{store['username']}:{store['password']}@{store['host']}:{store['port']}"
    return subprocess.run(  # noqa: PLW1510
        ["uv", "run", "--locked", "--directory", PROJECT, "dbt", command],
        env={
            # Not the whole environment, which can hold keys that dbt has no use for.
            "PATH": os.environ["PATH"],
            "HOME": os.environ["HOME"],
            "POROS_CLICKHOUSE_URL": f"{store['interface']}://{address}/{store['database']}",
            "DO_NOT_TRACK": "1",
            "DBT_TARGET_PATH": str(folder / "target"),
            "DBT_LOG_PATH": str(folder / "logs"),
        },
        capture_output=True,
        text=True,
    )


def build(folder: Path) -> None:
    run = dbt("build", folder)
    assert run.returncode == 0, run.stdout + run.stderr


def failed_checks(folder: Path) -> list[str]:
    """Build, which has to end with an error, and return the names of the checks that failed."""
    run = dbt("build", folder)
    assert run.returncode == 1, run.stdout + run.stderr
    return [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]


def add_bars(
    client: Client, session: date, *bars: tuple[Any, ...], arrived: datetime | None = None
) -> None:
    """Each is a code and its six numbers, all in one capture, which arrives the next morning."""
    arrived = arrived or datetime(session.year, session.month, session.day + 1, 1, 30, tzinfo=UTC)
    client.insert(
        f"{EODHD_RAW}.daily_prices",
        [(session, arrived, code, "US", session, *numbers) for code, *numbers in bars],
        column_names=("session", "arrived_at", "code", "exchange_short_name", "date", *PRICES),
    )


@pytest.fixture
def store(clickhouse: Client) -> Client:
    """AAA is security 1 and BBB is 2, both members. FUND is 3, and in no universe."""
    create_tables(clickhouse)
    codes = [
        (code, number, LONG_AGO, FOREVER) for number, code in enumerate(("AAA", "BBB", "FUND"), 1)
    ]
    clickhouse.insert(f"{REFERENCE}.security_codes", codes)
    members = [("sp-500", number, date(1957, 3, 4), date(2200, 1, 1)) for number in (1, 2)]
    clickhouse.insert(f"{REFERENCE}.universe_members", members)
    return clickhouse


def prices(client: Client, columns: str = "security_id, date, close") -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {MARKET_DATA}.daily_prices ORDER BY security_id, date"
    return [tuple(row) for row in client.query(query).result_rows]


def test_a_members_numbers_come_out_exactly_as_they_went_into_bronze(
    store: Client, tmp_path: Path
) -> None:
    all_places = Decimal("1.123456789012345678")
    very_large = Decimal("99999999999999999999.999999999999999999")
    smallest = Decimal("0.000000000000000001")
    numbers = (all_places, very_large, smallest, Decimal("0.1"), Decimal("-2.5"), Decimal("7.25"))
    add_bars(store, MONDAY, ("AAA", *numbers))
    build(tmp_path)
    assert prices(store, f"security_id, date, {', '.join(PRICES)}") == [(1, MONDAY, *numbers)]


def test_a_day_captured_twice_has_the_newer_captures_row(store: Client, tmp_path: Path) -> None:
    add_bars(store, MONDAY, ("AAA", *[2] * 6), arrived=NEWER)
    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("BBB", *[1] * 6))
    build(tmp_path)
    # The newer capture has no row of BBB, which keeps the one it had.
    assert prices(store, "security_id, date, close, arrived_at") == [
        (1, MONDAY, 2, NEWER.replace(tzinfo=None)),
        (2, MONDAY, 1, datetime(2027, 1, 5, 1, 30)),  # noqa: DTZ001
    ]


def test_only_a_member_has_a_row_on_its_days_and_where_its_code_is_surely_its_own(
    store: Client, tmp_path: Path
) -> None:
    joined = [("sp-500", number, TUESDAY, date(2200, 1, 1)) for number in (4, 5)]
    store.insert(f"{REFERENCE}.universe_members", joined)
    gap = (datetime(2027, 1, 6, tzinfo=UTC), datetime(2027, 1, 7, tzinfo=UTC))
    codes = [
        ("JOINS", 4, LONG_AGO, FOREVER),
        ("DOUBT", 5, LONG_AGO, gap[0]),
        ("DOUBT", 5, gap[1], FOREVER),
    ]
    store.insert(f"{REFERENCE}.security_codes", codes)
    everyone = [(code, *[1] * 6) for code in ("AAA", "FUND", "JOINS", "DOUBT", "NOBODY")]
    for session in (MONDAY, TUESDAY, WEDNESDAY):
        add_bars(store, session, *everyone)
    build(tmp_path)
    assert [row[:2] for row in prices(store)] == [
        *((1, day) for day in (MONDAY, TUESDAY, WEDNESDAY)),
        *((4, day) for day in (TUESDAY, WEDNESDAY)),
        (5, WEDNESDAY),  # Tuesday's capture arrived in the gap.
    ]


@pytest.mark.parametrize("table", ["security_codes", "universe_members"])
def test_a_row_is_gone_once_the_register_takes_its_code_or_member_back(
    store: Client, tmp_path: Path, table: str
) -> None:
    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("BBB", *[1] * 6))
    build(tmp_path)
    assert [row[0] for row in prices(store)] == [1, 2]
    store.command(f"DELETE FROM {REFERENCE}.{table} WHERE security_id = 2")
    build(tmp_path)
    assert [row[0] for row in prices(store)] == [1]


# Good, and as odd as good rows are: a zero volume, or one with decimals, and no adjusted close.
GOOD = {"open": 3, "high": 4, "low": 2, "close": 3, "adjusted_close": None, "volume": 0}


@pytest.mark.parametrize(
    ("bad", "check"),
    [
        pytest.param({"high": 1}, "high_is_not_below_low", id="high below low"),
        pytest.param({"open": 5}, "high_is_not_below_open", id="high below open"),
        pytest.param({"close": 5}, "high_is_not_below_close", id="high below close"),
        pytest.param({"open": 1}, "low_is_not_above_open", id="low above open"),
        pytest.param({"close": 1}, "low_is_not_above_close", id="low above close"),
        pytest.param({"volume": -1}, "volume_is_not_negative", id="negative volume"),
    ],
)
def test_a_bad_number_fails_the_build_by_the_name_of_its_check(
    store: Client, tmp_path: Path, bad: dict[str, int | None], check: str
) -> None:
    add_bars(store, MONDAY, ("AAA", *GOOD.values()), ("BBB", *{**GOOD, **bad}.values()))
    assert check in failed_checks(tmp_path)


@pytest.mark.parametrize("name", ["open", "high", "low", "close"])
def test_a_price_that_is_missing_zero_or_negative_fails_the_build(
    store: Client, tmp_path: Path, name: str
) -> None:
    for session, value in ((MONDAY, None), (TUESDAY, 0), (WEDNESDAY, -1)):
        add_bars(store, session, ("AAA", *{**GOOD, name: value}.values()))
    run = dbt("build", tmp_path)
    assert run.returncode == 1
    assert f"(3 failed row(s)): {name}_is_there_and_above_zero" in run.stdout


def test_a_row_twice_in_one_capture_fails_the_build(store: Client, tmp_path: Path) -> None:
    add_bars(store, MONDAY, ("AAA", *GOOD.values()), ("AAA", *GOOD.values()))
    assert failed_checks(tmp_path) == ["one_row_for_each_security_and_day"]


def test_a_row_without_a_security_fails_the_build(store: Client, tmp_path: Path) -> None:
    store.insert(f"{REFERENCE}.security_codes", [("LOST", 0, LONG_AGO, FOREVER)])
    member = ("sp-500", 0, date(1957, 3, 4), date(2200, 1, 1))
    store.insert(f"{REFERENCE}.universe_members", [member])
    add_bars(store, MONDAY, ("LOST", *GOOD.values()))
    assert failed_checks(tmp_path) == ["security_id_is_there"]

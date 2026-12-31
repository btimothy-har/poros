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
from tests.conftest import BRONZE, REFERENCE, SILVER

PROJECT = Path(__file__).parents[2] / "dbt"
MONDAY, TUESDAY = date(2027, 1, 4), date(2027, 1, 5)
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


def add_bars(client: Client, session: date, *bars: tuple[Any, ...]) -> None:
    """Each is a code and its six numbers, all in one capture of the session."""
    arrived = datetime(session.year, session.month, session.day + 1, 1, 30, tzinfo=UTC)
    client.insert(
        f"{BRONZE}.daily_prices",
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


def test_a_members_numbers_come_out_exactly_as_they_went_into_bronze(
    store: Client, tmp_path: Path
) -> None:
    all_places = Decimal("1.123456789012345678")
    very_large = Decimal("99999999999999999999.999999999999999999")
    smallest = Decimal("-0.000000000000000001")
    numbers = (
        all_places,
        very_large,
        None,
        smallest,
        Decimal("0.1"),
        Decimal(12345678901234567890),
    )
    add_bars(store, MONDAY, ("AAA", *numbers), ("BBB", *[None] * 6), ("FUND", *numbers))
    build(tmp_path)
    found = store.query(
        f"SELECT security_id, date, {', '.join(PRICES)}"
        f" FROM {SILVER}.trial_prices ORDER BY security_id"
    ).result_rows
    assert found == [(1, MONDAY, *numbers), (2, MONDAY, *[None] * 6)]


def test_a_new_session_adds_a_part_and_leaves_the_others_as_they_were(
    store: Client, tmp_path: Path
) -> None:
    def parts() -> dict[str, tuple[int, datetime]]:
        found = store.query(
            "SELECT name, rows, modification_time FROM system.parts"
            f" WHERE active AND database = '{SILVER}' AND table = 'trial_prices'"
        ).result_rows
        return {name: (rows, written) for name, rows, written in found}

    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("BBB", *[1] * 6))
    build(tmp_path)
    store.command(
        f"SYSTEM STOP MERGES {SILVER}.trial_prices"
    )  # ClickHouse may join small parts at any time.
    before = parts()
    add_bars(store, TUESDAY, ("AAA", *[2] * 6))
    build(tmp_path)
    after = parts()
    assert before.items() <= after.items()
    assert [after[name][0] for name in after.keys() - before.keys()] == [1]
    build(tmp_path)
    assert parts() == after


def test_a_bar_whose_code_gets_its_security_later_comes_in_with_the_next_build(
    store: Client, tmp_path: Path
) -> None:
    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("LATE", *[2] * 6))
    build(tmp_path)
    store.insert(f"{REFERENCE}.security_codes", [("LATE", 4, LONG_AGO, FOREVER)])
    store.insert(
        f"{REFERENCE}.universe_members", [("sp-500", 4, date(1957, 3, 4), date(2200, 1, 1))]
    )
    build(tmp_path)
    found = store.query(
        f"SELECT security_id, close FROM {SILVER}.trial_prices ORDER BY security_id"
    )
    assert found.result_rows == [(1, 1), (4, 2)]


@pytest.mark.parametrize(
    ("bad_row", "failed"),
    [
        pytest.param("*", "unique_trial_prices", id="a row twice in one capture"),
        pytest.param(
            "* REPLACE (NULL AS security_id)",
            "not_null_trial_prices_security_id",
            id="a row of no security",
        ),
    ],
)
def test_dbts_tests_pass_on_good_rows_and_fail_on_a_bad_one(
    store: Client, tmp_path: Path, bad_row: str, failed: str
) -> None:
    add_bars(store, MONDAY, ("AAA", *[1] * 6))
    build(tmp_path)
    # The model's own column takes no null, so the bad row goes into a table that does.
    store.command(
        f"CREATE TABLE {SILVER}.bad ENGINE = MergeTree ORDER BY tuple() AS SELECT"
        f" * REPLACE (toNullable(security_id) AS security_id) FROM {SILVER}.trial_prices"
    )
    store.command(f"INSERT INTO {SILVER}.bad SELECT {bad_row} FROM {SILVER}.trial_prices")
    store.command(f"EXCHANGE TABLES {SILVER}.bad AND {SILVER}.trial_prices")
    run = dbt("test", tmp_path)
    assert run.returncode == 1
    assert [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line][
        0
    ].startswith(failed)
    assert "1 success | 1 error" in run.stdout

"""A store that still has its tables under the names of version 0.5.0, and what becomes of it when
the daily run's commands reach it. The old tables are made by that version's own statements."""

from datetime import UTC, date, datetime
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.httpclient import HttpClient
from django.conf import settings
from django.core.management import CommandError, call_command

from tests.conftest import EODHD_RAW, REFERENCE

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("archive")]

_WINDOW = "non_replicated_deduplication_window = 100"
OLD = {
    "bronze_bars": """session Date, arrived_at DateTime64(6, 'UTC'), code String,
        exchange_short_name LowCardinality(String), date Date, open Nullable(Decimal(38, 18)),
        high Nullable(Decimal(38, 18)), low Nullable(Decimal(38, 18)),
        close Nullable(Decimal(38, 18)), adjusted_close Nullable(Decimal(38, 18)),
        volume Nullable(Decimal(38, 18)))
        ENGINE = MergeTree ORDER BY (session, arrived_at, code)""",
    "bronze_splits": """session Date, arrived_at DateTime64(6, 'UTC'), code String,
        exchange LowCardinality(String), date Date, split String)
        ENGINE = MergeTree ORDER BY (session, arrived_at, code)""",
    "bronze_dividends": """session Date, arrived_at DateTime64(6, 'UTC'), code String,
        exchange LowCardinality(String), date Date, dividend Decimal(38, 18),
        currency LowCardinality(String), unadjustedValue Decimal(38, 18),
        declarationDate Nullable(Date), recordDate Nullable(Date), paymentDate Nullable(Date),
        period LowCardinality(Nullable(String)))
        ENGINE = MergeTree ORDER BY (session, arrived_at, code)""",
    "spine_code": f"""code String, security_id Int64, arrived_since DateTime64(6, 'UTC'),
        arrived_until DateTime64(6, 'UTC'))
        ENGINE = MergeTree ORDER BY (code, arrived_since) SETTINGS {_WINDOW}""",
    "spine_member": f"""universe String, security_id Int64, day_since Date32, day_until Date32)
        ENGINE = MergeTree ORDER BY (universe, security_id, day_since) SETTINGS {_WINDOW}""",
    "spine_sector": f"""security_id Int64, sector String, day_since Date32, day_until Date32)
        ENGINE = MergeTree ORDER BY (security_id, day_since) SETTINGS {_WINDOW}""",
}
NEW = {
    "bronze_bars": f"{EODHD_RAW}.daily_prices",
    "bronze_splits": f"{EODHD_RAW}.splits",
    "bronze_dividends": f"{EODHD_RAW}.dividends",
    "spine_code": f"{REFERENCE}.security_codes",
    "spine_member": f"{REFERENCE}.universe_members",
    "spine_sector": f"{REFERENCE}.security_sectors",
}
# The tables that came after the move, and had no old name.
LATER = {
    f"{EODHD_RAW}.symbols",
    f"{EODHD_RAW}.news",
    f"{EODHD_RAW}.symbol_changes",
    f"{EODHD_RAW}.exchange_holidays",
    f"{EODHD_RAW}.exchange_early_closes",
    f"{EODHD_RAW}.earnings_calendar",
    f"{EODHD_RAW}.economic_events",
    f"{REFERENCE}.securities",
    f"{REFERENCE}.provider_adjustments",
}
EVERY = {*NEW.values(), *LATER}
MONDAY, ARRIVED = date(2027, 1, 4), datetime(2027, 1, 5, 1, 30, tzinfo=UTC)
RAW = ("bronze_bars", "bronze_splits", "bronze_dividends")
# Later files change these two, which rewrites them once. The others stay as they were made.
CHANGED = ("bronze_splits", "bronze_dividends")


def make_old_tables(client: Client) -> None:
    """The six tables. Each raw one has one part, with two rows."""
    for name, definition in OLD.items():
        client.command(f"CREATE TABLE {name} ({definition}")
    for name in RAW:
        client.command(f"ALTER TABLE {name} MODIFY SETTING {_WINDOW}")
        client.insert(
            name,
            [(MONDAY, ARRIVED, code, MONDAY) for code in ("AAA", "BBB")],
            column_names=("session", "arrived_at", "code", "date"),
        )


def stopped_copy(client: Client) -> None:
    """What a copy of version 0.5.0 leaves when it is stopped before it puts its tables in place."""
    client.command("CREATE TABLE spine_code_new AS spine_code")


def daily() -> None:
    """The two commands of `daily` that write to ClickHouse, in its order."""
    call_command("universe", "copy")
    call_command("load")


def tables(client: Client) -> set[str]:
    """What this copy has. A table in the address's own database stands without the database."""
    own = settings.TEST_DATABASE
    found = client.query(
        f"SELECT concat(database, '.', name) FROM system.tables WHERE startsWith(database, '{own}')"
    )
    return {row[0].removeprefix(f"{own}.") for row in found.result_rows}


def rows(client: Client, name: str) -> list[tuple[Any, ...]]:
    return [tuple(row) for row in client.query(f"SELECT * FROM {name} ORDER BY code").result_rows]


def parts(client: Client, *names: str) -> list[tuple[Any, ...]]:
    """Every part this copy has, or those of the named tables: its name, rows, the time it was
    written, and its folder."""
    named = f" AND table IN {names}" if names else ""
    found = client.query(
        "SELECT name, rows, modification_time, path FROM system.parts"
        f" WHERE active AND startsWith(database, '{settings.TEST_DATABASE}'){named} ORDER BY path"
    )
    return [tuple(row) for row in found.result_rows]


def test_the_daily_run_renames_the_old_tables_with_their_rows_and_rewrites_no_bar(
    clickhouse: Client,
) -> None:
    make_old_tables(clickhouse)
    stopped_copy(clickhouse)
    old_rows = {name: rows(clickhouse, name) for name in RAW}
    assert [found[1] for found in parts(clickhouse)] == [2, 2, 2]
    old_bars = parts(clickhouse, "bronze_bars", "daily_prices")
    daily()
    assert tables(clickhouse) == EVERY
    for name in RAW:
        added: tuple[dict[str, str], ...] = ({},) if name in CHANGED else ()  # `untyped`.
        assert rows(clickhouse, NEW[name]) == [(*row, *added) for row in old_rows[name]]
    assert parts(clickhouse, "bronze_bars", "daily_prices") == old_bars
    moved = parts(clickhouse)
    for _ in range(2):
        daily()
        assert tables(clickhouse) == EVERY
        assert parts(clickhouse) == moved


def test_a_fresh_store_gets_the_new_tables_alone_defined_as_the_old_ones_were(
    clickhouse: Client,
) -> None:
    daily()
    assert tables(clickhouse) == EVERY
    make_old_tables(clickhouse)
    for old, new in NEW.items():
        if old in CHANGED:
            continue
        defined = str(clickhouse.command(f"SHOW CREATE TABLE {new}"))
        before = str(clickhouse.command(f"SHOW CREATE TABLE {old}"))
        assert defined.replace(new, "") == before.replace(f"{settings.TEST_DATABASE}.{old}", "")


def test_a_move_that_is_cut_off_is_finished_by_the_next_run(
    clickhouse: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_old_tables(clickhouse)
    old_bars = parts(clickhouse, "bronze_bars", "daily_prices")
    command = HttpClient.command

    def cut_off(client: HttpClient, statement: str, *arguments: Any, **options: Any) -> Any:
        if statement.startswith("RENAME") and "bronze_dividends" in statement:  # The third.
            raise KeyboardInterrupt
        return command(client, statement, *arguments, **options)

    with monkeypatch.context() as patch:
        patch.setattr(HttpClient, "command", cut_off)
        with pytest.raises(KeyboardInterrupt):
            daily()
    left = set(OLD) - {"bronze_bars", "bronze_splits"}
    assert tables(clickhouse) == left | {NEW["bronze_bars"], NEW["bronze_splits"]}
    daily()
    assert tables(clickhouse) == EVERY
    assert parts(clickhouse, "bronze_bars", "daily_prices") == old_bars


def test_the_check_of_a_store_with_the_old_names_finds_its_tables(
    clickhouse: Client, capsys: pytest.CaptureFixture[str]
) -> None:
    make_old_tables(clickhouse)
    with pytest.raises(CommandError, match="0 captures with more rows than their file, 1 not"):
        call_command("load", "bars", check=True)
    assert "it is not in the archive" in capsys.readouterr().err


def test_the_check_of_a_store_without_tables_fails_and_makes_none(clickhouse: Client) -> None:
    with pytest.raises(CommandError, match="not checked: ClickHouse failed"):
        call_command("load", check=True)
    assert tables(clickhouse) == set()
    assert clickhouse.command(f"EXISTS DATABASE {EODHD_RAW}") == 0


def test_an_old_table_beside_its_new_one_is_left_with_its_rows(clickhouse: Client) -> None:
    daily()
    clickhouse.insert(NEW["bronze_bars"], [(MONDAY, "NEW")], column_names=("session", "code"))
    make_old_tables(clickhouse)  # As version 0.5.0 does when it runs again.
    daily()
    assert [row[2] for row in rows(clickhouse, NEW["bronze_bars"])] == ["NEW"]
    assert [row[2] for row in rows(clickhouse, "bronze_bars")] == ["AAA", "BBB"]

"""`poros load earnings-calendar`, on invented captures and this copy's own ClickHouse database.
What it shares with `load bars` is tested there."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import land
from tests.conftest import EODHD_RAW

MONDAY, TUESDAY = date(2027, 1, 4), date(2027, 1, 5)


def report(code: str = "AAA.US", **fields: Any) -> dict[str, Any]:
    return {
        "code": code,
        "report_date": "2027-02-10",
        "date": "2026-12-31",
        "before_after_market": "BeforeMarket",
        "currency": "USD",
        "actual": None,
        "estimate": 1.25,
        "difference": 0,
        "percent": None,
        **fields,
    }


def landed(archive: Path, day: date, *rows: dict[str, Any] | str, body: str = "") -> None:
    """A capture of the calendar as it was asked for on `day`. A row may be its JSON's text."""
    listed = ",".join(row if isinstance(row, str) else json.dumps(row) for row in rows)
    arrived = datetime(day.year, day.month, day.day, 13, 0, tzinfo=UTC)
    content = body or f'{{"type": "Earnings", "earnings": [{listed}]}}'
    land(
        archive,
        DATASETS["earnings-calendar"],
        day,
        params={},
        requested_at=arrived,
        arrived_at=arrived,
        content=content.encode(),
    )


def rows(client: Client, columns: str) -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {EODHD_RAW}.earnings_calendar ORDER BY ALL"
    return [tuple(row) for row in client.query(query).result_rows]


def test_every_row_of_every_capture_is_there_as_it_was_sent(
    archive: Path, clickhouse: Client
) -> None:
    # Written into the text itself, because a float of Python's would lose its last digits.
    exact = json.dumps(report(estimate="HERE")).replace('"HERE"', "-0.123456789012345678")
    landed(archive, MONDAY, exact, report("ZZZ.LSE", before_after_market=None, estimate=None))
    landed(archive, TUESDAY, report(actual=2, difference="n/a", report_date="0000-00-00"))
    call_command("load", "earnings-calendar")
    call_command("load", "earnings-calendar")
    columns = "session, code, report_date, date, before_after_market, estimate, actual, untyped"
    assert rows(clickhouse, columns) == [
        (
            MONDAY,
            "AAA.US",
            date(2027, 2, 10),
            date(2026, 12, 31),
            "BeforeMarket",
            Decimal("-0.123456789012345678"),
            None,
            {},
        ),
        (MONDAY, "ZZZ.LSE", date(2027, 2, 10), date(2026, 12, 31), None, None, None, {}),
        (
            TUESDAY,
            "AAA.US",
            None,
            date(2026, 12, 31),
            "BeforeMarket",
            Decimal("1.25"),
            Decimal(2),
            {"difference": '"n/a"', "report_date": '"0000-00-00"'},
        ),
    ]


def test_an_answer_without_a_list_of_rows_is_refused_and_the_others_are_loaded(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, MONDAY, body="[]")
    landed(archive, TUESDAY, report())
    with pytest.raises(CommandError, match="1 captures not loaded: earnings-calendar/2027-01-04"):
        call_command("load", "earnings-calendar")
    assert rows(clickhouse, "session") == [(TUESDAY,)]

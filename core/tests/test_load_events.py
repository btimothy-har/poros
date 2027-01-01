"""`poros load economic-events`, on invented captures and this copy's own ClickHouse database.
What it shares with `load news` and `load bars` is tested there."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from clickhouse_connect.driver.client import Client
from django.core.management import call_command

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Page, land_pages
from tests.conftest import EODHD_RAW

MONDAY, TUESDAY = date(2027, 1, 4), date(2027, 1, 5)


def release(number: str = "invented-1", **fields: Any) -> dict[str, Any]:
    return {
        "id": number,
        "type": "Invented Index",
        "category": "Invented",
        "importance": "Invented",
        "status": "Invented",
        "country": "US",
        "date": "2027-01-13 13:30:00",
        "period": "Dec 2026",
        "comparison": "mom",
        "actual": None,
        "estimate": 1.5,
        "previous": 2,
        "previous_revised_from": None,
        "change": None,
        "change_percentage": None,
        "unit": "%",
        "scale": None,
        "updated_at": 1798000000,
        **fields,
    }


def landed(archive: Path, day: date, *pages: list[Any]) -> None:
    """A capture of the releases as it was asked for on `day`. A row may be its JSON's text."""
    asked = datetime(day.year, day.month, day.day, 13, 0, tzinfo=UTC)
    land_pages(
        archive,
        DATASETS["economic-events"],
        day,
        [
            Page(
                params={"offset": str(number * 1000)},
                requested_at=asked + timedelta(seconds=number),
                arrived_at=asked + timedelta(seconds=number, milliseconds=500),
                content=(
                    "["
                    + ",".join(row if isinstance(row, str) else json.dumps(row) for row in page)
                    + "]"
                ).encode(),
            )
            for number, page in enumerate(pages)
        ],
    )


def rows(client: Client, columns: str) -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {EODHD_RAW}.economic_events ORDER BY ALL"
    return [tuple(row) for row in client.query(query).result_rows]


def test_every_row_of_every_page_and_capture_is_there_as_it_was_sent(
    archive: Path, clickhouse: Client
) -> None:
    # Written into the text itself, because a float of Python's would lose its last digits.
    exact = json.dumps(release(actual="HERE")).replace('"HERE"', "-0.123456789012345678")
    landed(archive, MONDAY, [exact], [release("invented-2", estimate=None, date=None)])
    odd = release(date="2027-01-13T13:30:00Z", scale=3, updated_at=1.5, actual=7)
    # A whole number too large for anything, which only its text can be.
    huge = json.dumps(release("invented-3", updated_at="HERE")).replace('"HERE"', "1e1000000")
    landed(archive, TUESDAY, [odd, huge])
    call_command("load", "economic-events")
    call_command("load", "economic-events")
    columns = "session, id, date, actual, estimate, previous, scale, updated_at, untyped"
    assert rows(clickhouse, columns) == [
        (
            MONDAY,
            "invented-1",
            "2027-01-13 13:30:00",
            Decimal("-0.123456789012345678"),
            Decimal("1.5"),
            Decimal(2),
            None,
            1798000000,
            {},
        ),
        (MONDAY, "invented-2", None, None, None, Decimal(2), None, 1798000000, {}),
        (
            TUESDAY,
            "invented-1",
            None,
            Decimal(7),
            Decimal("1.5"),
            Decimal(2),
            None,
            None,
            {"date": '"2027-01-13T13:30:00Z"', "scale": "3", "updated_at": "1.5"},
        ),
        (
            TUESDAY,
            "invented-3",
            "2027-01-13 13:30:00",
            None,
            Decimal("1.5"),
            Decimal(2),
            None,
            None,
            {"updated_at": "1E+1000000"},
        ),
    ]

"""Bars, from landing into the table `bronze_bars`, with nothing removed and nothing corrected."""

import json
from datetime import UTC, date, datetime
from decimal import Context, Decimal, Inexact, InvalidOperation
from typing import Any

from clickhouse_connect.driver.client import Client

from poros.warehouse.capture.landing import Capture, LandingError, load

_TABLE = "bronze_bars"
_KEYS = ("code", "exchange_short_name", "date")
_NUMBERS = ("open", "high", "low", "close", "adjusted_close", "volume")
_COLUMNS = ("session", "arrived_at", *_KEYS, *_NUMBERS)

# The numbers' type is Decimal(38, 18). ClickHouse and its client both cut off further decimals
# without a word, so a number is tried here first, where losing a digit is an error.
_EXACT = Context(prec=38, traps=[Inexact, InvalidOperation])
_LAST_PLACE = Decimal("1e-18")

# What ClickHouse's Date can hold.
_FIRST_DATE, _LAST_DATE = date(1970, 1, 1), date(2149, 6, 6)

type Row = tuple[Any, ...]


class UnloadableError(Exception):
    """A capture cannot be loaded as it stands. The message says why."""


def held(client: Client) -> set[tuple[date, datetime]]:
    """The session and arrival of every capture in the table, which is the only record of them."""
    result = client.query(f"SELECT DISTINCT session, arrived_at FROM {_TABLE}")
    return {(session, arrived_at.replace(tzinfo=UTC)) for session, arrived_at in result.result_rows}


def read(capture: Capture) -> list[Row]:
    """Return all of a capture's rows as the table takes them, or raise UnloadableError."""
    try:
        content = load(capture)
    except LandingError as error:
        raise UnloadableError(str(error)) from error
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UnloadableError(
            f"its files cannot be read ({type(error).__name__}: {error})"
        ) from error
    if not content:
        raise UnloadableError("the body is empty")
    try:
        # Each number goes from its text to a Decimal, and an object to a tuple of its pairs, which
        # still shows a field that is there twice.
        answer = json.loads(
            content, parse_float=_decimal, parse_int=_decimal, object_pairs_hook=tuple
        )
    except (ValueError, RecursionError) as error:
        raise UnloadableError(f"the body is not JSON ({error})") from error
    if not isinstance(answer, list):
        raise UnloadableError("the body is not a list of rows")
    return [
        (capture.session, capture.arrived_at, *_fields(number, pairs))
        for number, pairs in enumerate(answer, start=1)
    ]


def insert(client: Client, rows: list[Row]) -> None:
    """Write one capture's rows in one insert, so that all of them are in the table or none.

    ClickHouse makes one part of an insert below about a million rows and 256 MB.
    """
    # By default the server collects small inserts and writes them later, together.
    client.insert(_TABLE, rows, column_names=_COLUMNS, settings={"async_insert": 0})


def _decimal(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation:
        # An exponent beyond even Decimal's. No column holds infinity, so its row is refused.
        return Decimal("Infinity")


def _fields(number: int, pairs: Any) -> Row:
    if not isinstance(pairs, tuple):
        raise UnloadableError(f"row {number} is not an object")
    row = dict(pairs)
    if len(row) != len(pairs):
        raise UnloadableError(f"row {number} has a field twice")
    if unknown := sorted(row.keys() - {*_KEYS, *_NUMBERS}):
        raise UnloadableError(f"row {number} has unknown fields: {', '.join(unknown)}")
    for name in _KEYS:
        if not (isinstance(row.get(name), str) and row[name]):
            raise UnloadableError(f"row {number}: {name} is not a text, or is empty")
        # JSON can escape half of a surrogate pair, which is no character and cannot be sent.
        if any("\ud800" <= character <= "\udfff" for character in row[name]):
            raise UnloadableError(f"row {number}: {name} has a broken character")
    return (
        row["code"],
        row["exchange_short_name"],
        _date(number, row["date"]),
        *(_number(number, name, row.get(name)) for name in _NUMBERS),
    )


def _date(number: int, text: str) -> date:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        day = None
    # Python also takes other forms, such as 20270104.
    if day is None or day.isoformat() != text or not _FIRST_DATE <= day <= _LAST_DATE:
        raise UnloadableError(f"row {number}: date is not a day as YYYY-MM-DD that the table holds")
    return day


def _number(number: int, name: str, value: Any) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, Decimal):
        raise UnloadableError(f"row {number}: {name} is not a number")
    try:
        return _EXACT.quantize(value, _LAST_PLACE)
    except (Inexact, InvalidOperation) as error:
        raise UnloadableError(
            f"row {number}: {name} has more digits than the table holds, "
            "which is 20 before the point and 18 after"
        ) from error

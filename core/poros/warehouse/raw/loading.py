"""What every raw table's load shares: from a capture's bytes to its rows, and into ClickHouse.

A dataset is a `Table`: its name, for each of the provider's fields the rule that reads it, and
whether a row with a value that no rule takes is kept or keeps out its capture.
"""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Context, Decimal, Inexact, InvalidOperation
from typing import Any

from clickhouse_connect.driver.client import Client

from poros.warehouse.capture.landing import Capture, LandingError, load
from poros.warehouse.raw.tables import EODHD_RAW, full_name

# A number's type is Decimal(38, 18). ClickHouse and its client both cut off further decimals
# without a word, so a number is tried here first, where losing a digit is an error.
_EXACT = Context(prec=38, traps=[Inexact, InvalidOperation])
_LAST_PLACE = Decimal("1e-18")
# A number that is sent as a text: digits, with at most a sign and a point.
_PLAIN_DECIMAL = re.compile(r"-?[0-9]+(\.[0-9]+)?")

# What ClickHouse's Date can hold.
_FIRST_DATE, _LAST_DATE = date(1970, 1, 1), date(2149, 6, 6)

type Row = tuple[Any, ...]
# What a column holds for a value that could not be typed, when it is not null. The code is in every
# table's sorting key, which cannot take null. The symbol list names it `Code`.
_NOTHING = {"code": "", "Code": ""}
# Takes the row's number, the field's name and its value, None when it is missing, and returns
# what the column takes, or raises UnloadableError.
type Rule = Callable[[int, str, Any], Any]


class UnloadableError(Exception):
    """A capture cannot be loaded as it stands. The message says why."""


@dataclass(frozen=True)
class Table:
    """A raw table. After the capture's two columns it has one for each field, in this order.

    With `keeps_untyped`, a value that its rule refuses is left out of its column, and a last
    column, `untyped`, names the field and what was written.
    """

    name: str
    fields: Mapping[str, Rule]
    keeps_untyped: bool = False

    def held(self, client: Client) -> set[tuple[date, datetime]]:
        """The session and arrival of every capture in the table, the only record of them."""
        result = client.query(f"SELECT DISTINCT session, arrived_at FROM {self._in(client)}")
        return {
            (session, arrived_at.replace(tzinfo=UTC)) for session, arrived_at in result.result_rows
        }

    def rows_held(self, client: Client) -> dict[tuple[date, datetime], int]:
        """How many rows the table has of each capture in it."""
        result = client.query(
            f"SELECT session, arrived_at, count() FROM {self._in(client)}"
            " GROUP BY session, arrived_at"
        )
        return {
            (session, arrived_at.replace(tzinfo=UTC)): count
            for session, arrived_at, count in result.result_rows
        }

    def rows_landed(self, capture: Capture) -> int:
        """How many rows a capture's file has, or raise UnloadableError."""
        return len(_answer(capture))

    def read(self, capture: Capture) -> list[Row]:
        """Return all of a capture's rows as the table takes them, or raise UnloadableError."""
        return [
            (capture.session, capture.arrived_at, *self._values(number, pairs))
            for number, pairs in enumerate(_answer(capture), start=1)
        ]

    def insert(self, client: Client, rows: list[Row]) -> None:
        """Write one capture's rows in one insert, so that all of them are in the table or none.

        ClickHouse makes one part of an insert below about a million rows and 256 MB.

        The client sends an insert again when the connection closes before the answer, even when
        the first one went in. The table's deduplication window keeps the second one out.
        """
        # By default the server collects small inserts and writes them later, together.
        extra = ("untyped",) if self.keeps_untyped else ()
        client.insert(
            self._in(client),
            rows,
            column_names=("session", "arrived_at", *self.fields, *extra),
            settings={"async_insert": 0},
        )

    def untyped_in(self, rows: list[Row]) -> int:
        """How many values of the rows that `read` returned could not be typed."""
        return sum(len(row[-1]) for row in rows) if self.keeps_untyped else 0

    def _in(self, client: Client) -> str:
        return full_name(client, EODHD_RAW, self.name)

    def _values(self, number: int, pairs: Any) -> Row:
        if not isinstance(pairs, tuple):
            raise UnloadableError(f"row {number} is not an object")
        row = dict(pairs)
        if len(row) != len(pairs):
            raise UnloadableError(f"row {number} has a field twice")
        if unknown := sorted(row.keys() - self.fields.keys()):
            raise UnloadableError(f"row {number} has unknown fields: {', '.join(unknown)}")
        if not self.keeps_untyped:
            return tuple(rule(number, name, row.get(name)) for name, rule in self.fields.items())
        values, untyped = [], {}
        for name, rule in self.fields.items():
            try:
                values.append(rule(number, name, row.get(name)))
            except UnloadableError:
                values.append(_NOTHING.get(name))
                untyped[name] = _written(row[name]) if name in row else ""
        return (*values, untyped)


def text(number: int, name: str, value: Any) -> str:
    """A text that has to be there and say something."""
    if not (isinstance(value, str) and value):
        raise UnloadableError(f"row {number}: {name} is not a text, or is empty")
    return _whole_characters(number, name, value)


def optional_text(number: int, name: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise UnloadableError(f"row {number}: {name} is not a text")
    return _whole_characters(number, name, value)


def day(number: int, name: str, value: Any) -> date:
    """A date that has to be there, as `YYYY-MM-DD`."""
    written = text(number, name, value)
    try:
        found = date.fromisoformat(written)
    except ValueError:
        found = None
    # Python also takes other forms, such as 20270104.
    if found is None or found.isoformat() != written or not _FIRST_DATE <= found <= _LAST_DATE:
        raise UnloadableError(
            f"row {number}: {name} is not a day as YYYY-MM-DD that the table holds"
        )
    return found


def optional_day(number: int, name: str, value: Any) -> date | None:
    return None if value is None else day(number, name, value)


def optional_number(number: int, name: str, value: Any) -> Decimal | None:
    """A JSON number."""
    if value is None:
        return None
    if not isinstance(value, Decimal):
        raise UnloadableError(f"row {number}: {name} is not a number")
    return _exact(number, name, value)


def decimal_text(number: int, name: str, value: Any) -> Decimal:
    """A number that the provider sends as a text, and that has to be there."""
    if not (isinstance(value, str) and _PLAIN_DECIMAL.fullmatch(value)):
        raise UnloadableError(f"row {number}: {name} is not a text with a plain decimal")
    return _exact(number, name, Decimal(value))


def _written(value: Any) -> str:
    """A value as JSON, for `untyped`. A number keeps its value, not always its spelling."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list | tuple):
        return "a list or an object, which only landing has"
    # All in ASCII, so half of a surrogate pair is kept as its escape and can be sent.
    return json.dumps(value)


def _answer(capture: Capture) -> list[Any]:
    """The capture's list, with each JSON number as a Decimal and each object as its pairs."""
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
    return answer


def _decimal(written: str) -> Decimal:
    try:
        return Decimal(written)
    except InvalidOperation:
        # An exponent beyond even Decimal's. No column holds infinity, so its row is refused.
        return Decimal("Infinity")


def _exact(number: int, name: str, value: Decimal) -> Decimal:
    try:
        return _EXACT.quantize(value, _LAST_PLACE)
    except (Inexact, InvalidOperation) as error:
        raise UnloadableError(
            f"row {number}: {name} has more digits than the table holds, "
            "which is 20 before the point and 18 after"
        ) from error


def _whole_characters(number: int, name: str, value: str) -> str:
    # JSON can escape half of a surrogate pair, which is no character and cannot be sent.
    if any("\ud800" <= character <= "\udfff" for character in value):
        raise UnloadableError(f"row {number}: {name} has a broken character")
    return value

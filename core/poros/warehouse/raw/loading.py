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
from pathlib import Path
from typing import Any

from clickhouse_connect.driver.client import Client

from poros.warehouse.capture.landing import (
    Capture,
    LandingError,
    load,
    load_pages,
    page_files,
    requested_at,
)
from poros.warehouse.raw.tables import EODHD_RAW, full_name

# A number's type is Decimal(38, 18). ClickHouse and its client both cut off further decimals
# without a word, so a number is tried here first, where losing a digit is an error.
_EXACT = Context(prec=38, traps=[Inexact, InvalidOperation])
_LAST_PLACE = Decimal("1e-18")
# A number that is sent as a text: digits, with at most a sign and a point.
_PLAIN_DECIMAL = re.compile(r"-?[0-9]+(\.[0-9]+)?")
# A day and a time of day, as the provider writes them where it names no time zone.
_CLOCK = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")

# What ClickHouse's Date can hold.
_FIRST_DATE, _LAST_DATE = date(1970, 1, 1), date(2149, 6, 6)
# What its DateTime64 surely holds, with room to spare.
_FIRST_YEAR, _LAST_YEAR = 1970, 2200

type Row = tuple[Any, ...]
# What a column holds for a value that could not be typed, when it is not null. The code is in every
# table's sorting key, which cannot take null. The symbol list names it `Code`. A list and a map
# cannot take null either.
_NOTHING: dict[str, Any] = {
    "code": "",
    "Code": "",
    "id": "",
    "old_symbol": "",
    "new_symbol": "",
    "symbols": [],
    "tags": [],
    "sentiment": {},
}
# Takes the row's number, the field's name and its value, None when it is missing, and returns
# what the column takes, or raises UnloadableError.
type Rule = Callable[[int, str, Any], Any]


class UnloadableError(Exception):
    """A capture cannot be loaded as it stands. The message says why, and `file` is the one at
    fault, when it is one response of the capture."""

    def __init__(self, reason: str, file: Path | None = None) -> None:
        super().__init__(reason)
        self.file = file


@dataclass(frozen=True)
class Table:
    """A raw table. After the capture's two columns it has one for each field, in this order.

    With `keeps_untyped`, a value that its rule refuses is left out of its column, and a last
    column, `untyped`, names the field and what was written.

    With `paged`, a capture is many pages, whose rows are all its rows. The capture's two columns
    are then followed by `requested_at`, when its first page was asked for.

    With `rows_under`, a response is an object, and its rows are the list under this name. With
    `values_under`, its rows are the values of the object under this name. An empty list there is
    no rows.
    """

    name: str
    fields: Mapping[str, Rule]
    keeps_untyped: bool = False
    paged: bool = False
    rows_under: str | None = None
    values_under: str | None = None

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
        return sum(len(rows) for _, rows in self._answer(capture))

    def read(self, capture: Capture) -> list[Row]:
        """Return all of a capture's rows as the table takes them, or raise UnloadableError."""
        answer = self._answer(capture)
        first = (capture.session, capture.arrived_at, *self._requested(capture))
        rows = []
        for file, sent in answer:
            try:
                rows += [(*first, *self._values(number, row)) for number, row in enumerate(sent, 1)]
            except UnloadableError as error:
                raise UnloadableError(str(error), file) from error
        return rows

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
            column_names=(
                "session",
                "arrived_at",
                *(("requested_at",) if self.paged else ()),
                *self.fields,
                *extra,
            ),
            settings={"async_insert": 0},
        )

    def untyped_in(self, rows: list[Row]) -> int:
        """How many values of the rows that `read` returned could not be typed."""
        return sum(len(row[-1]) for row in rows) if self.keeps_untyped else 0

    def _answer(self, capture: Capture) -> list[tuple[Path, list[Any]]]:
        return _answer(
            capture, paged=self.paged, rows_under=self.rows_under, values_under=self.values_under
        )

    def _requested(self, capture: Capture) -> tuple[datetime, ...]:
        if not self.paged:
            return ()
        try:
            return (requested_at(capture),)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise _unreadable(error) from error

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


def optional_moment(number: int, name: str, value: Any) -> datetime | None:
    """A moment with its time zone, as `2027-01-04T13:00:00+00:00`, in UTC."""
    if value is None:
        return None
    written = text(number, name, value)
    try:
        found = datetime.fromisoformat(written)
    except ValueError:
        found = None
    if found is None or found.tzinfo is None or not _FIRST_YEAR <= found.year < _LAST_YEAR:
        raise UnloadableError(f"row {number}: {name} is not a moment with a time zone")
    return found.astimezone(UTC)


def optional_clock(number: int, name: str, value: Any) -> str | None:
    """A day and a time of day without a time zone, as `2027-01-04 13:30:00`. It stays a text,
    since which moment it is depends on the zone."""
    if value is None:
        return None
    written = text(number, name, value)
    try:
        found = datetime.fromisoformat(written) if _CLOCK.fullmatch(written) else None
    except ValueError:
        found = None
    if found is None or not _FIRST_YEAR <= found.year < _LAST_YEAR:
        raise UnloadableError(f"row {number}: {name} is not a day and a time of day")
    return written


def optional_whole(number: int, name: str, value: Any) -> int | None:
    """A JSON number without a fraction, which an Int64 holds."""
    if value is None:
        return None
    # The range comes first, and by comparisons alone: arithmetic on a number with a huge
    # exponent, even `abs`, raises an error that nothing here would catch.
    if not (
        isinstance(value, Decimal)
        and -(2**63) <= value < 2**63
        and value == value.to_integral_value()
    ):
        raise UnloadableError(f"row {number}: {name} is not a whole number that the table holds")
    return int(value)


def texts(number: int, name: str, value: Any) -> list[str]:
    """A list of texts. None and a missing one are empty."""
    if value is None:
        return []
    if not (isinstance(value, list) and all(isinstance(item, str) for item in value)):
        raise UnloadableError(f"row {number}: {name} is not a list of texts")
    return [_whole_characters(number, name, item) for item in value]


def scores(number: int, name: str, value: Any) -> dict[str, Decimal]:
    """An object of numbers, under the names that were sent. A null one is left out."""
    if value is None:
        return {}
    wrong = UnloadableError(f"row {number}: {name} is not an object of numbers")
    if not isinstance(value, tuple) or len(dict(value)) != len(value):
        raise wrong
    found = {}
    for key, item in value:
        if item is None:
            continue
        if not isinstance(item, Decimal):
            raise wrong
        found[_whole_characters(number, name, key)] = _exact(number, name, item)
    return found


def _written(value: Any) -> str:
    """A value as JSON, for `untyped`. A number keeps its value, not always its spelling."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list | tuple):
        return "a list or an object, which only landing has"
    # All in ASCII, so half of a surrogate pair is kept as its escape and can be sent.
    return json.dumps(value)


def _answer(
    capture: Capture, *, paged: bool, rows_under: str | None, values_under: str | None
) -> list[tuple[Path, list[Any]]]:
    """The file and the list of each of the capture's responses, with each JSON number as a Decimal
    and each object as its pairs. One bad page of many refuses the whole capture."""
    try:
        if paged:
            # First, because it says so itself when the capture is of one response.
            contents = load_pages(capture)
            responses = list(zip(page_files(capture), contents, strict=True))
        else:
            responses = [(capture.response, load(capture))]
    except LandingError as error:
        raise UnloadableError(str(error)) from error
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise _unreadable(error) from error
    answer = []
    for file, content in responses:
        try:
            answer.append((file, _rows(content, rows_under, values_under)))
        except UnloadableError as error:
            raise UnloadableError(str(error), file) from error
    return answer


def _unreadable(error: Exception) -> UnloadableError:
    return UnloadableError(f"its files cannot be read ({type(error).__name__}: {error})")


def _rows(content: bytes, rows_under: str | None, values_under: str | None) -> list[Any]:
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
    if values_under is not None:
        return _values_under(answer, values_under)
    if rows_under is not None:
        # The object is a tuple of its pairs here. The list under the name is taken, and what
        # stands beside it says only what was asked for.
        pairs = answer if isinstance(answer, tuple) else ()
        found = [value for name, value in pairs if name == rows_under]
        if len(found) != 1 or not isinstance(found[0], list):
            raise UnloadableError(
                f"the body is not an object with a list of rows under {rows_under}"
            )
        return found[0]
    if not isinstance(answer, list):
        raise UnloadableError("the body is not a list of rows")
    return answer


def _values_under(answer: Any, name: str) -> list[Any]:
    """An object comes as a tuple of its pairs."""
    found = [value for key, value in answer if key == name] if isinstance(answer, tuple) else []
    if len(found) == 1:
        if isinstance(found[0], tuple):
            return [row for _, row in found[0]]
        if found[0] == []:  # What the provider's own language makes of an empty object.
            return []
    raise UnloadableError(f"the body has no object under {name}")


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

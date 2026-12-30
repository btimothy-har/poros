"""What the register reads from landing: the provider's ID mapping and its symbol list.

A field that is missing or of another kind makes the whole capture unreadable. Read as empty, it
would look as if every FIGI were gone. An
empty text says the same as null. No message here holds a value of the provider's.
"""

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, LandingError, captures, load, load_pages
from poros.warehouse.identity.register import Known
from poros.warehouse.identity.rule import Observation

# The mapping ends each code with it. Bars and the symbol list do not, and nor does the register.
_MARKET = ".US"


class UnreadableError(Exception):
    """A capture cannot be read as what it should be. The message says why."""


@dataclass(frozen=True)
class IdMapping:
    observation: Observation
    ciks: Mapping[str, frozenset[str]]
    # How many FIGIs and CIKs were an empty text, and were read as none.
    empty: int


@dataclass(frozen=True)
class Listing:
    """How the symbol list has a code."""

    type: str | None
    exchange: str | None


def mappings(archive_dir: Path) -> list[Capture]:
    return captures(archive_dir, DATASETS["id-mapping"])


def waiting(archive_dir: Path, known: Known) -> list[Capture]:
    """The mappings that the register has yet to observe, oldest first.

    Before its first admission there was nothing to observe.
    """
    if known.first is None:
        return []
    return [
        capture
        for capture in mappings(archive_dir)
        if (
            capture.arrived_at > known.observed
            if known.observed
            else capture.arrived_at >= known.first
        )
    ]


def symbols_of_the_same_day(archive_dir: Path, mapping: Capture) -> Capture | None:
    """The newest symbol list landed for the day of a mapping."""
    same_day = [
        capture
        for capture in captures(archive_dir, DATASETS["symbols"])
        if capture.session == mapping.session
    ]
    return same_day[-1] if same_day else None


def read_mapping(capture: Capture) -> IdMapping:
    rows: list[tuple[str, str | None]] = []
    ciks: dict[str, set[str]] = {}
    empty = 0
    for where, row in _mapping_rows(capture):
        symbol = _text(where, row, "symbol")
        code = (symbol or "").removesuffix(_MARKET)
        if not code or code == symbol:
            raise UnreadableError(f"{where}: symbol is not a code that ends in {_MARKET}")
        rows.append((code, _text(where, row, "figi")))
        if cik := _text(where, row, "cik"):
            ciks.setdefault(code, set()).add(cik)
        empty += [row["figi"], row["cik"]].count("")
    if not rows:
        raise UnreadableError(f"{capture.manifest} has no rows")
    return IdMapping(
        Observation.of(capture.arrived_at, rows),
        {code: frozenset(shown) for code, shown in ciks.items()},
        empty,
    )


def read_symbols(capture: Capture) -> dict[str, set[Listing]]:
    try:
        content = load(capture)
    except (LandingError, OSError, ValueError, KeyError, TypeError) as error:
        raise _unreadable(capture, error) from error
    listings: dict[str, set[Listing]] = {}
    for number, row in enumerate(_list(str(capture.response), content), start=1):
        where = f"{capture.response}, row {number}"
        code = _text(where, row, "Code")
        if code is None:
            raise UnreadableError(f"{where}: Code is null or empty")
        listing = Listing(_text(where, row, "Type"), _text(where, row, "Exchange"))
        listings.setdefault(code, set()).add(listing)
    return listings


def _mapping_rows(capture: Capture) -> Iterator[tuple[str, Any]]:
    """Each row of all pages, with where it is."""
    try:
        pages = load_pages(capture)
    except (LandingError, OSError, ValueError, KeyError, TypeError) as error:
        raise _unreadable(capture, error) from error
    for page_number, content in enumerate(pages, start=1):
        page = f"{capture.manifest}, page {page_number}"
        for number, row in enumerate(_list(page, content, "data"), start=1):
            yield f"{page}, row {number}", row


def _unreadable(capture: Capture, error: Exception) -> UnreadableError:
    if isinstance(error, LandingError):
        return UnreadableError(str(error))
    return UnreadableError(f"{capture.manifest}: its files cannot be read ({type(error).__name__})")


def _list(where: str, content: bytes, field: str | None = None) -> list[Any]:
    """The JSON list that an answer is, or has in a field."""
    try:
        answer = json.loads(content)
    except ValueError as error:
        raise UnreadableError(f"{where} is not JSON") from error
    if field is not None:
        answer = answer.get(field) if isinstance(answer, dict) else None
    if not isinstance(answer, list):
        raise UnreadableError(f"{where} has no list of rows")
    return answer


def _text(where: str, row: Any, field: str) -> str | None:
    """A field that has to be there, as a text or null. An empty text is read as null."""
    if not isinstance(row, dict) or field not in row:
        raise UnreadableError(f"{where} has no {field}")
    value = row[field]
    if value is not None and not isinstance(value, str):
        raise UnreadableError(f"{where}: {field} is not a text")
    return value or None

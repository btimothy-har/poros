"""A member file: the securities that a universe has on a day, by the provider's codes.

`references/universe.md` has the format.
"""

import csv
from dataclasses import dataclass
from datetime import UTC, date, datetime
from itertools import takewhile
from pathlib import Path

LISTS = Path(__file__).parent / "lists"
_COLUMNS = ["code", "name", "sector", "added"]
# For securities that have no sector, such as a fund.
_COLUMNS_WITHOUT_SECTOR = ["code", "name", "added"]


class MemberFileError(Exception):
    """The file cannot be read as a member file. The message says why."""


@dataclass(frozen=True)
class Row:
    code: str
    name: str
    sector: str  # Empty in a file without the column.
    added: date


@dataclass(frozen=True)
class MemberFile:
    universe: str
    day: date
    source: str
    rows: list[Row]


def find(name: str) -> Path:
    """The file at a path, or the one of this name in `lists`."""
    for path in (Path(name), LISTS / f"{name}.csv"):
        if path.is_file():
            return path
    names = ", ".join(sorted(path.stem for path in LISTS.glob("*.csv")))
    raise MemberFileError(f"{name} is not a file, nor one of the lists here: {names}")


def read(path: Path) -> MemberFile:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as error:
        raise MemberFileError(f"{path} cannot be read ({type(error).__name__})") from error
    head_lines = list(takewhile(lambda line: line.startswith("#"), lines))
    head = {
        key.strip(): value.strip()
        for key, _, value in (line.removeprefix("#").partition(":") for line in head_lines)
    }
    for key in ("universe", "day", "source"):
        if not head.get(key):
            raise MemberFileError(f"{path} has no line `# {key}: ...` at its head")
    day = _day(f"{path}, day", head["day"])
    if day > datetime.now(UTC).date():
        raise MemberFileError(f"{path} is of {day}, which is in the future")
    return MemberFile(
        head["universe"], day, head["source"], _rows(path, lines, len(head_lines), day)
    )


def _rows(path: Path, lines: list[str], skipped: int, day: date) -> list[Row]:
    reader = csv.reader(lines[skipped:], strict=True)
    rows: dict[str, Row] = {}
    try:
        columns = next(reader, None)
        if columns not in (_COLUMNS, _COLUMNS_WITHOUT_SECTOR):
            expected = f"{','.join(_COLUMNS)}, or {','.join(_COLUMNS_WITHOUT_SECTOR)}"
            raise MemberFileError(f"{path}: the columns are not {expected}")
        for values in reader:
            where = f"{path}, line {skipped + reader.line_num}"
            fields = [value.strip() for value in values]
            if len(fields) != len(columns) or not all(fields):
                raise MemberFileError(f"{where} does not have all of {', '.join(columns)}")
            named = dict(zip(columns, fields, strict=True))
            code, name, added = named["code"], named["name"], named["added"]
            if code in rows:
                raise MemberFileError(f"{where}: {code} is there twice")
            sector = named.get("sector", "")
            row = Row(code, name, sector, _day(where, added))
            if row.added > day:
                raise MemberFileError(f"{where}: {code} was added after {day}, the file's day")
            rows[code] = row
    except csv.Error as error:
        raise MemberFileError(f"{path}, line {skipped + reader.line_num}: {error}") from error
    if not rows:
        raise MemberFileError(f"{path} lists nobody")
    return list(rows.values())


def _day(where: str, text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise MemberFileError(f"{where}: {text} is not a day, like 2027-01-05") from error

"""Takes a part out of a provider's answer, whatever its sections are called.

A part is named by the keys that lead to it, from the outside in. An entry of a list goes by its
place, from "0". Every number stays the text that the provider wrote.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

# A longer part comes as the list of its own parts, because no seat can read it whole.
LONGEST = 100_000
# A year, a month or a day.
_PERIOD = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")


class PartError(Exception):
    """The answer does not have what was asked for. The message quotes nothing of the answer."""


@dataclass(frozen=True)
class Periods:
    count: int
    newest: str
    oldest: str


@dataclass(frozen=True)
class Listed:
    """A part as a list names it."""

    name: str
    characters: int
    periods: Periods | None


@dataclass(frozen=True)
class Cut:
    """What a seat gets: the content, or the parts to choose from."""

    characters: int
    content: Any
    parts: list[Listed] | None


def parsed(answer: bytes) -> dict[str, Any] | None:
    """The answer with each number as its own text, or None when it is no JSON object."""
    try:
        # No number goes through a float or an int, which could change how it is written.
        found = json.loads(answer, parse_float=str, parse_int=str, parse_constant=str)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def cut(answer: dict[str, Any], keys: Sequence[str] | None, newest: int | None) -> Cut:
    """Give the part that the keys lead to, or without keys the list of what there is."""
    part: Any = answer
    for depth, key in enumerate(keys or []):
        members = _members(part)
        if key not in members:
            above = json.dumps(list(keys or [])[:depth])
            raise PartError(
                f"there is no such part: {above} has none of the name {json.dumps(key)}"
            )
        part = members[key]
    if newest is not None:
        part = _newest(part, newest)
    characters = _characters(part)
    members = _members(part)
    if not keys or (characters > LONGEST and members):
        listed = [
            Listed(name, _characters(member), _periods(member)) for name, member in members.items()
        ]
        return Cut(characters, None, listed)
    return Cut(characters, part, None)


def _members(part: Any) -> dict[str, Any]:
    if isinstance(part, list):
        return {str(place): member for place, member in enumerate(part)}
    return part if isinstance(part, dict) else {}


def _characters(part: Any) -> int:
    return len(json.dumps(part, ensure_ascii=False))


def _dated(part: Any) -> dict[str, str] | None:
    """Each member's period, when all have one: the member's own name, or its `date`."""
    members = _members(part)
    dates: dict[str, Any] = {name: name for name in members}
    if not all(map(_is_period, dates.values())):
        dates = {
            name: member.get("date") if isinstance(member, dict) else None
            for name, member in members.items()
        }
    return dates if dates and all(map(_is_period, dates.values())) else None


def _is_period(value: object) -> bool:
    return isinstance(value, str) and bool(_PERIOD.fullmatch(value))


def _periods(part: Any) -> Periods | None:
    dates = _dated(part)
    return Periods(len(dates), max(dates.values()), min(dates.values())) if dates else None


def _newest(part: Any, count: int) -> Any:
    """The last members by date, the newest first."""
    dates = _dated(part)
    if dates is None:
        raise PartError("this part has no periods, so it has no newest ones")
    members = _members(part)
    names = sorted(dates, key=lambda name: dates[name], reverse=True)[:count]
    if isinstance(part, list):
        return [members[name] for name in names]
    return {name: members[name] for name in names}

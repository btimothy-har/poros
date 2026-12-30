"""The rule that follows a security from one code to another. Plain Python, without Django.

It does one thing by itself: it follows the same FIGI to another code. Everything else that is not
as the register has it becomes a flag for a person. `references/identity.md` has every case.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Self


class Reason(StrEnum):
    """Why a person has to look at a security. The names are in the archive, so they stay."""

    CODE_SHOWS_ANOTHER_FIGI = "code_shows_another_figi"
    FIGI_GONE = "figi_gone"
    FIGI_ON_TWO_CODES = "figi_on_two_codes"
    CODE_HAS_TWO_FIGIS = "code_has_two_figis"
    CODE_HELD_BY_ANOTHER = "code_held_by_another"
    CODE_OPENED_AT_THIS_MOMENT = "code_opened_at_this_moment"
    CODE_GONE = "code_gone"


@dataclass(frozen=True)
class Observation:
    """What the provider's mapping showed for the whole market at one moment of capture."""

    at: datetime
    # For each code all that its rows say, None being a row without a FIGI. More than one value
    # means that the rows disagree.
    figis: Mapping[str, frozenset[str | None]]

    @classmethod
    def of(cls, at: datetime, rows: Iterable[tuple[str, str | None]]) -> Self:
        """Gather a mapping's rows, each a code and its FIGI or None. Rows may repeat."""
        figis: dict[str, set[str | None]] = {}
        for code, figi in rows:
            if not code or figi == "":
                raise ValueError("a row has an empty code or FIGI")
            figis.setdefault(code, set()).add(figi)
        if not figis:
            raise ValueError("the observation is empty")
        return cls(at, {code: frozenset(shown) for code, shown in figis.items()})


@dataclass(frozen=True)
class Standing:
    """A flag that still stands, whether a person has closed it or not."""

    id: int
    reason: str
    details: Mapping[str, Any]


@dataclass(frozen=True)
class Security:
    """What the register holds of one security."""

    id: int
    figi: str | None
    code: str | None  # The one it has now.
    last_code: str | None  # The same, or the last one it had.
    since: datetime | None  # When its last code was opened.
    flag: Standing | None


@dataclass(frozen=True)
class Followed:
    security_id: int
    old_code: str | None
    new_code: str


@dataclass(frozen=True)
class Raised:
    security_id: int
    reason: Reason
    details: Mapping[str, Any]


@dataclass(frozen=True)
class Ended:
    flag_id: int


type Outcome = Followed | Raised | Ended


def decide(
    securities: Iterable[Security], owners: Mapping[str, int], observation: Observation
) -> list[Outcome]:
    """Say what follows from an observation. `owners` has every FIGI that is or was a security's."""
    securities = list(securities)
    tracked = {security.figi for security in securities if security.figi}
    places: dict[str, list[str]] = {}
    for code, shown in observation.figis.items():
        for figi in shown:
            if figi in tracked:
                places.setdefault(figi, []).append(code)

    moves: dict[int, str] = {}
    reasons: dict[int, Reason] = {}
    for security in securities:
        found = _look(security, places.get(security.figi or "", []), observation)
        if isinstance(found, Reason):
            reasons[security.id] = found
        elif found:
            moves[security.id] = found

    # A code that another security holds is free only when that one leaves it now. Taking back one
    # move can block the next, so this goes on until nothing is blocked.
    holders = {security.code: security.id for security in securities if security.code}
    while blocked := [
        mover for mover, code in moves.items() if code in holders and holders[code] not in moves
    ]:
        for mover in blocked:
            del moves[mover]
            reasons[mover] = Reason.CODE_HELD_BY_ANOTHER

    outcomes: list[Outcome] = []
    for security in securities:
        if security.id in moves:
            outcomes.append(Followed(security.id, security.code, moves[security.id]))
        flag = security.flag
        reason = reasons.get(security.id)
        if reason is None:
            if flag:
                outcomes.append(Ended(flag.id))
            continue
        on = sorted(places.get(security.figi or "", []))
        details = _details(security, reason, on, holders, owners, observation)
        if flag and (flag.reason, flag.details) == (reason, details):
            continue
        if flag:
            outcomes.append(Ended(flag.id))
        outcomes.append(Raised(security.id, reason, details))
    return outcomes


def explain(reason: str, details: Mapping[str, Any]) -> str:
    """Say in a sentence what a flag is about."""
    code, figi = details["code"] or "no code", details["figi"] or "no FIGI"
    shows, on = details["code_shows"], ", ".join(details["figi_on"])
    if shows is None:
        now = f"{code} is not in the mapping"
    else:
        now = f"{code} shows {' and '.join(shown or 'no FIGI' for shown in shows)}"
    where = f"{figi} is on {on}" if on else f"{figi} is on no code"
    other = details["other_security"]
    also = f", which is security {other}'s" if other else ""
    match reason:
        case Reason.CODE_HELD_BY_ANOTHER:
            return f"{where}{also}"
        case Reason.CODE_SHOWS_ANOTHER_FIGI:
            return f"{now}{also}, and {where}" if details["figi"] else f"{now}{also}"
        case Reason.CODE_GONE:
            return f"{now}, and the security has no FIGI"
        case Reason.CODE_OPENED_AT_THIS_MOMENT:
            return f"{where}, but {code} was opened at this very moment"
        case _:
            return f"{now}, and {where}" if details["code"] else where


def _look(security: Security, places: list[str], observation: Observation) -> Reason | str | None:
    """Return the code to follow the security to, or why it is flagged, or None if all is well."""
    if len(places) > 1:
        return Reason.FIGI_ON_TWO_CODES
    if places:
        [place] = places
        if len(observation.figis[place]) > 1:
            return Reason.CODE_HAS_TWO_FIGIS
        if place == security.last_code:
            return None  # On its code, or on the one that a person closed.
        if security.since and security.since >= observation.at:
            return Reason.CODE_OPENED_AT_THIS_MOMENT
        return place
    if security.code is None:
        return None
    shown = observation.figis.get(security.code)
    if shown and len(shown) > 1:
        return Reason.CODE_HAS_TWO_FIGIS
    if shown and None not in shown:
        return Reason.CODE_SHOWS_ANOTHER_FIGI
    if security.figi:
        return Reason.FIGI_GONE
    return None if shown else Reason.CODE_GONE


def _details(
    security: Security,
    reason: Reason,
    places: list[str],
    holders: Mapping[str, int],
    owners: Mapping[str, int],
    observation: Observation,
) -> dict[str, Any]:
    shown = observation.figis.get(security.code) if security.code else None
    other = None
    if reason is Reason.CODE_HELD_BY_ANOTHER:
        other = holders[places[0]]
    elif reason is Reason.CODE_SHOWS_ANOTHER_FIGI and shown:
        [figi] = shown
        other = owners.get(figi or "")
    return {
        "code": security.code,
        "figi": security.figi,
        "code_shows": None if shown is None else sorted(shown, key=lambda figi: figi or ""),
        "figi_on": places,
        "other_security": other,
    }

"""Our adjusted close of one security against the provider's own series of it: where the two differ
by more than rounding, and whether our old prices held the event of the day they were fetched on.

The series is one answer, so all of it is adjusted up to one moment. Ours is adjusted up to our
newest day. So both are first put on the last day that both have, where an adjusted close is the
close.
Nothing here reads a store or asks the provider.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from decimal import Decimal
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
# The provider writes four decimals, so each of its numbers is off by this much at most.
_ROUNDED = Decimal("0.00005")
# And it may have rounded on the way there too.
_ROOM = 2
# Two factors closer than this are one: ours have 18 decimals.
_SAME = Decimal("1e-9")


class SeriesError(Exception):
    """The provider's answer is no series of prices. The message holds none of its words."""


@dataclass(frozen=True)
class Price:
    """A row of ours."""

    day: date
    close: Decimal
    adjusted: Decimal
    provider: Decimal | None
    from_close: bool
    arrived_at: datetime

    @property
    def added(self) -> Decimal:
        """What the events since its base make of the base."""
        base = self.close if self.from_close else self.provider
        return self.adjusted / base if base else Decimal(1)


@dataclass(frozen=True)
class Sent:
    """A day of the provider's series."""

    close: Decimal
    adjusted: Decimal


@dataclass(frozen=True)
class Scale:
    """The last day that both have, as each has it."""

    ours: Decimal  # Our adjusted close of that day for its close.
    theirs: Sent

    def our(self, adjusted: Decimal) -> Decimal:
        return adjusted / self.ours

    def their(self, sent: Sent) -> Decimal:
        return sent.adjusted * self.theirs.close / self.theirs.adjusted

    def fits(self, adjusted: Decimal, added: Decimal, sent: Sent) -> bool:
        """Whether the two are one number but for the rounding of the provider's, ours included when
        it starts from one."""
        their = self.their(sent)
        off = added / self.ours + (self.theirs.close + their) / self.theirs.adjusted
        return abs(self.our(adjusted) - their) <= _ROOM * _ROUNDED * off


@dataclass(frozen=True)
class Answer:
    """What became of an event in doubt: since when the provider's value held it, or why not."""

    ex_day: date
    rows: int
    held: int = 0
    held_since: datetime | None = None
    reason: str = ""


@dataclass(frozen=True)
class Difference:
    """The days on which the two differ. `most` is by how much of the provider's, on `worst`."""

    days: Sequence[date]
    most: Decimal
    worst: date


def series(content: bytes) -> dict[date, Sent]:
    """Read the provider's answer. A day without a price above zero is left out."""
    try:
        rows = json.loads(content, parse_float=Decimal, parse_int=Decimal)
        found = {date.fromisoformat(row["date"]): _sent(row) for row in rows}
    except (ValueError, TypeError, KeyError, RecursionError):
        found = None
    # Raised out here, because the JSON error holds the whole answer.
    if found is None:
        raise SeriesError("the answer is not a list of days with their prices")
    return {day: sent for day, sent in found.items() if sent is not None}


def _sent(row: Any) -> Sent | None:
    close, adjusted = row["close"], row["adjusted_close"]
    for number in (close, adjusted):
        if number is not None and not isinstance(number, Decimal):
            raise TypeError
    return Sent(close, adjusted) if close and adjusted and min(close, adjusted) > 0 else None


def scale(prices: Sequence[Price], sent: Mapping[date, Sent]) -> Scale:
    """`prices` are in the order of their days, here and below."""
    both = [price for price in prices if price.day in sent and price.adjusted > 0]
    if not both:
        raise SeriesError("the answer has none of our days")
    return Scale(both[-1].adjusted / both[-1].close, sent[both[-1].day])


def settle(
    prices: Sequence[Price], sent: Mapping[date, Sent], by: Scale
) -> tuple[list[Price], list[Answer]]:
    """Find out which old prices held the event of the day on which they were fetched.

    Returns our prices as they are with that, and an answer for each such day. The events are read
    from the prices that start from their own close: where what was added to them changes, one lies
    between.
    """
    settled = {price.day: price for price in prices}
    answers = []
    for before, after in pairwise(prices):
        if not (before.from_close and after.from_close):
            continue
        if abs(before.added - after.added) <= _SAME * before.added:
            continue
        doubtful = [
            price
            for price in prices
            if not price.from_close
            and price.provider
            and price.arrived_at.astimezone(NEW_YORK).date() == after.day
        ]
        if doubtful:
            answer = _answer(after.day, doubtful, before.added, after.added, sent, by)
            answers.append(answer)
            if answer.held_since is not None:
                for price in doubtful:
                    held = price.arrived_at >= answer.held_since
                    added = after.added if held else before.added
                    adjusted = (price.provider or 0) * added
                    settled[price.day] = replace(price, adjusted=adjusted)
    return list(settled.values()), answers


def _answer(
    day: date,
    doubtful: list[Price],
    missing: Decimal,
    held: Decimal,
    sent: Mapping[date, Sent],
    by: Scale,
) -> Answer:
    """`missing` is what has to be added to a price that does not hold the event, and `held` to one
    that does."""
    shown = []  # When a price arrived that fits one of the two alone, and whether it held it.
    neither = 0
    for price in sorted(doubtful, key=lambda price: price.arrived_at):
        if price.day not in sent or price.provider is None:
            continue
        fits_missing, fits_held = (
            by.fits(price.provider * added, added, sent[price.day]) for added in (missing, held)
        )
        if fits_missing != fits_held:
            shown.append((price.arrived_at, fits_held))
        elif not fits_held:
            neither += 1
    count = sum(holds for _, holds in shown)
    answer = Answer(day, len(doubtful), count)
    if neither:
        return replace(answer, reason=f"{neither} of them fit neither with it nor without it")
    if not shown:
        return replace(answer, reason="none of them can tell")
    first, last = (_moment(day, at) for at in (time.min, time.max))
    if count == len(shown):
        return replace(answer, held_since=first)
    if count == 0:
        return replace(answer, held_since=last)
    since = next(at for at, holds in shown if holds)
    if any(at >= since and not holds for at, holds in shown):
        return replace(answer, reason="some that arrived later do not hold it, and earlier ones do")
    return replace(answer, held_since=since)


def _moment(day: date, at: time) -> datetime:
    return datetime.combine(day, at, NEW_YORK)


def compare(
    prices: Sequence[Price], sent: Mapping[date, Sent], by: Scale
) -> tuple[int, Difference | None]:
    """How many days both have, and where the two differ by more than rounding."""
    both = [(price, sent[price.day]) for price in prices if price.day in sent]
    apart = {
        price.day: abs(by.our(price.adjusted) / by.their(theirs) - 1)
        for price, theirs in both
        if not by.fits(price.adjusted, price.added, theirs)
    }
    if not apart:
        return len(both), None
    worst = max(apart, key=lambda day: apart[day])
    return len(both), Difference(sorted(apart), apart[worst], worst)

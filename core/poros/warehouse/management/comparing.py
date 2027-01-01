"""Our adjusted close of one security against the provider's own series of it: where the two differ
by more than rounding, and whether our old prices held the events of the days before their fetch.

The series is one answer, so all of it is adjusted up to one moment. Ours is adjusted up to our
newest day. So both are first put on the last day that both have, where an adjusted close is the
close.
Nothing here reads a store or asks the provider.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import combinations
from math import prod
from typing import Any

# The provider writes four decimals, so each of its numbers is off by this much at most.
_ROUNDED = Decimal("0.00005")
# And it may have rounded on the way there too.
_ROOM = 2


class SeriesError(Exception):
    """The provider's answer is no series of prices. The message holds none of its words."""


@dataclass(frozen=True)
class Event:
    """A split or dividend that the provider's value of an old price may or may not hold."""

    day: date
    factor: Decimal  # What it multiplies the prices before it by.


@dataclass(frozen=True)
class Price:
    """A row of ours."""

    day: date
    close: Decimal
    adjusted: Decimal
    provider: Decimal | None
    from_close: bool
    arrived_at: datetime
    recent: Mapping[Event, bool]  # Whether `adjusted` takes the provider's value to hold each.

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
    """Find out which old prices held the events of the days before they were fetched.

    Returns our prices as they are with that, and an answer for each such event. Which of them a
    price lacks is found by trying every choice: an older one can be missing while a newer is held.
    """
    doubtful = sorted(
        (price for price in prices if price.recent and price.provider and price.adjusted > 0),
        key=lambda price: price.arrived_at,
    )
    events = sorted({event for price in doubtful for event in price.recent}, key=lambda e: e.day)
    answers = {event: _answer(event, doubtful, events, sent, by) for event in events}
    settled = {price.day: price for price in prices}
    for price in doubtful:
        since = {event: answers[event].held_since for event in price.recent}
        lacks = [event for event, held in since.items() if held and price.arrived_at < held]
        if None not in since.values():
            adjusted = (price.provider or 0) * _later(price) * _product(lacks)
            settled[price.day] = replace(price, adjusted=adjusted)
    return list(settled.values()), list(answers.values())


def _product(events: Iterable[Event]) -> Decimal:
    return prod((event.factor for event in events), start=Decimal(1))


def _later(price: Price) -> Decimal:
    """What the events after its fetch make of an old price, which it surely does not hold."""
    return price.added / _product(event for event, held in price.recent.items() if not held)


def _lacking(price: Price, sent: Sent, by: Scale) -> list[Sequence[Event]]:
    """Every choice of the recent events without which the price is the provider's own today."""
    later = _later(price)
    choices = [c for size in range(len(price.recent) + 1) for c in combinations(price.recent, size)]
    return [
        choice
        for choice in choices
        if by.fits((price.provider or 0) * (added := later * _product(choice)), added, sent)
    ]


def _answer(
    event: Event,
    doubtful: list[Price],
    events: list[Event],
    sent: Mapping[date, Sent],
    by: Scale,
) -> Answer:
    asked = [price for price in doubtful if event in price.recent]
    answer = Answer(event.day, len(asked))
    if (why := _not_in(sent, event, events)) is not None:
        return replace(answer, reason=why)
    shown = []  # When a price arrived that can tell, and whether it held the event.
    neither = 0
    for price in asked:
        # Beside an event that the series lacks, a price fits for the wrong reason.
        if price.day not in sent or any(_not_in(sent, other, events) for other in price.recent):
            continue
        held = {event not in choice for choice in _lacking(price, sent[price.day], by)}
        neither += not held
        if len(held) == 1:
            shown.append((price.arrived_at, held.pop()))
    answer = replace(answer, held=sum(held for _, held in shown))
    if neither:
        return replace(answer, reason=f"{neither} of them fit neither with it nor without it")
    if not shown:
        return replace(answer, reason="none of them can tell")
    if not answer.held:
        last = asked[-1].arrived_at
        return replace(answer, held_since=last + timedelta(microseconds=1))
    if answer.held == len(shown):
        return replace(answer, held_since=asked[0].arrived_at)
    since = next(at for at, held in shown if held)
    if any(at >= since and not held for at, held in shown):
        return replace(answer, reason="some that arrived later do not hold it, and earlier ones do")
    return replace(answer, held_since=since)


def _not_in(sent: Mapping[date, Sent], event: Event, events: list[Event]) -> str | None:
    """Why the series cannot settle the event, if it cannot. One that it never took up makes an old
    price without the event look right, so the series itself has to show it."""
    before = max((day for day in sent if day < event.day), default=None)
    after = min((day for day in sent if day >= event.day), default=None)
    if before is None or after is None:
        return "the provider's own series does not have the days around it"
    two = (sent[before], sent[after])
    first, second = (day.adjusted / day.close for day in two)
    # The ex-day itself can be a day without a price, and then another event can lie between too.
    ours = _product(other for other in events if before < other.day <= after)
    off = _ROOM * _ROUNDED * sum(1 / number for day in two for number in (day.close, day.adjusted))
    if abs(event.factor - 1) <= 2 * off:
        return "it is too small to be told from rounding"
    if abs(first / second - ours) > off:
        return "the provider's own series does not have it, so a person has to decide"
    return None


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

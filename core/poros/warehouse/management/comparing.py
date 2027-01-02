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
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
# The provider writes four decimals, so each of its numbers is off by this much at most.
_ROUNDED = Decimal("0.00005")
# And it may have rounded on the way there too.
_ROOM = 2
# The provider first adjusts by the dividend rounded to 3 decimals, and by all of it only later.
_CUT = Decimal("0.0005")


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
    def fetched_on(self) -> date:
        return self.arrived_at.astimezone(NEW_YORK).date()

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
        it starts from one, or of the newest dividend."""
        their = self.their(sent)
        off = added / self.ours + (self.theirs.close + their) / self.theirs.adjusted
        cut = their * _CUT / self.theirs.close
        return abs(self.our(adjusted) - their) <= _ROOM * _ROUNDED * off + cut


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
    """`prices` are in the order of their days, here and below. One that is in doubt is no footing:
    what it was guessed to hold would then look right."""
    both = [p for p in prices if p.day in sent and p.adjusted > 0 and not p.recent]
    if not both:
        raise SeriesError("the answer has none of our days that are not in doubt")
    return Scale(both[-1].adjusted / both[-1].close, sent[both[-1].day])


def settle(prices: Sequence[Price], sent: Mapping[date, Sent]) -> tuple[list[Price], list[Answer]]:
    """Find out which old prices held the events of the days before they were fetched.

    Returns our prices as they are with that, and an answer for each such event. Either every event
    is settled, and every old price fits all the answers together, or none is: an event that cannot
    be settled hides what the prices say of another.
    """
    old = sorted((price for price in prices if price.recent), key=lambda price: price.arrived_at)
    events = sorted({event for price in old for event in price.recent}, key=lambda e: e.day)
    rows = {event: sum(event in price.recent for price in old) for event in events}
    answers = {event: Answer(event.day, rows[event]) for event in events}
    reasons = {event: why for event in events if (why := _not_in(sent, event, events))}
    if not reasons:
        answers, reasons = _answers(answers, old, sent)
    if reasons:
        other = "another event in doubt of this security cannot be settled"
        return list(prices), [
            replace(answer, held_since=None, reason=reasons.get(event, other))
            for event, answer in answers.items()
        ]
    settled = {price.day: price for price in prices}
    for price in old:
        adjusted = (price.provider or 0) * _later(price) * _product(_lacks(price, answers))
        settled[price.day] = replace(price, adjusted=adjusted, recent={})
    return list(settled.values()), list(answers.values())


def _answers(
    answers: dict[Event, Answer], old: list[Price], sent: Mapping[date, Sent]
) -> tuple[dict[Event, Answer], dict[Event, str]]:
    """The answers with their moments, and why not for each event that has none. `old` are in the
    order in which they arrived."""
    judged = [price for price in old if price.day in sent and price.provider and price.adjusted > 0]
    if missing := len(old) - len(judged):
        return answers, dict.fromkeys(answers, f"{missing} old days cannot be compared")
    fitting = {price.day: _lacking(price, sent) for price in old}
    if neither := sum(not choices for choices in fitting.values()):
        why = f"{neither} old days fit neither with it nor without it"
        return answers, dict.fromkeys(answers, why)
    found, reasons = {}, {}
    for event, answer in answers.items():
        asked = [price for price in old if event in price.recent]
        shown = []  # When a price arrived that can tell, and whether it held the event.
        for price in asked:
            held = {event not in choice for choice in fitting[price.day]}
            if len(held) == 1:
                shown.append((price.arrived_at, held.pop()))
        if not shown:
            reasons[event] = "none of them can tell"
        last = asked[-1].arrived_at + timedelta(microseconds=1)
        since = next((at for at, held in shown if held), last)
        count = sum(held for _, held in shown)
        found[event] = replace(answer, held=count, held_since=since)
    if not reasons:
        unfit = sum(_lacks(price, found) not in fitting[price.day] for price in old)
        if unfit:
            why = f"no one moment since when it was held fits {unfit} old days"
            reasons = dict.fromkeys(found, why)
    return found, reasons


def _lacks(price: Price, answers: Mapping[Event, Answer]) -> tuple[Event, ...]:
    """The events that the provider's value of an old price did not hold, by the answers."""
    since = {event: answers[event].held_since for event in price.recent}
    return tuple(event for event, held in since.items() if held and price.arrived_at < held)


def _product(events: Iterable[Event]) -> Decimal:
    return prod((event.factor for event in events), start=Decimal(1))


def _later(price: Price) -> Decimal:
    """What the events after its fetch make of an old price, which it surely does not hold."""
    return price.added / _product(event for event, held in price.recent.items() if not held)


def _lacking(price: Price, sent: Mapping[date, Sent]) -> list[tuple[Event, ...]]:
    """Every choice of the recent events without which the price is the provider's own today.

    What came after the fetch is read from the series too, where its last day until then shows it.
    Nothing of our own adjusted close is used, which rests on a guess.
    """
    provider = price.provider or Decimal(0)
    last = sent[max(day for day in sent if day <= price.fetched_on)]
    later = last.adjusted / last.close
    # Either of the two can have a recent dividend rounded, and the other in full.
    cut = sum(_cut(sent, event) / event.factor for event in price.recent)
    found: list[tuple[Event, ...]] = []
    for size in range(len(price.recent) + 1):
        for choice in combinations(price.recent, size):
            added = later * _product(choice)
            off = 1 + added + provider * added * (1 / last.close + 1 / last.adjusted)
            room = _ROOM * _ROUNDED * off + provider * added * cut
            if abs(provider * added - sent[price.day].adjusted) <= room:
                found.append(choice)
    return found


def _cut(sent: Mapping[date, Sent], event: Event) -> Decimal:
    """What the rounding of a dividend can make of the event's factor."""
    return _CUT / sent[max(day for day in sent if day < event.day)].close


def _not_in(sent: Mapping[date, Sent], event: Event, events: list[Event]) -> str | None:
    """Why the series cannot settle the event, if it cannot. One that it never took up makes an old
    price without the event look right, so the series itself has to show it."""
    before = max((day for day in sent if day < event.day), default=None)
    if before is None or event.day not in sent:
        return "the provider's own series has no price on its day, or none before it"
    two = (sent[before], sent[event.day])
    first, second = (day.adjusted / day.close for day in two)
    # One of a day without a price shows on the next day that has one.
    ours = _product(other for other in events if before < other.day <= event.day)
    off = _ROOM * _ROUNDED * sum(1 / number for day in two for number in (day.close, day.adjusted))
    off += _cut(sent, event)
    if abs(event.factor - 1) <= 2 * off:
        return "it is too small to be told from rounding"
    if abs(first / second - ours) > off:
        return "the provider's own series does not change by it, so a person has to decide"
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

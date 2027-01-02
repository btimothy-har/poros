"""A seat's questions about a company: answered from the archive while it has a young capture, and
else by the provider, within a day's budget. Each one is on record, whatever became of it.

No reason here holds an address, a key or a word of the provider's.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from typing import Annotated, Any

from django.conf import settings
from django.db import connection
from django.db.models import Sum
from ninja import Schema
from pydantic import ConfigDict, Field

from poros.thinking.models import Lookup, Turn
from poros.thinking.parts import Cut, PartError, cut, parsed
from poros.warehouse.capture.datasets import FUNDAMENTALS
from poros.warehouse.capture.landing import (
    LandingError,
    SecurityCapture,
    land_security,
    load,
    requested_path,
    security_captures,
)
from poros.warehouse.identity.models import Security
from poros.warehouse.identity.register import code_of
from poros.warehouse.providers import eodhd

# A capture younger than this is not bought again.
YOUNG = timedelta(hours=12)
# Any number that no other lock in this database has.
_LOCK = 55_055_055
# How many may be asked or wait at once. Each holds a thread of the API's server, which has eight in
# compose.yml, and the engine needs some of them too.
AT_ONCE = 4
_places = BoundedSemaphore(AT_ONCE)


@dataclass(frozen=True)
class Answer:
    fetched_at: datetime
    cut: Cut


# One key on the way to a part. Postgres stores no zero byte.
type Key = Annotated[str, Field(max_length=200, pattern=r"^[^\x00]*$")]


class Question(Schema):
    model_config = ConfigDict(extra="forbid")

    security: int = Field(
        gt=0,
        lt=2**63,
        description="The company, by its `security_id` in market_data.securities.",
    )
    part: list[Key] | None = Field(
        None,
        max_length=20,
        description="The names that lead to the part, from the outside in, such as "
        '["Financials", "Income_Statement", "quarterly"]. Left out, you get the list of all parts.',
    )
    newest: int | None = Field(
        None,
        gt=0,
        lt=2**31,
        description="Only the last so many periods, the newest first, for a part that has periods.",
    )


class FoundPeriods(Schema):
    count: int
    newest: str
    oldest: str


class FoundPart(Schema):
    name: str
    characters: int
    periods: FoundPeriods | None


class Found(Schema):
    fetched_at: datetime
    characters: int
    content: Any
    parts: list[FoundPart] | None

    @staticmethod
    def of(answer: Answer) -> "Found":
        return Found.model_validate({"fetched_at": answer.fetched_at, **asdict(answer.cut)})


class NotFound(Schema):
    detail: str
    fetched_at: datetime | None


class LookupRefusedError(Exception):
    """The seat does not get what it asked for. The message says why, and is safe to show."""

    def __init__(self, reason: str, fetched_at: datetime | None = None) -> None:
        super().__init__(reason)
        # When the answer was fetched that does not have it.
        self.fetched_at = fetched_at


def now() -> datetime:
    return datetime.now(UTC)


def units_used(day: datetime) -> int:
    """The call units of the day that this moment is in. The provider's day is GMT's."""
    midnight = day.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    asked = Lookup.objects.filter(asked_at__gte=midnight, asked_at__lt=midnight + timedelta(days=1))
    return asked.aggregate(units=Sum("units"))["units"] or 0


def look_up(turn: Turn, security_id: int, part: list[str] | None, newest: int | None) -> Answer:
    """Answer a seat's question about a company's fundamentals, and keep a record of it."""
    if not _places.acquire(blocking=False):
        reason = f"{AT_ONCE} lookups are under way already: ask again when one has ended"
        Lookup.objects.create(
            turn=turn, security=security_id, part=part, newest=newest, asked_at=now(), reason=reason
        )
        raise LookupRefusedError(reason)
    try:
        return _in_turn(turn, security_id, part, newest)
    finally:
        _places.release()


def _in_turn(turn: Turn, security_id: int, part: list[str] | None, newest: int | None) -> Answer:
    with _one_at_a_time():
        lookup = Lookup.objects.create(
            turn=turn,
            security=security_id,
            part=part,
            newest=newest,
            asked_at=now(),
            # What stays there when the process is killed.
            reason="it was cut off",
        )
        reason: str | None = "it failed inside Poros"
        try:
            answer = _answer(lookup)
            reason = None
        except LookupRefusedError as error:
            reason = str(error)
            raise
        finally:
            lookup.reason = reason
            lookup.save()
    return answer


@contextmanager
def _one_at_a_time() -> Iterator[None]:
    """Two at once could buy one answer twice, or go over the budget together."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_lock(%s)", [_LOCK])
        try:
            yield
        finally:
            # Postgres lets go by itself when the connection has ended.
            if connection.is_usable():
                cursor.execute("SELECT pg_advisory_unlock(%s)", [_LOCK])


def _answer(lookup: Lookup) -> Answer:
    code = _code(lookup)
    capture, content = _young(lookup, code) or _fetched(lookup, code)
    if content is None:
        raise LookupRefusedError("the provider's answer is no JSON object", capture.arrived_at)
    try:
        return Answer(capture.arrived_at, cut(content, lookup.part, lookup.newest))
    except PartError as error:
        raise LookupRefusedError(str(error), capture.arrived_at) from error


def _code(lookup: Lookup) -> str:
    if not Security.objects.filter(id=lookup.security).exists():
        raise LookupRefusedError(f"security {lookup.security} is not admitted")
    code = code_of(lookup.security, lookup.asked_at)
    if code is None:
        raise LookupRefusedError(
            f"security {lookup.security} has no code now, or a person has to look at it first"
        )
    return code


def _young(lookup: Lookup, code: str) -> tuple[SecurityCapture, dict[str, Any]] | None:
    """The newest capture, when it is young enough and can be read.

    One that was asked for by another code is passed over: it may be about another company.
    """
    for capture in reversed(security_captures(settings.ARCHIVE_DIR, FUNDAMENTALS, lookup.security)):
        if capture.arrived_at <= lookup.asked_at - YOUNG:
            break
        try:
            if requested_path(capture) != FUNDAMENTALS.path_for(code):
                continue
            content = parsed(load(capture))
        except (LandingError, OSError):
            continue
        if content is not None:
            _note(lookup, Lookup.Source.ARCHIVE, capture)
            return capture, content
    return None


def _fetched(lookup: Lookup, code: str) -> tuple[SecurityCapture, dict[str, Any] | None]:
    _check_budget(lookup.asked_at)
    # Counted before the request, so that one that is cut off counts too.
    lookup.units = FUNDAMENTALS.units
    lookup.source = Lookup.Source.PROVIDER
    lookup.save()
    requested_at = now()
    try:
        answer = eodhd.fetch(
            FUNDAMENTALS.path_for(code),
            FUNDAMENTALS.params,
            base_url=settings.EODHD_BASE_URL,
            api_key=settings.EODHD_API_KEY,
        )
    except eodhd.NotFoundError as error:
        raise LookupRefusedError("the provider does not know this security") from error
    except eodhd.EodhdError as error:
        raise LookupRefusedError(f"the provider failed: {error}") from error
    try:
        capture = land_security(
            settings.ARCHIVE_DIR,
            FUNDAMENTALS,
            lookup.security,
            code=code,
            requested_at=requested_at,
            arrived_at=now(),
            content=answer,
        )
    except OSError as error:
        raise LookupRefusedError("the answer could not be filed in the archive") from error
    _note(lookup, Lookup.Source.PROVIDER, capture)
    return capture, parsed(answer)


def _check_budget(at: datetime) -> None:
    budget = settings.LOOKUP_UNITS_A_DAY
    if not budget.isdecimal():
        raise LookupRefusedError("there is no young answer in the archive, and no budget is set")
    if units_used(at) + FUNDAMENTALS.units > int(budget):
        raise LookupRefusedError(
            "the day's budget is used up until midnight GMT, and the archive has no young answer"
        )


def _note(lookup: Lookup, source: Lookup.Source, capture: SecurityCapture) -> None:
    lookup.source = source
    lookup.capture = str(capture.manifest.relative_to(settings.ARCHIVE_DIR))

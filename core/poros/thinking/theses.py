"""A seat's theses, each with claims that can be checked on a day, and the verdicts on those claims.

Nothing of them is ever changed: a thesis is replaced by a later one, and a claim gets one verdict,
from another seat. The migration has triggers that hold the tables to it.
"""

import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import QuerySet
from ninja import Schema
from pydantic import ConfigDict, Field

from poros.thinking.models import Claim, Thesis, Turn, Verdict
from poros.thinking.texts import fault_of, longest
from poros.warehouse.identity.models import Security
from poros.warehouse.universe.reading import universes_of

# The most characters of each text.
LONGEST_VIEW = 10_000
LONGEST_PRICE_ASSUMES = 5_000
LONGEST_WRONG_IF = 2_000
LONGEST_STATEMENT = 500
LONGEST_EVIDENCE = 2_000
# The most claims of a thesis. The least is one.
MOST_CLAIMS = 10
# How many days after the day it is written a claim can be due at most.
FURTHEST_DUE = 366
# And how many days after it the horizon of a thesis can be.
FURTHEST_HORIZON = 366

_NEW_YORK = ZoneInfo("America/New_York")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# What the column holds.
_PROBABILITY = re.compile(r"[0-9]\.[0-9]{1,4}")


class ThesisError(Exception):
    """A thesis or a verdict cannot be taken, or a claim not be read. The message says why."""


class NewClaim(Schema):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(
        description="What will be so by the due day. Another seat rules on it from these words "
        "alone.",
        json_schema_extra=longest(LONGEST_STATEMENT),
    )
    # Both are texts here, so that a wrong one gets a reason of ours that names the claim.
    due: str = Field(
        description="The day by whose end it is settled, as 2027-03-31: later than today in New "
        f"York, and {FURTHEST_DUE} days after today at most.",
        json_schema_extra={"format": "date"},
    )
    probability: str = Field(
        description="How likely you think it is to come true: a decimal above 0 and below 1, as a "
        'text with at most 4 digits after the point, such as "0.65".',
        json_schema_extra={"pattern": "^0\\.[0-9]{1,4}$"},
    )


class NewThesis(Schema):
    """What a seat writes. Whose it is and when it was written are not its to give."""

    model_config = ConfigDict(extra="forbid")

    security: int = Field(
        description="The company, by its `security_id` in market_data.securities."
    )
    price_assumes: str = Field(
        description="What today's price assumes about the company.",
        json_schema_extra=longest(LONGEST_PRICE_ASSUMES),
    )
    view: str = Field(
        description="What you believe instead, and why you are right and the market is not.",
        json_schema_extra=longest(LONGEST_VIEW),
    )
    wrong_if: str = Field(
        description="What would show that the view is wrong.",
        json_schema_extra=longest(LONGEST_WRONG_IF),
    )
    # A text for the same reason as a claim's due day.
    horizon: str = Field(
        description="The day by when the price should have come round to your view, as 2027-03-31: "
        f"later than today in New York, and {FURTHEST_HORIZON} days after today at most.",
        json_schema_extra={"format": "date"},
    )
    claims: list[NewClaim] = Field(
        description="What can be checked of the view. Each is ruled on by another seat after its "
        "due day, also when the thesis was replaced by then.",
        json_schema_extra={"minItems": 1, "maxItems": MOST_CLAIMS},
    )
    replaces: int | None = Field(
        None,
        description="The `id` of your current thesis about this company, whose place this one "
        "takes. Left out when you have none about it.",
    )


class Ruling(Schema):
    model_config = ConfigDict(extra="forbid")

    outcome: str = Field(
        description="Whether the statement was true by the end of the due day.",
        json_schema_extra={"enum": list(Verdict.Outcome.values)},
    )
    evidence: str = Field(
        description="What shows it, and where you found that.",
        json_schema_extra=longest(LONGEST_EVIDENCE),
    )


class Ruled(Schema):
    seat: str
    turn_id: int
    ruled_at: datetime
    outcome: str
    evidence: str


class ClaimToJudge(Schema):
    """What a judge gets of a claim, by the API and when it is woken. Without probability and view:
    it is not to be led by what the writer expected."""

    id: int
    statement: str
    security: int
    written_on: date
    due: date
    # Left out of what Django gives while there is none.
    verdict: Ruled | None = None

    @staticmethod
    def resolve_security(claim: Claim) -> int:
        return claim.thesis.security_id

    @staticmethod
    def resolve_written_on(claim: Claim) -> date:
        return day_of(claim.thesis.written_at)


class OwnClaim(Schema):
    id: int
    statement: str
    due: date
    probability: str
    # Left out of what Django gives while there is none.
    verdict: Ruled | None = None

    @staticmethod
    def resolve_probability(claim: Claim) -> str:
        return probability_text(claim.probability)


class OwnThesis(Schema):
    id: int
    security: int = Field(alias="security_id")
    written_at: datetime
    turn_id: int
    # Neither was asked for at first, so an old thesis has null for both.
    price_assumes: str | None
    view: str
    wrong_if: str
    horizon: date | None
    replaces: int | None = Field(alias="replaces_id")
    replaced_by: int | None
    claims: list[OwnClaim]

    @staticmethod
    def resolve_replaced_by(thesis: Thesis) -> int | None:
        later = getattr(thesis, "replaced_by", None)
        return later.id if later else None


def now() -> datetime:
    return datetime.now(UTC)


# The one rule for which day counts. A day is New York's, as a session is. A claim is written on the
# day that it is there, and can be ruled on once its due day has ended there. The close of a session
# on that day is then known, whenever it was, and nobody rules on what has not happened yet.


def day_of(moment: datetime) -> date:
    return moment.astimezone(_NEW_YORK).date()


def can_be_ruled_on(due: date, at: datetime) -> bool:
    return day_of(at) > due


def without_verdict(at: datetime) -> QuerySet[Claim]:
    """Those that can be ruled on at that moment and were not, the oldest due day first."""
    claims = Claim.objects.filter(verdict=None, due__lt=day_of(at))
    return claims.select_related("thesis").order_by("due", "id")


def probability_text(probability: Decimal) -> str:
    """As the writer gave it, without the zeros that the column adds: 0.65, and not 0.6500."""
    return format(probability.normalize(), "f")


def theses_of(seat: str, *, replaced: bool) -> QuerySet[Thesis]:
    """The seat's current theses, and with `replaced` the replaced ones among them, oldest first."""
    theses = Thesis.objects.filter(seat=seat).order_by("id")
    theses = theses.select_related("replaced_by").prefetch_related("claims__verdict")
    return theses if replaced else theses.filter(replaced_by=None)


@transaction.atomic
def hand_in(turn: Turn, new: NewThesis) -> Thesis:
    """Store the thesis with its claims, or nothing of it."""
    written_at = now()
    today = day_of(written_at)
    _check(new.price_assumes, "what the price assumes", LONGEST_PRICE_ASSUMES)
    _check(new.view, "a view", LONGEST_VIEW)
    _check(new.wrong_if, "what would prove it wrong", LONGEST_WRONG_IF)
    horizon = _later_day(new.horizon, "the horizon", today, FURTHEST_HORIZON)
    if not 1 <= len(new.claims) <= MOST_CLAIMS:
        raise ThesisError(f"a thesis has 1 to {MOST_CLAIMS} claims, and this one {len(new.claims)}")
    claims = [_claim(n, claim, today) for n, claim in enumerate(new.claims, start=1)]
    # One whose code is in doubt is taken: the ID still means the same company.
    if not Security.objects.filter(id=new.security).exists():
        raise ThesisError(f"security {new.security} is not admitted")
    _check_universe(turn.version.universe, new.security, today)
    # Two requests of one turn cannot both take a place. A seat has one turn at a time, so nobody
    # else writes its theses.
    Turn.objects.select_for_update().get(id=turn.id)
    seat = turn.version.seat
    _check_place(seat, new)
    thesis = Thesis.objects.create(
        seat=seat,
        turn=turn,
        security_id=new.security,
        written_at=written_at,
        price_assumes=new.price_assumes,
        view=new.view,
        wrong_if=new.wrong_if,
        horizon=horizon,
        replaces_id=new.replaces,
    )
    for claim in claims:
        claim.thesis = thesis
        claim.save()
    return thesis


def claim_of(number: int) -> Claim:
    claim = Claim.objects.select_related("thesis", "verdict").filter(id=number).first()
    if claim is None:
        raise ThesisError(f"there is no claim {number}")
    return claim


@transaction.atomic
def rule(turn: Turn, number: int, outcome: str, evidence: str) -> Verdict:
    ruled_at = now()
    if outcome not in Verdict.Outcome.values:
        raise ThesisError(f"an outcome is one of {', '.join(Verdict.Outcome.values)}")
    _check(evidence, "the evidence", LONGEST_EVIDENCE)
    # Locked, so that of two verdicts at once the second finds the first.
    Claim.objects.select_for_update().filter(id=number).first()
    claim = claim_of(number)
    seat = turn.version.seat
    if claim.thesis.seat == seat:
        raise ThesisError(f"claim {number} is your seat's own, and only another seat rules on it")
    if Verdict.objects.filter(claim=claim).exists():
        raise ThesisError(f"claim {number} has a verdict already, and it is never changed")
    if not can_be_ruled_on(claim.due, ruled_at):
        raise ThesisError(
            f"claim {number} is due on {claim.due}, and can be ruled on once that day has ended "
            "in New York"
        )
    return Verdict.objects.create(
        claim=claim, seat=seat, turn=turn, ruled_at=ruled_at, outcome=outcome, evidence=evidence
    )


def _check(text: str, what: str, longest: int) -> None:
    if fault := fault_of(text, what, longest):
        raise ThesisError(fault)


def _claim(place: int, new: NewClaim, today: date) -> Claim:
    """The claim, not stored yet. `place` is where it stands in the thesis, from 1."""
    _check(new.statement, f"the statement of claim {place}", LONGEST_STATEMENT)
    return Claim(
        statement=new.statement,
        due=_later_day(new.due, f"the due day of claim {place}", today, FURTHEST_DUE),
        probability=_probability(place, new.probability),
    )


def _later_day(text: str, what: str, today: date, furthest: int) -> date:
    """A day that is later than today, and so many days after it at most."""
    try:
        day = date.fromisoformat(text) if _DAY.fullmatch(text) else None
    except ValueError:
        day = None
    if day is None:
        raise ThesisError(f"{what} is no day as 2027-01-04 is one")
    if day <= today:
        raise ThesisError(f"{what} is {day}, which is not later than today, {today} in New York")
    if day > today + timedelta(days=furthest):
        raise ThesisError(f"{what} is {day}, which is over {furthest} days after today, {today}")
    return day


def _probability(place: int, text: str) -> Decimal:
    probability = Decimal(text) if _PROBABILITY.fullmatch(text) else None
    if probability is None or not 0 < probability < 1:
        raise ThesisError(
            f"the probability of claim {place} is not a decimal above 0 and below 1 with 4 digits "
            "after the point at most, as 0.65 is one"
        )
    return probability


def _check_universe(universe: str | None, security: int, today: date) -> None:
    """A seat whose file names a universe writes on its members of today alone."""
    if universe and universe not in universes_of([security], today).get(security, []):
        raise ThesisError(
            f"security {security} is not a member of {universe} today, {today} in New York, and "
            "your theses are on its members alone"
        )


def _check_place(seat: str, new: NewThesis) -> None:
    """A seat has one current thesis about a security, so that one view does not count twice."""
    if new.replaces is None:
        current = Thesis.objects.filter(seat=seat, security=new.security, replaced_by=None).first()
        if current:
            raise ThesisError(
                f"thesis {current.id} is your current one about security {new.security}: "
                "to take its place, name it in `replaces`"
            )
        return
    old = Thesis.objects.filter(id=new.replaces, seat=seat).first()
    if old is None:
        raise ThesisError(f"you have no thesis {new.replaces} to replace")
    if old.security_id != new.security:
        raise ThesisError(
            f"thesis {old.id} is about security {old.security_id}, and one about {new.security} "
            "cannot replace it"
        )
    if Thesis.objects.filter(replaces=old).exists():
        raise ThesisError(f"thesis {old.id} has been replaced already")

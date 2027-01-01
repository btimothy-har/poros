"""The pages: what the seats did, to read. Nothing here changes a record.

Each needs a login (LoginRequiredMiddleware), and none is in the API's service.
"""

from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from django.contrib.auth.decorators import login_not_required
from django.db.models import Q, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from poros.thinking.models import Claim, Note, Thesis, Turn, Version
from poros.thinking.notes import notes_of
from poros.thinking.pages.messages import Text, parts_of, text_of
from poros.thinking.theses import can_be_ruled_on, now, probability_text, without_verdict
from poros.thinking.wakes import state_of
from poros.warehouse.identity.models import Code

# How many of a seat's turns its page shows.
NEWEST_TURNS = 10


def seats(request: HttpRequest) -> HttpResponse:
    shown = []
    for seat in Version.objects.order_by("seat").values_list("seat", flat=True).distinct():
        turns = Turn.objects.filter(version__seat=seat).select_related("version")
        shown.append(
            {
                "name": seat,
                "versions": Version.objects.filter(seat=seat).order_by("-number"),
                "turns": turns.order_by("-id")[:NEWEST_TURNS],
                "notes": notes_of(seat, struck=False),
            }
        )
    return render(request, "pages/seats.html", {"seats": shown})


def theses(request: HttpRequest) -> HttpResponse:
    found = list(_theses().order_by("-written_at", "-id"))
    codes = _codes(thesis.security_id for thesis in found)
    moment = now()
    rows = []
    for thesis in found:
        states = Counter(_state(claim, moment) for claim in thesis.claims.all())
        rows.append(
            {
                "thesis": thesis,
                "code": codes.get(thesis.security_id),
                "open": states["open"],
                "due": states["due"],
                "ruled": states["ruled"],
                "replaced_by": getattr(thesis, "replaced_by", None),
            }
        )
    return render(request, "pages/theses.html", {"rows": rows})


def thesis(request: HttpRequest, number: int) -> HttpResponse:
    found = _theses().filter(id=number).first()
    if found is None:
        raise Http404
    moment = now()
    claims = [
        {
            "claim": claim,
            "state": _state(claim, moment),
            "probability": probability_text(claim.probability),
            "verdict": getattr(claim, "verdict", None),
        }
        for claim in found.claims.all()
    ]
    context = {
        "thesis": found,
        "code": _codes([found.security_id]).get(found.security_id),
        "replaced_by": getattr(found, "replaced_by", None),
        "claims": claims,
    }
    return render(request, "pages/thesis.html", context)


def waiting(request: HttpRequest) -> HttpResponse:
    """The claims whose day has ended and that nobody has ruled on, the oldest first."""
    claims = list(without_verdict(now()))
    codes = _codes(claim.thesis.security_id for claim in claims)
    turns: defaultdict[int | None, list[Turn]] = defaultdict(list)
    for found in (
        Turn.objects.filter(update__claim__in=claims).select_related("update").order_by("id")
    ):
        turns[found.update.claim_id].append(found)
    rows = [
        {
            "claim": claim,
            "code": codes.get(claim.thesis.security_id),
            "probability": probability_text(claim.probability),
            "turns": turns[claim.id],
            "state": state_of(turns[claim.id]),
        }
        for claim in claims
    ]
    return render(request, "pages/waiting.html", {"rows": rows})


def turn(request: HttpRequest, number: int) -> HttpResponse:
    found = Turn.objects.select_related("version", "update__claim").filter(id=number).first()
    if found is None:
        raise Http404
    # Never the pass, of which only a hash is kept, and it is not for a page either.
    context: dict[str, Any] = {
        "turn": found,
        "given": _text(found.given),
        "messages": [
            {"message": message, "parts": parts_of(message.line)}
            for message in found.messages.order_by("number")
        ],
        "plans": [
            {
                "plan": submission.plan,
                "target": _price(submission.plan.target),
                "stop": _price(submission.plan.stop),
            }
            for submission in found.submissions.select_related("plan").order_by("plan_id")
        ],
        "notes": Note.objects.filter(Q(written_turn=found) | Q(struck_turn=found)).order_by("id"),
        "theses": found.theses.order_by("id"),
        "verdicts": found.verdicts.select_related("claim").order_by("id"),
        "lookups": found.lookups.order_by("id"),
    }
    return render(request, "pages/turn.html", context)


@login_not_required
def style(_request: HttpRequest) -> HttpResponse:
    """The one stylesheet. The login's page needs it too."""
    return HttpResponse(_style(), content_type="text/css; charset=utf-8")


@cache
def _style() -> str:
    return (Path(__file__).parent / "style.css").read_text()


def _theses() -> QuerySet[Thesis]:
    found = Thesis.objects.select_related("replaced_by", "replaces")
    return found.prefetch_related("claims__verdict")


def _state(claim: Claim, moment: datetime) -> str:
    if getattr(claim, "verdict", None):
        return "ruled"
    return "due" if can_be_ruled_on(claim.due, moment) else "open"


def _codes(securities: Any) -> dict[int, str]:
    """The code that each security has now, for those that have one."""
    held = Code.objects.filter(security_id__in=set(securities), until=None)
    return dict(held.values_list("security_id", "code"))


def _price(price: Decimal | None) -> str:
    """As the seat wrote it, without the zeros that the column adds."""
    return "none" if price is None else format(price.normalize(), "f")


def _text(value: str | None) -> Text | None:
    return None if value is None else text_of(value)

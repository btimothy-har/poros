"""The API that the agent in the sandbox calls. It can submit a plan, look up a company, write, list
and strike its seat's notes, hand in and list its seat's theses, and read a claim and rule on it.
Nothing else. At one address an MCP server hands out the same doors, but for plans, as tools
(`mcp.py`).

It is apart from the engine's (`poros.trading.api`), whose description the Rust types come from. The
engine has a token. The agent has a pass that the waker made for its turn, and is known by it.
"""

from datetime import datetime

from django.db import transaction
from django.http import HttpRequest, HttpResponse
from ninja import NinjaAPI, Schema, Status
from ninja.security import HttpBearer

from poros.thinking import mcp
from poros.thinking.lookups import Found, LookupRefusedError, NotFound, Question, look_up
from poros.thinking.models import Claim, Note, Submission, Thesis, Turn, Verdict
from poros.thinking.notes import Kept, NewNote, NoteError, Strike, notes_of, strike, write
from poros.thinking.theses import (
    ClaimToJudge,
    NewThesis,
    OwnThesis,
    Ruled,
    Ruling,
    ThesisError,
    claim_of,
    hand_in,
    rule,
    theses_of,
)
from poros.thinking.turns import turn_of
from poros.trading import models
from poros.trading.plans import NewPlan, PlanError, Proposal, submit


class TurnPass(HttpBearer):
    def authenticate(self, _request: HttpRequest, token: str) -> Turn | None:
        return turn_of(token)


class TurnRequest(HttpRequest):
    """One that `TurnPass` let in."""

    auth: Turn


seats = NinjaAPI(
    title="Poros, for a seat",
    version="1",
    auth=TurnPass(),
    docs_url=None,
    openapi_url=None,
    urls_namespace="seats",
)


class Taken(Schema):
    id: int
    submitted_at: datetime


class Refused(Schema):
    detail: str


@seats.post("/plans", response={201: Taken, 422: Refused})
def submit_plan(
    request: TurnRequest,
    proposal: Proposal,
) -> Status[models.Plan] | Status[Refused]:
    turn = request.auth
    try:
        with transaction.atomic():
            plan = submit(NewPlan(seat=turn.version.seat, **proposal.model_dump()))
            Submission.objects.create(plan=plan, turn=turn)
    except PlanError as error:
        return Status(422, Refused(detail=str(error)))
    return Status(201, plan)


# The seat's notes. It is the pass that says whose, so no request names a seat.


@seats.post("/notes", response={201: Kept, 422: Refused})
def write_note(request: TurnRequest, new: NewNote) -> Status[Note] | Status[Refused]:
    try:
        return Status(201, write(request.auth, new.text))
    except NoteError as error:
        return Status(422, Refused(detail=str(error)))


@seats.get("/notes", response=list[Kept])
def list_notes(request: TurnRequest, struck: bool = False) -> list[Note]:  # noqa: FBT001, FBT002
    return list(notes_of(request.auth.version.seat, struck=struck))


@seats.post("/notes/{number}/strike", response={200: Kept, 422: Refused})
def strike_note(request: TurnRequest, number: int, why: Strike) -> Status[Note] | Status[Refused]:
    try:
        return Status(200, strike(request.auth, number, why.reason))
    except NoteError as error:
        return Status(422, Refused(detail=str(error)))


@seats.post("/fundamentals", response={200: Found, 422: NotFound})
def look_up_fundamentals(
    request: TurnRequest, question: Question
) -> Status[Found] | Status[NotFound]:
    try:
        answer = look_up(request.auth, question.security, question.part, question.newest)
    except LookupRefusedError as error:
        return Status(422, NotFound(detail=str(error), fetched_at=error.fetched_at))
    return Status(200, Found.of(answer))


# Theses, their claims, and the verdicts. A seat sees its own theses, and of any claim what a judge
# is to know.


@seats.post("/theses", response={201: OwnThesis, 422: Refused})
def hand_in_thesis(request: TurnRequest, new: NewThesis) -> Status[Thesis] | Status[Refused]:
    try:
        return Status(201, hand_in(request.auth, new))
    except ThesisError as error:
        return Status(422, Refused(detail=str(error)))


@seats.get("/theses", response=list[OwnThesis])
def list_theses(request: TurnRequest, replaced: bool = False) -> list[Thesis]:  # noqa: FBT001, FBT002
    return list(theses_of(request.auth.version.seat, replaced=replaced))


@seats.get("/claims/{number}", response={200: ClaimToJudge, 422: Refused})
def read_claim(
    request: TurnRequest,  # noqa: ARG001
    number: int,
) -> Status[Claim] | Status[Refused]:
    try:
        return Status(200, claim_of(number))
    except ThesisError as error:
        return Status(422, Refused(detail=str(error)))


@seats.post("/claims/{number}/verdict", response={201: Ruled, 422: Refused})
def rule_on_claim(
    request: TurnRequest, number: int, ruling: Ruling
) -> Status[Verdict] | Status[Refused]:
    try:
        return Status(201, rule(request.auth, number, ruling.outcome, ruling.evidence))
    except ThesisError as error:
        return Status(422, Refused(detail=str(error)))


@seats.post("/mcp")
def use_tools(request: TurnRequest) -> HttpResponse:
    """Any other method gets a 405, by which a client knows that there is no stream to open."""
    return mcp.answer(request, request.auth)

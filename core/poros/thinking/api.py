"""The API that the agent in the sandbox calls. It can submit a plan, and write, list and
strike its seat's notes. Nothing else.

It is apart from the engine's (`poros.trading.api`), whose description the Rust types come from. The
engine has a token. The agent has a pass that the waker made for its turn, and is known by it.
"""

from datetime import datetime

from django.db import transaction
from django.http import HttpRequest
from ninja import NinjaAPI, Schema, Status
from ninja.security import HttpBearer
from pydantic import ConfigDict

from poros.thinking.models import Note, Submission, Turn
from poros.thinking.notes import NoteError, notes_of, strike, write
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


class NewNote(Schema):
    model_config = ConfigDict(extra="forbid")

    text: str


class Strike(Schema):
    model_config = ConfigDict(extra="forbid")

    reason: str


class Kept(Schema):
    id: int
    text: str
    written_at: datetime
    written_turn_id: int
    struck_at: datetime | None
    struck_turn_id: int | None
    reason: str | None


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

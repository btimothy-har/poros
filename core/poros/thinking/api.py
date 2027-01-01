"""The API that the agent in the sandbox calls. It can submit a plan and look up a
company, and nothing else.

It is apart from the engine's (`poros.trading.api`), whose description the Rust types come from. The
engine has a token. The agent has a pass that the waker made for its turn, and is known by it.
"""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any

from django.db import transaction
from django.http import HttpRequest
from ninja import NinjaAPI, Schema, Status
from ninja.security import HttpBearer
from pydantic import ConfigDict, Field

from poros.thinking.lookups import Answer, LookupRefusedError, look_up
from poros.thinking.models import Submission, Turn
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


# One key on the way to a part. Postgres stores no zero byte.
type Key = Annotated[str, Field(max_length=200, pattern=r"^[^\x00]*$")]


class Question(Schema):
    model_config = ConfigDict(extra="forbid")

    security: int = Field(gt=0, lt=2**63)
    # The keys that lead to the part, from the outside in. Without any, the list of all there is.
    part: list[Key] | None = Field(None, max_length=20)
    newest: int | None = Field(None, gt=0, lt=2**31)


class Periods(Schema):
    count: int
    newest: str
    oldest: str


class Listed(Schema):
    name: str
    characters: int
    periods: Periods | None


class Found(Schema):
    fetched_at: datetime
    characters: int
    content: Any
    parts: list[Listed] | None

    @staticmethod
    def of(answer: Answer) -> "Found":
        return Found.model_validate({"fetched_at": answer.fetched_at, **asdict(answer.cut)})


class NotFound(Refused):
    fetched_at: datetime | None


@seats.post("/fundamentals", response={200: Found, 422: NotFound})
def look_up_fundamentals(
    request: TurnRequest, question: Question
) -> Status[Found] | Status[NotFound]:
    try:
        answer = look_up(request.auth, question.security, question.part, question.newest)
    except LookupRefusedError as error:
        return Status(422, NotFound(detail=str(error), fetched_at=error.fetched_at))
    return Status(200, Found.of(answer))

"""The API that the agent in the sandbox calls. A seat's doors are its tools, which an MCP server
hands out at one address (`mcp.py`). Beside that there is one request, by which a plan is submitted:
no seat does so yet, and no tool is there for it.

It is apart from the engine's (`poros.trading.api`), whose description the Rust types come from. The
engine has a token. The agent has a pass that the waker made for its turn, and is known by it.
"""

from datetime import datetime

from django.db import transaction
from django.http import HttpRequest, HttpResponse
from ninja import NinjaAPI, Schema, Status
from ninja.security import HttpBearer

from poros.thinking import mcp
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


@seats.post("/mcp")
def use_tools(request: TurnRequest) -> HttpResponse:
    """Any other method gets a 405, by which a client knows that there is no stream to open."""
    return mcp.answer(request, request.auth)

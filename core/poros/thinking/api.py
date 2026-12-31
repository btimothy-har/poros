"""The API that the agent in the sandbox calls. It can submit a plan, and nothing else.

It is apart from the engine's (`poros.trading.api`), whose description the Rust types come from, and
each has a token of its own.
"""

from datetime import datetime
from secrets import compare_digest

from django.conf import settings
from django.http import HttpRequest
from ninja import NinjaAPI, Schema, Status
from ninja.security import HttpBearer

from poros.trading import models
from poros.trading.plans import NewPlan, PlanError, Proposal, submit

# Whose plans these are. The agent does not get to say.
SEAT = "researcher"


class SandboxToken(HttpBearer):
    def authenticate(self, _request: HttpRequest, token: str) -> bool:
        expected: str = settings.SANDBOX_API_TOKEN
        return bool(expected) and compare_digest(token.encode(), expected.encode())


seats = NinjaAPI(
    title="Poros, for a seat",
    version="1",
    auth=SandboxToken(),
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
    request: HttpRequest,  # noqa: ARG001
    proposal: Proposal,
) -> Status[models.Plan] | Status[Refused]:
    try:
        return Status(201, submit(NewPlan(seat=SEAT, **proposal.model_dump())))
    except PlanError as error:
        return Status(422, Refused(detail=str(error)))

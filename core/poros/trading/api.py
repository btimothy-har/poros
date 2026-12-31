"""The API between Django and the engine, which is its only caller.

`trade/api.json` is its description, and the engine's types come from it. After a change here run
`make api`, then make the engine follow. references/joint.md says more.
"""

from datetime import date, datetime
from secrets import compare_digest
from typing import Literal

from django.conf import settings
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI, Schema, Status
from ninja.security import HttpBearer
from pydantic import ConfigDict

from poros.trading import models
from poros.trading.plans import Price


class EngineToken(HttpBearer):
    def authenticate(self, _request: HttpRequest, token: str) -> bool:
        expected: str = settings.API_TOKEN
        return bool(expected) and compare_digest(token.encode(), expected.encode())


api = NinjaAPI(
    title="Poros",
    # Of the description, and not of Poros, so that a release does not change it.
    version="1",
    description="What the engine reads and writes. A price is a text with a plain decimal.",
    auth=EngineToken(),
    docs_url=None,
    openapi_url=None,
)


class Plan(Schema):
    id: int
    seat: str
    submitted_at: datetime
    security: int
    thesis: str
    conviction: Literal["low", "medium", "high"]
    horizon: int
    entry_good_for: int
    target: Price | None
    stop: Price | None
    replaces: int | None
    state: Literal["waiting", "open", "closed", "rejected"]
    reason: str | None

    @staticmethod
    def resolve_security(plan: models.Plan) -> int:
        return plan.security_id

    @staticmethod
    def resolve_replaces(plan: models.Plan) -> int | None:
        return plan.replaces_id


class PriceRead(Schema):
    """The trial's only event: a security's open on a day, and the plan's target as it arrived."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["price_read"]
    day: date
    open: Price
    target: Price | None


class Written(Schema):
    id: int
    written_at: datetime


@api.get("/plans/{plan_id}", response=Plan, operation_id="read_plan", summary="Read a plan")
def read_plan(request: HttpRequest, plan_id: int) -> models.Plan:  # noqa: ARG001
    return get_object_or_404(models.Plan, id=plan_id)


@api.post(
    "/plans/{plan_id}/events",
    response={201: Written},
    operation_id="write_event",
    summary="Write what happened to a plan",
)
def write_event(
    request: HttpRequest,  # noqa: ARG001
    plan_id: int,
    event: PriceRead,
) -> Status[models.Event]:
    plan = get_object_or_404(models.Plan, id=plan_id)
    details = event.model_dump(mode="json", exclude={"kind"})
    written = models.Event.objects.create(plan=plan, kind=event.kind, details=details)
    return Status(201, written)

"""How a seat submits a plan: the one way in. No size, no order and no ticker is taken."""

import re
from decimal import Decimal
from typing import Annotated, Any

from django.db import transaction
from ninja import Schema
from pydantic import BeforeValidator, ConfigDict, Field, PlainSerializer, WithJsonSchema

from poros.trading.models import Plan
from poros.warehouse.identity.models import Security

# What Decimal(38, 18) holds.
_PLAIN_DECIMAL = re.compile(r"[0-9]{1,20}(\.[0-9]{1,18})?")


def _from_text(value: Any) -> Decimal:
    if isinstance(value, Decimal):  # From the database.
        return value
    if not (isinstance(value, str) and _PLAIN_DECIMAL.fullmatch(value)):
        raise ValueError(
            "a price is a text with a plain decimal, "
            "of 20 digits before the point and 18 after at most"
        )
    return Decimal(value)


# Crosses as a text both ways, and never as `1E-18`. trade/build.rs knows it by this format.
Price = Annotated[
    Decimal,
    BeforeValidator(_from_text),
    PlainSerializer(lambda price: format(price, "f"), return_type=str),
    WithJsonSchema({"type": "string", "format": "decimal"}),
]
PriceAboveZero = Annotated[Price, Field(gt=0)]


class PlanError(Exception):
    """A plan cannot be taken. The message says why."""


class Proposal(Schema):
    """What a seat writes. `submitted_at` is not its to give: it is when Poros takes the plan."""

    model_config = ConfigDict(extra="forbid")

    security: int
    thesis: str = Field(min_length=1)
    conviction: Plan.Conviction
    horizon: int = Field(ge=1)
    entry_good_for: int = Field(ge=1)
    target: PriceAboveZero | None = None
    stop: PriceAboveZero | None = None
    replaces: int | None = None


class NewPlan(Proposal):
    """A proposal, and whose it is."""

    seat: str = Field(min_length=1)


@transaction.atomic
def submit(new: NewPlan) -> Plan:
    if not Security.objects.filter(id=new.security).exists():
        raise PlanError(f"there is no security {new.security}")
    if new.replaces is not None:
        # Locked, so that two new versions cannot both take its place.
        old = Plan.objects.select_for_update().filter(id=new.replaces).first()
        if old is None:
            raise PlanError(f"there is no plan {new.replaces} to replace")
        if Plan.objects.filter(replaces=old).exists():
            raise PlanError(f"plan {old.id} has been replaced already")
    values = new.model_dump(exclude={"security", "replaces", "target", "stop"})
    return Plan.objects.create(
        **values,
        target=new.target,
        stop=new.stop,
        security_id=new.security,
        replaces_id=new.replaces,
    )

"""Plans and their API: what a seat may write, what is kept, and who may read it."""

import os
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client
from pydantic import ValidationError
from pytest_django.fixtures import Settings

from poros.trading.models import Event, Plan
from poros.trading.plans import NewPlan, PlanError, submit
from poros.warehouse.identity.models import Security

DESCRIPTION = Path(__file__).parents[2] / "trade" / "api.json"
TOKEN = "an-invented-token-of-32-characters"


def new_plan(**changes: Any) -> NewPlan:
    written = {
        "seat": "trader",
        "security": 1,
        "thesis": "Invented",
        "conviction": "low",
        "horizon": 20,
        "entry_good_for": 3,
    }
    return NewPlan.model_validate(written | changes)


@pytest.fixture
def security(db: None) -> Security:  # noqa: ARG001
    return Security.objects.create(id=1, admitted_at=datetime(2027, 1, 1, tzinfo=UTC))


@pytest.fixture
def engine(settings: Settings) -> Client:
    settings.API_TOKEN = TOKEN
    return Client(headers={"Authorization": f"Bearer {TOKEN}"})


PRICE_READ = {"kind": "price_read", "day": "2027-01-04", "open": "12.5", "target": None}


@pytest.mark.usefixtures("security")
def test_a_plan_is_kept_as_written_and_waits(engine: Client) -> None:
    before = datetime.now(UTC)
    plan = submit(new_plan(target="101.250000000000000001"))
    assert before <= plan.submitted_at <= datetime.now(UTC)
    read = engine.get(f"/api/plans/{plan.id}").json()
    del read["submitted_at"]
    assert read == {
        "id": plan.id,
        "seat": "trader",
        "security": 1,
        "thesis": "Invented",
        "conviction": "low",
        "horizon": 20,
        "entry_good_for": 3,
        "target": "101.250000000000000001",
        "stop": None,
        "replaces": None,
        "state": "waiting",
        "reason": None,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("size", 100, id="a size"),
        pytest.param("ticker", "AAA", id="a ticker"),
        pytest.param("state", "open", id="the engine's state"),
        pytest.param("submitted_at", "2020-01-01T00:00:00Z", id="a moment of its own"),
        pytest.param("conviction", "certain", id="an unknown conviction"),
        pytest.param("horizon", 0, id="no session"),
        pytest.param("target", 101.25, id="a price as a number"),
        pytest.param("target", "0", id="a price of zero"),
        pytest.param("stop", "1.0000000000000000001", id="a price of 19 places"),
    ],
)
def test_a_plan_with_what_no_seat_may_write_is_refused(field: str, value: Any) -> None:
    with pytest.raises(ValidationError, match=field):
        new_plan(**{field: value})


@pytest.mark.usefixtures("security")
def test_a_new_version_names_the_plan_that_it_replaces_and_only_one_may() -> None:
    first = submit(new_plan())
    assert submit(new_plan(replaces=first.id)).replaces_id == first.id
    with pytest.raises(PlanError, match=f"plan {first.id} has been replaced already"):
        submit(new_plan(replaces=first.id))


@pytest.mark.usefixtures("security")
def test_the_database_changes_a_plans_state_and_nothing_else_of_a_plan_or_an_event() -> None:
    plan = submit(new_plan())
    event = Event.objects.create(plan=plan, kind="price_read", details={})
    plans, events = Plan.objects.filter(id=plan.id), Event.objects.filter(id=event.id)
    assert plans.update(state="rejected", reason="Invented") == 1
    for change in (
        lambda: plans.update(thesis="Another"),
        lambda: plans.update(stop=Decimal(1)),
        lambda: events.update(kind="another"),
        events.delete,
        plans.delete,
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            change()


@pytest.mark.usefixtures("security", "engine")
@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no token"),
        pytest.param({"Authorization": "Bearer another"}, id="another token"),
        pytest.param({"Authorization": "Bearer "}, id="an empty token"),
    ],
)
def test_whoever_lacks_the_token_reads_and_writes_nothing(headers: dict[str, str]) -> None:
    address = f"/api/plans/{submit(new_plan()).id}"
    stranger = Client(headers=headers)
    assert stranger.get(address).status_code == 401
    answer = stranger.post(f"{address}/events", PRICE_READ, content_type="application/json")
    assert answer.status_code == 401
    assert not Event.objects.exists()


@pytest.mark.parametrize("token", ["", "x" * 31])
def test_the_server_does_not_start_without_a_long_token(token: str) -> None:
    run = subprocess.run(
        [sys.executable, "-c", "import poros.project.wsgi"],
        env={**os.environ, "POROS_API_TOKEN": token},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert "POROS_API_TOKEN needs 32 characters or more" in run.stderr


def test_the_committed_description_is_the_apis_own() -> None:
    described = StringIO()
    call_command("describe", stdout=described)
    assert DESCRIPTION.read_text() == described.getvalue(), (
        "the API has changed: run `make api`, then make the engine in trade/ follow"
    )

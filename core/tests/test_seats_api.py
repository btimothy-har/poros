"""The API that the agent in the sandbox calls: what it takes, and from whom."""

import os
import subprocess
import sys
from datetime import UTC, datetime

import pytest
from django.test import Client
from pytest_django.fixtures import Settings

from poros.trading.models import Event, Plan
from poros.warehouse.identity.models import Security

TOKEN = "an-invented-token-of-the-sandboxs-own"
ENGINES = "an-invented-token-of-the-engines-own"
PROPOSAL = {
    "security": 1,
    "thesis": "Invented",
    "conviction": "low",
    "horizon": 20,
    "entry_good_for": 3,
    "target": "101.250000000000000001",
}


@pytest.fixture(autouse=True)
def tokens(db: None, settings: Settings) -> None:  # noqa: ARG001
    settings.SANDBOX_API_TOKEN, settings.API_TOKEN = TOKEN, ENGINES
    Security.objects.create(id=1, admitted_at=datetime(2027, 1, 1, tzinfo=UTC))


def submit(proposal: dict[str, object], token: str = TOKEN) -> int:
    agent = Client(headers={"Authorization": f"Bearer {token}"})
    return agent.post("/seats/plans", proposal, content_type="application/json").status_code


def test_a_plan_of_the_sandbox_is_taken_and_the_server_says_whose_it_is() -> None:
    assert submit(PROPOSAL) == 201
    plan = Plan.objects.get()
    assert (plan.seat, plan.security_id) == ("researcher", 1)
    assert str(plan.target) == "101.250000000000000001"


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"seat": "trader"}, id="a seat of its own choice"),
        pytest.param({"security": 2}, id="an unknown security"),
        pytest.param({"target": 101.25}, id="a price as a number"),
    ],
)
def test_a_plan_that_the_sandbox_may_not_write_is_refused(changes: dict[str, object]) -> None:
    assert submit(PROPOSAL | changes) == 422
    assert not Plan.objects.exists()


def test_neither_token_opens_the_others_part_of_the_api() -> None:
    assert submit(PROPOSAL, token=ENGINES) == 401
    assert submit(PROPOSAL) == 201
    address = f"/api/plans/{Plan.objects.get().id}"
    agent = Client(headers={"Authorization": f"Bearer {TOKEN}"})
    event = {"kind": "price_read", "day": "2027-01-04", "open": "12.5", "target": None}
    assert agent.get(address).status_code == 401
    answer = agent.post(f"{address}/events", event, content_type="application/json")
    assert answer.status_code == 401
    assert not Event.objects.exists()


def test_without_a_token_in_the_settings_nobody_gets_in(settings: Settings) -> None:
    settings.SANDBOX_API_TOKEN = ""
    assert submit(PROPOSAL, token="") == 401


@pytest.mark.parametrize("token", [pytest.param("x" * 31, id="short"), pytest.param(ENGINES)])
def test_the_server_does_not_start_with_a_short_token_or_the_engines(token: str) -> None:
    run = subprocess.run(
        [sys.executable, "-c", "import poros.project.wsgi"],
        env={**os.environ, "POROS_API_TOKEN": ENGINES, "POROS_SANDBOX_API_TOKEN": token},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert "POROS_SANDBOX_API_TOKEN needs" in run.stderr

"""The engine itself, the Rust program in `trade`, between Django's API and ClickHouse."""

import subprocess
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

import pytest
from clickhouse_connect.driver.client import Client
from django.conf import settings
from django.core.handlers.wsgi import WSGIHandler
from django.core.signals import request_finished, request_started
from pytest_django.fixtures import Settings

from poros.trading.models import Event, Plan
from poros.trading.plans import NewPlan, submit
from poros.warehouse.identity.models import Security
from tests.conftest import MARKET_DATA
from tests.test_dbt import address

TRADE = Path(__file__).parents[2] / "trade"
TOKEN = "an-invented-token-of-32-characters"
MONDAY = date(2027, 1, 4)
TARGET = "99999999999999999999.999999999999999999"
OPEN = "88888888888888888888.123456789012345678"

type Engine = Callable[..., subprocess.CompletedProcess[str]]


class Quiet(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Nothing."""


@pytest.fixture(scope="session")
def program() -> Path:
    subprocess.run(["cargo", "build", "--quiet", "--locked"], cwd=TRADE, check=True)
    return TRADE / "target" / "debug" / "poros-trade"


@pytest.fixture
def engine(
    program: Path,
    db: None,  # noqa: ARG001
    clickhouse: Client,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> Engine:
    """Runs it against the API, which answers from this very thread and so sees the test's own
    transaction. `live_server` cannot: it empties every table, which the register refuses."""
    settings.API_TOKEN = TOKEN
    # Django closes its connection around a request, and with it would go the test's transaction.
    for signal in (request_started, request_finished):
        monkeypatch.setattr(signal, "send", lambda **_options: [])
    clickhouse.command(f"CREATE DATABASE {MARKET_DATA}")
    clickhouse.command(
        f"CREATE TABLE {MARKET_DATA}.daily_prices"
        " (security_id Int64, date Date, open Nullable(Decimal(38, 18)))"
        " ENGINE = MergeTree ORDER BY (security_id, date)"
    )
    # Another security's price, and another day's.
    others = [(2, MONDAY, Decimal(2)), (1, date(2027, 1, 5), Decimal(3))]
    clickhouse.insert(f"{MARKET_DATA}.daily_prices", [(1, MONDAY, Decimal(OPEN)), *others])

    def run(plan: Plan, day: date = MONDAY, token: str = TOKEN) -> subprocess.CompletedProcess[str]:
        with make_server("127.0.0.1", 0, WSGIHandler(), handler_class=Quiet) as server:
            server.timeout = 0.05
            process = subprocess.Popen(
                [program, "--plan", str(plan.id), "--day", str(day)],
                env={
                    "POROS_API_URL": f"http://127.0.0.1:{server.server_port}",
                    "POROS_API_TOKEN": token,
                    "POROS_ENGINE_CLICKHOUSE_URL": address(settings.CLICKHOUSE),
                },
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            while process.poll() is None:
                server.handle_request()
            out, err = process.communicate()
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)

    return run


@pytest.fixture
def plan(db: None) -> Plan:  # noqa: ARG001
    Security.objects.create(id=1, admitted_at=datetime(2027, 1, 1, tzinfo=UTC))
    written = {"seat": "trader", "security": 1, "thesis": "Invented", "conviction": "low"}
    sessions = {"horizon": 20, "entry_good_for": 3}
    return submit(NewPlan.model_validate({**written, **sessions, "target": TARGET}))


def test_a_plan_goes_in_and_one_event_comes_back_with_both_prices_exact(
    engine: Engine, plan: Plan
) -> None:
    run = engine(plan)
    assert (run.returncode, run.stderr) == (0, "")
    event = Event.objects.get()
    assert (event.plan_id, event.kind) == (plan.id, "price_read")
    assert event.details == {"day": "2027-01-04", "open": OPEN, "target": TARGET}


@pytest.mark.parametrize(
    ("change", "said"),
    [
        pytest.param({"token": "another"}, "the API answered 401", id="a refused token"),
        pytest.param({"day": date(2027, 1, 6)}, "there is no price", id="a day without a price"),
    ],
)
def test_an_engine_that_fails_says_why_without_a_secret_and_writes_no_event(
    engine: Engine, plan: Plan, change: dict[str, object], said: str
) -> None:
    run = engine(plan, **change)
    assert run.returncode == 1
    assert said in run.stderr
    for secret in (TOKEN, "another", settings.CLICKHOUSE["host"], "http://"):
        assert secret not in run.stdout + run.stderr
    assert not Event.objects.exists()

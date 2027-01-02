import gzip
import json
import re
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import clickhouse_connect
import httpx
import logfire
import pytest
from clickhouse_connect.driver.client import Client
from django.conf import settings
from django.db import connection
from django.test import Client as Browser
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import KeyValue
from pytest_django.fixtures import Settings
from requests import PreparedRequest, Response
from requests.adapters import HTTPAdapter

from poros.thinking.models import Turn, Version
from poros.thinking.turns import Caps, Waker, add_update
from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import land

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

KEY = "invented-key-0123"
# This working copy's own databases, which are `eodhd_raw` and so on in the pages.
EODHD_RAW, REFERENCE, MARKET_DATA = (
    f"{settings.TEST_DATABASE}_{name}" for name in ("eodhd_raw", "reference", "market_data")
)
OBSERVABILITY = Path(__file__).parents[2] / "references" / "observability.md"

type Answer = Callable[[httpx.Request], httpx.Response]
type Provider = Callable[[Answer], None]
# An alert's title and how many hours ago the records came, to the rows that its query finds.
type Alert = Callable[[str, int], list[tuple[Any, ...]]]


class InTurn(Protocol):
    """A seat, and what its agent does in a turn with the turn's pass, to the turn's number."""

    def __call__(
        self, seat: str, act: Callable[[Browser], object], universe: str | None = None
    ) -> int: ...


@dataclass
class Logfire:
    """Stands in for Logfire, and keeps every request that would have gone there."""

    requests: list[PreparedRequest] = field(default_factory=list)

    def answer(self, request: PreparedRequest) -> Response:
        self.requests.append(request)
        response = Response()
        response.status_code = 200
        response.url = request.url or ""
        response._content = b'{"project_name": "invented", "project_url": "http://invented"}'
        if request.method == "POST":
            response._content = b""
        return response

    def bodies(self) -> list[bytes]:
        """What was sent since the test began, uncompressed."""
        logfire.force_flush()
        return [
            gzip.decompress(request.body)
            for request in self.requests
            if isinstance(request.body, bytes)
        ]

    def records(self) -> list[dict[str, Any]]:
        """The records sent, each with its attributes and the environment it comes from."""
        return [
            {
                "name": span.name,
                "environment": _values(sent.resource.attributes)["deployment.environment.name"],
                **_values(span.attributes),
            }
            for body in self.bodies()
            for sent in ExportTraceServiceRequest.FromString(body).resource_spans
            for scope in sent.scope_spans
            for span in scope.spans
        ]


def _values(attributes: Iterable[KeyValue]) -> dict[str, Any]:
    """Logfire sends a dictionary as JSON."""
    values = {}
    for attribute in attributes:
        value = getattr(attribute.value, attribute.value.WhichOneof("value") or "string_value")
        is_json = isinstance(value, str) and value.startswith("{")
        values[attribute.key] = json.loads(value) if is_json else value
    return values


_logfire = Logfire()


def pytest_sessionstart() -> None:
    """Keep the tests away from Logfire, from stores that are not local, and from the working
    ClickHouse database.

    A shell may export a server's address, and the tests create and drop databases there.
    """
    # Never put back, because Logfire also sends from threads and when the process ends.
    HTTPAdapter.send = lambda _adapter, request, **_options: _logfire.answer(request)  # type: ignore[method-assign]
    hosts = {
        "POROS_DATABASE_URL": settings.DATABASES["default"]["HOST"],
        "POROS_CLICKHOUSE_URL": settings.CLICKHOUSE["host"],
    }
    for variable, host in hosts.items():
        if host not in _LOCAL_HOSTS:
            pytest.exit(f"refusing to run tests: {variable} is not local ({host})", returncode=3)
    settings.CLICKHOUSE = {**settings.CLICKHOUSE, "database": settings.TEST_DATABASE}
    # For the pages' tests: Django cannot put a setting back that was empty.
    settings.SECRET_KEY = "invented-for-tests-" * 3


@pytest.fixture
def clickhouse() -> Iterator[Client]:
    """A client on this working copy's own ClickHouse test database, empty for each test. The
    other databases are not there yet: whoever fills them makes them."""
    with clickhouse_connect.get_client(**{**settings.CLICKHOUSE, "database": "default"}) as server:
        for name in (settings.TEST_DATABASE, EODHD_RAW, REFERENCE, MARKET_DATA):
            server.command(f"DROP DATABASE IF EXISTS {name} SYNC")
        server.command(f"CREATE DATABASE {settings.TEST_DATABASE}")
        try:
            with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
                yield client
        finally:
            for name in (settings.TEST_DATABASE, EODHD_RAW, REFERENCE, MARKET_DATA):
                server.command(f"DROP DATABASE IF EXISTS {name} SYNC")


@pytest.fixture
def archive(settings: Settings, tmp_path: Path) -> Path:
    """An archive of the test's own, an invented key, and EODHD's own address."""
    settings.ARCHIVE_DIR = tmp_path / "archive"
    settings.EODHD_API_KEY = KEY
    settings.EODHD_BASE_URL = "https://eodhd.com/api"
    return tmp_path / "archive"


def land_todays_state(archive: Path, day: date) -> None:
    """Land the datasets that have no past for `day`, so that a run is about the others alone."""
    moment = datetime(day.year, day.month, day.day, 13, tzinfo=UTC)
    for dataset in DATASETS.values():
        if dataset.today_only:
            times = {"requested_at": moment, "arrived_at": moment}
            land(archive, dataset, day, params={}, content=b"", **times)


def land_news(archive: Path, today: date) -> None:
    """Land the news of today so far and of the two weeks before it, for the same reason."""
    moment = datetime(today.year, today.month, today.day, 13, tzinfo=UTC)
    for back in range(15):
        times = {"requested_at": moment, "arrived_at": moment}
        day = today - timedelta(days=back)
        land(archive, DATASETS["news"], day, params={}, content=b"", **times)


@pytest.fixture(autouse=True)
def sent(settings: Settings) -> Logfire:
    """What would have gone to Logfire. A shell may export a token, and a test sets its own."""
    logfire.shutdown()
    for thread in threading.enumerate():
        if thread.name == "check_logfire_token":  # The SDK's own, started by an earlier test.
            thread.join()
    _logfire.requests.clear()
    settings.LOGFIRE_TOKEN = ""
    settings.LOGFIRE_ENVIRONMENT = "dev"
    return _logfire


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Provider:
    """Answer every request in place of the network."""

    def answer_with(answer: Answer) -> None:
        monkeypatch.setattr(
            httpx.HTTPTransport, "handle_request", lambda _transport, request: answer(request)
        )

    return answer_with


@pytest.fixture
def alert(db: None, sent: Logfire) -> Alert:  # noqa: ARG001
    """Run an alert's query from the reference over what was sent, as if it came some hours ago.

    Logfire's SQL follows Postgres's, and this table has the columns of its `records` that the
    queries read.
    """
    queries = re.findall(
        r"### ([^\n]+)\n(?:(?!###).)*?```sql\n(.+?)```", OBSERVABILITY.read_text(), re.DOTALL
    )

    def run(title: str, hours_ago: int) -> list[tuple[Any, ...]]:
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TEMPORARY TABLE records (start_timestamp timestamptz, trace_id text,"
                " service_name text, deployment_environment text, span_name text, attributes jsonb)"
            )
            cursor.executemany(
                "INSERT INTO records VALUES"
                " (now() - make_interval(hours => %s), 'a-trace', 'poros', %s, %s, %s)",
                [
                    (hours_ago, record["environment"], record["name"], json.dumps(record))
                    for record in sent.records()
                ],
            )
            cursor.execute(dict(queries)[title])
            return cursor.fetchall()

    return run


class NoUpdateError(Exception):
    """Ends the waker's loop when it would wait."""


class Agent:
    """A program that does one thing in each turn, with the turn's pass."""

    def __init__(self, act: Callable[[str], object]) -> None:
        self.act = act

    def start(self, _version: Version, api_pass: str, _arguments: list[str], _text: str) -> "Agent":
        self.api_pass = api_pass
        return self

    def lines(self) -> Iterator[str]:
        self.act(self.api_pass)
        yield '{"type": "result", "subtype": "success"}'

    def exit_code(self) -> int:
        return 0

    def ask_to_end(self) -> None: ...
    def remove(self) -> None: ...
    def clear(self) -> None: ...


def use(agent: Browser, tool: str, **given: object) -> tuple[bool, Any]:
    """Call a tool as the agent's program does. Gives whether it did it, and what it gave, or why
    not."""
    call = {"name": tool, "arguments": given}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": call}
    answer = agent.post("/seats/mcp", body, content_type="application/json")
    assert answer.status_code == 200, answer.content
    result = answer.json()["result"]
    [block] = result["content"]
    return (False, block["text"]) if result["isError"] else (True, json.loads(block["text"]))


@pytest.fixture
def in_turn(db: None, tmp_path: Path) -> InTurn:  # noqa: ARG001
    """Give the seat a turn, in which it calls the tools with the turn's pass. Gives its number."""

    def run(seat: str, act: Callable[[Browser], object], universe: str | None = None) -> int:
        def pause(_seconds: float) -> None:
            raise NoUpdateError

        definition = "model: invented\neffort: low\nresume: true\nprompt: Invented\n"
        if universe:
            definition += f"universe: {universe}\n"
        (tmp_path / f"{seat}.yaml").write_text(definition)
        add_update(tmp_path, seat, "Invented")
        agent = Agent(
            lambda api_pass: act(Browser(headers={"Authorization": f"Bearer {api_pass}"}))
        )
        with pytest.raises(NoUpdateError):
            Waker(agent, Caps(9, 30, 9), tmp_path, [], lambda _said: None, lambda: None).run(pause)
        turn = Turn.objects.latest("id")
        assert turn.reason is None
        return turn.id

    return run

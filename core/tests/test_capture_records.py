"""What `poros capture` reports to Logfire, read from the requests that would have gone there."""

import io
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from django.core.management import CommandError, call_command
from django.db import connection
from pytest_django.fixtures import Settings

from poros.warehouse.management.commands import capture as command
from tests.conftest import KEY, Answer, Logfire, Provider, land_todays_state
from tests.test_capture_missing import Clock

pytestmark = pytest.mark.usefixtures("archive")

HEADER = "a header of the provider"
WORDS = "the provider's own words"
OBSERVABILITY = Path(__file__).parents[2] / "references" / "observability.md"


def lands(request: httpx.Request) -> httpx.Response:
    address = request.url.copy_remove_param("api_token")  # An answer with the key never lands.
    return httpx.Response(200, headers={"x-said": HEADER}, text=f"{WORDS}: {address}")


def refuses(request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, headers={"x-said": HEADER}, text=f"{WORDS}: {request.url}")


def refuses_splits(request: httpx.Request) -> httpx.Response:
    return refuses(request) if "type" in request.url.params else lands(request)


def is_unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url}")


@pytest.fixture(autouse=True)
def two_sessions_due(archive: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """Thursday 7 and Friday 8 January 2027 are due for every dataset with a past, today's state
    has landed, and there is a token."""
    land_todays_state(archive, date(2027, 1, 11))
    monkeypatch.setattr(command, "datetime", Clock)
    settings.CAPTURE_START = date(2027, 1, 7)
    settings.CAPTURE_MAX_REQUESTS = 2
    settings.LOGFIRE_TOKEN = "invented-token"


def capture(*arguments: str) -> str:
    """Run the command, and return what it says, also when it fails."""
    output = io.StringIO()
    try:
        call_command("capture", *arguments, stdout=output)
    except CommandError as error:
        return str(error)
    return output.getvalue()


def fields(record: dict[str, Any]) -> dict[str, Any]:
    """A record without how long it took, and without what Logfire adds itself."""
    return {
        key: value
        for key, value in record.items()
        if key != "seconds" and not key.startswith(("logfire.", "code."))
    }


def test_a_run_that_lands_two_captures_sends_a_record_for_each_and_one_for_itself(
    provider: Provider, sent: Logfire
) -> None:
    provider(lambda _request: httpx.Response(200, content=b"[1, 2]"))
    capture("--missing", "--job", "daily")

    records = sent.records()
    of_daily = {"environment": "dev", "job": "daily"}
    a_capture = {"name": "capture", **of_daily, "session": "2027-01-08", "bytes": 6}
    assert [fields(record) for record in records] == [
        {**a_capture, "dataset": "bars", "result": "ok"},
        {**a_capture, "dataset": "splits", "result": "ok"},
        {
            "name": "capture run",
            **of_daily,
            "missing": True,
            "landed": 2,
            "still_missing": {
                **{"bars": 1, "splits": 1, "dividends": 2},
                **{"symbols": 0, "symbol-changes": 0, "id-mapping": 0},
            },
            "result": "ok",
        },
    ]
    bars, splits, run = (record["seconds"] for record in records)
    assert 0 <= bars + splits <= run + 0.002  # each is rounded to a thousandth


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        pytest.param(refuses, "bars for 2027-01-08: HTTP 403", id="refused"),
        pytest.param(
            is_unreachable, "bars for 2027-01-08: no answer (ConnectError)", id="no connection"
        ),
    ],
)
def test_a_failure_is_recorded_with_the_message_that_the_command_prints(
    provider: Provider, sent: Logfire, answer: Answer, message: str
) -> None:
    provider(answer)
    assert capture("bars", "--session", "2027-01-08") == message

    failed = {"environment": "dev", "job": "by hand", "result": "failed", "error": message}
    assert [fields(record) for record in sent.records()] == [
        {"name": "capture", "dataset": "bars", "session": "2027-01-08", **failed},
        {"name": "capture run", "missing": False, "landed": 0, **failed},
    ]


def test_an_error_that_is_not_the_commands_own_is_recorded_by_its_type_alone(
    provider: Provider, sent: Logfire, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_arguments: Any, **_options: Any) -> None:
        raise OSError(f"no space left for {KEY}")

    provider(lands)
    monkeypatch.setattr(command, "land", fail)
    with pytest.raises(OSError, match="no space left"):
        capture("--missing")
    assert [record["error"] for record in sent.records()] == ["OSError", "OSError"]
    assert KEY.encode() not in b"".join(sent.bodies())


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lands, id="success"),
        pytest.param(refuses, id="refused"),
        pytest.param(is_unreachable, id="no connection"),
    ],
)
def test_nothing_sent_holds_the_key_the_address_a_header_or_the_providers_text(
    provider: Provider, sent: Logfire, answer: Answer
) -> None:
    provider(answer)
    capture("--missing")

    bodies = b"".join(sent.bodies())
    assert b"capture run" in bodies
    around = "".join(f"{request.url} {request.headers}" for request in sent.requests)
    for secret in (KEY, "api_token", "eodhd.com", "eod-bulk-last-day", HEADER, WORDS):
        assert secret.encode() not in bodies
        assert secret not in around


def test_without_a_token_nothing_is_sent_and_the_command_says_the_same(
    provider: Provider, sent: Logfire, settings: Settings
) -> None:
    settings.LOGFIRE_TOKEN = ""
    provider(lands)
    assert capture("--missing").endswith(
        "landed 2, sessions still missing: 1 of bars, 1 of splits, 2 of dividends"
        ", 0 of symbols, 0 of symbol-changes, 0 of id-mapping\n"
    )
    provider(refuses)
    assert capture("--missing") == "dividends for 2027-01-08: HTTP 403"
    assert sent.bodies() == []
    assert sent.requests == []


@pytest.fixture
def alert(db: None, sent: Logfire) -> Callable[[str, int], list[tuple[Any, ...]]]:  # noqa: ARG001
    """Run an alert's query from the reference over what was sent, as if it came some hours ago.

    Logfire's SQL follows Postgres's, and this table has the columns of its `records` that the
    queries read.
    """
    queries = re.findall(r"### (.+?)\n.*?```sql\n(.+?)```", OBSERVABILITY.read_text(), re.DOTALL)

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


@pytest.mark.parametrize(
    ("answer", "job", "environment", "hours_ago", "found"),
    [
        pytest.param(lands, "daily", "prod", 25, [], id="a good run"),
        pytest.param(lands, "daily", "prod", 27, [(0,)], id="a good run too long ago"),
        pytest.param(
            refuses_splits, "daily", "prod", 1, [(0,)], id="a failed run that landed a capture"
        ),
        pytest.param(lands, "backfill", "prod", 1, [(0,)], id="a good run of another job"),
        pytest.param(lands, "daily", "dev", 1, [(0,)], id="a good run elsewhere"),
        pytest.param(None, "daily", "prod", 1, [(0,)], id="no record at all"),
    ],
)
def test_the_alert_for_no_good_run_finds_something_unless_the_servers_daily_had_one_in_26_hours(
    provider: Provider,
    settings: Settings,
    alert: Callable[[str, int], list[tuple[Any, ...]]],
    answer: Answer | None,
    job: str,
    environment: str,
    hours_ago: int,
    found: list[tuple[int]],
) -> None:
    settings.LOGFIRE_ENVIRONMENT = environment
    if answer:
        provider(answer)
        capture("--missing", "--job", job)
    assert alert("No good capture run in 26 hours", hours_ago) == found


@pytest.mark.parametrize(
    ("answer", "environment", "found"),
    [
        pytest.param(refuses, "prod", ["bars for 2027-01-08: HTTP 403"], id="failed"),
        pytest.param(refuses, "dev", [], id="failed elsewhere"),
        pytest.param(lands, "prod", [], id="ended well"),
    ],
)
def test_the_alert_for_a_failed_run_finds_the_servers_with_their_message(
    provider: Provider,
    settings: Settings,
    alert: Callable[[str, int], list[tuple[Any, ...]]],
    answer: Answer,
    environment: str,
    found: list[str],
) -> None:
    settings.LOGFIRE_ENVIRONMENT = environment
    provider(answer)
    capture("--missing")
    assert [row[-1] for row in alert("A capture run failed", 0)] == found

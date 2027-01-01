"""What `poros capture` reports to Logfire, read from the requests that would have gone there."""

import io
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from poros.warehouse.management.commands import capture as command
from tests.conftest import KEY, Answer, Logfire, Provider, land_news, land_todays_state
from tests.test_capture_missing import Clock

pytestmark = pytest.mark.usefixtures("archive")

HEADER = "a header of the provider"
WORDS = "the provider's own words"


def lands(request: httpx.Request) -> httpx.Response:
    address = request.url.copy_remove_param("api_token")  # An answer with the key never lands.
    return httpx.Response(200, headers={"x-said": HEADER}, text=f"{WORDS}: {address}")


def refuses(request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, headers={"x-said": HEADER}, text=f"{WORDS}: {request.url}")


def is_unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url}")


@pytest.fixture(autouse=True)
def two_sessions_due(archive: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """Thursday 7 and Friday 8 January 2027 are due for every dataset with a past, today's state
    and the news have landed, and there is a token."""
    land_todays_state(archive, date(2027, 1, 11))
    land_news(archive, date(2027, 1, 11))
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
                **{"symbols": 0, "symbol-changes": 0, "earnings-calendar": 0, "economic-events": 0},
                **{"exchange-details": 0, "news": 0, "id-mapping": 0},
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
        ", 0 of symbols, 0 of symbol-changes, 0 of earnings-calendar, 0 of economic-events"
        ", 0 of exchange-details, 0 of news, 0 of id-mapping\n"
    )
    provider(refuses)
    assert capture("--missing") == "dividends for 2027-01-08: HTTP 403"
    assert sent.bodies() == []
    assert sent.requests == []

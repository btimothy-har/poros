"""`poros capture bars`, run against a stand-in for EODHD that answers invented rows."""

import gzip
import hashlib
import io
import json
import logging
import os
import traceback
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from poros.warehouse.capture import landing
from poros.warehouse.capture.datasets import DATASETS
from tests.conftest import KEY, Answer, Provider

BARS = DATASETS["bars"]
ROWS = b'[{"code": "AAA",  "date": "2027-01-04", "close": 12.3400}]\n'
DIVIDENDS = (
    b'[{"code":"AAA","exchange":"US","date":"2027-01-04","dividend":"0.12000","currency":"USD",'
    b'"unadjustedValue":"0.1200000000","declarationDate":null,"recordDate":null,'
    b'"paymentDate":"2027-01-20","period":null}]'
)


def says(content: bytes, status: int = 200) -> Answer:
    return lambda _request: httpx.Response(status, content=content)


def refuses(request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, text=f"denied: {request.url}")


def is_unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url}")


def capture_bars(session: str = "2027-01-04") -> str:
    output = io.StringIO()
    call_command("capture", "bars", "--session", session, stdout=output)
    return output.getvalue()


def files(archive: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(ROWS, id="rows"),
        pytest.param(b"", id="empty"),
        pytest.param(b"<html>\xff\r\n", id="not JSON"),
    ],
)
def test_an_answer_lands_unchanged_as_one_file_and_one_manifest(
    archive: Path, provider: Provider, content: bytes
) -> None:
    provider(says(content))
    capture_bars()
    response, manifest = sorted(files(archive), reverse=True)
    assert response.parent == manifest.parent == archive / "bars" / "2027-01-04"
    assert manifest.name == response.name.replace(".response.gz", ".manifest.json")
    assert gzip.decompress(response.read_bytes()) == content


def test_the_manifest_says_what_was_asked_when_and_what_arrived(
    archive: Path, provider: Provider
) -> None:
    asked: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        return httpx.Response(200, content=ROWS)

    provider(answer)
    before = datetime.now(UTC)
    capture_bars()
    after = datetime.now(UTC)

    [capture] = landing.captures(archive, BARS)
    manifest: dict[str, Any] = json.loads(capture.manifest.read_bytes())
    requested_at = datetime.fromisoformat(manifest.pop("requested_at"))
    arrived_at = datetime.fromisoformat(manifest.pop("arrived_at"))
    assert before <= requested_at <= arrived_at <= after
    assert arrived_at == capture.arrived_at
    assert manifest == {
        "manifest_version": 1,
        "poros_version": "0.6.0",
        "dataset": "bars",
        "request": {
            "provider": "eodhd",
            "path": "/eod-bulk-last-day/US",
            "params": {"date": "2027-01-04", "fmt": "json"},
        },
        "content_sha256": hashlib.sha256(ROWS).hexdigest(),
        "content_bytes": 59,
    }
    [url] = asked
    assert (url.host, url.path) == ("eodhd.com", "/api/eod-bulk-last-day/US")
    assert dict(url.params) == {"date": "2027-01-04", "fmt": "json", "api_token": KEY}


def test_the_request_goes_to_the_address_in_the_settings(
    archive: Path, provider: Provider, settings: Settings
) -> None:
    asked: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        return httpx.Response(200, content=ROWS)

    settings.EODHD_BASE_URL = "http://stand-in:8000/api"
    provider(answer)
    capture_bars()
    [url] = asked
    assert str(url.copy_with(query=None)) == "http://stand-in:8000/api/eod-bulk-last-day/US"
    assert landing.captures(archive, BARS)


@pytest.mark.parametrize(
    ("dataset", "content"),
    [
        pytest.param("splits", b"[]", id="splits"),
        pytest.param("dividends", DIVIDENDS, id="dividends"),
    ],
)
def test_other_datasets_land_in_a_folder_of_their_own_as_the_same_request_with_a_type(
    archive: Path, provider: Provider, dataset: str, content: bytes
) -> None:
    provider(says(content))
    call_command("capture", dataset, "--session", "2027-01-04", stdout=io.StringIO())
    [capture] = landing.captures(archive, DATASETS[dataset])
    assert capture.manifest.parent == archive / dataset / "2027-01-04"
    assert landing.load(capture) == content
    manifest = json.loads(capture.manifest.read_bytes())
    assert manifest["dataset"] == dataset
    assert manifest["request"] == {
        "provider": "eodhd",
        "path": "/eod-bulk-last-day/US",
        "params": {"date": "2027-01-04", "type": dataset, "fmt": "json"},
    }


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda _file: gzip.compress(b"[]"), id="other content"),
        pytest.param(lambda file: file[:-9], id="cut short"),
        pytest.param(lambda _file: b"[]", id="not compressed"),
    ],
)
def test_a_landed_file_that_was_changed_is_refused(
    archive: Path, provider: Provider, damage: Callable[[bytes], bytes]
) -> None:
    provider(says(ROWS))
    capture_bars()
    [capture] = landing.captures(archive, BARS)
    assert landing.load(capture) == ROWS

    capture.response.write_bytes(damage(capture.response.read_bytes()))
    with pytest.raises(landing.LandingError):
        landing.load(capture)


def test_a_second_fetch_of_a_session_adds_a_pair_and_leaves_the_first(
    archive: Path, provider: Provider
) -> None:
    provider(says(ROWS))
    capture_bars()
    first = files(archive)
    provider(says(b"[]"))
    capture_bars()

    both = files(archive)
    assert len(both) == 4
    assert {path: both[path] for path in first} == first
    assert [landing.load(capture) for capture in landing.captures(archive, BARS)] == [ROWS, b"[]"]


def test_a_name_that_is_taken_is_never_written_over(archive: Path) -> None:
    def land(content: bytes) -> None:
        moment = datetime(2027, 1, 5, 1, 30, tzinfo=UTC)
        landing.land(
            archive,
            BARS,
            moment.date(),
            params={},
            requested_at=moment,
            arrived_at=moment,
            content=content,
        )

    land(ROWS)
    first = files(archive)
    with pytest.raises(FileExistsError):
        land(b"[]")
    assert files(archive) == first


@pytest.mark.parametrize("status", [204, 302, 403, 500])
def test_an_answer_other_than_200_fails_with_its_status_and_lands_nothing(
    archive: Path, provider: Provider, status: int
) -> None:
    provider(says(b"the provider's own words", status))
    with pytest.raises(CommandError) as failure:
        capture_bars()
    # The whole message, so it has no room for the address, the key or the provider's text.
    assert str(failure.value) == f"bars for 2027-01-04: HTTP {status}"
    assert files(archive) == {}


@pytest.mark.parametrize(
    "which",
    [
        pytest.param(["bars", "--session", "2027-01-04"], id="one session"),
        pytest.param(["bars", "--missing"], id="missing"),
    ],
)
@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(says(ROWS), id="success"),
        pytest.param(refuses, id="refused"),
        pytest.param(is_unreachable, id="no connection"),
    ],
)
def test_the_key_reaches_no_file_log_or_error(
    archive: Path,
    provider: Provider,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
    settings: Settings,
    answer: Answer,
    which: list[str],
) -> None:
    settings.CAPTURE_START = datetime.now(UTC).date() - timedelta(days=7)
    caplog.set_level(logging.DEBUG)
    provider(answer)
    output = io.StringIO()
    shown = ""
    try:
        call_command("capture", *which, stdout=output)
        shown = output.getvalue()
    except CommandError as error:
        shown = "".join(traceback.format_exception(error))
        # The errors behind an error are kept with it, also when a traceback leaves them out.
        cause: BaseException | None = error
        while cause:
            shown += repr(cause)
            cause = cause.__context__
    assert "bars for 20" in shown

    landed = b"".join(
        gzip.decompress(content) if path.suffix == ".gz" else content
        for path, content in files(archive).items()
    )
    printed = "".join(capfd.readouterr())
    for text in (shown, caplog.text, printed, landed.decode(), str(list(files(archive)))):
        assert KEY not in text


def test_a_stop_before_the_manifest_leaves_no_capture_and_the_next_run_works(
    archive: Path, provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = os.link

    def stop_at_the_manifest(source: Path, target: Path) -> None:
        if target.name.endswith(".manifest.json"):
            raise KeyboardInterrupt
        link(source, target)

    provider(says(b"[]"))
    with monkeypatch.context() as stopped:
        stopped.setattr(os, "link", stop_at_the_manifest)
        with pytest.raises(KeyboardInterrupt):
            capture_bars()
    assert [path.suffix for path in files(archive)] == [".gz"]
    assert landing.captures(archive, BARS) == []

    provider(says(ROWS))
    capture_bars()
    [capture] = landing.captures(archive, BARS)
    assert landing.load(capture) == ROWS


def test_captures_are_listed_by_arrival_without_opening_a_file(
    archive: Path, provider: Provider
) -> None:
    provider(says(ROWS))
    sessions = ["2027-01-05", "2027-01-04", "2027-01-05"]
    for session in sessions:
        capture_bars(session)
    for path in files(archive):
        path.chmod(0)

    listed = landing.captures(archive, BARS)
    assert [capture.session.isoformat() for capture in listed] == sessions
    assert len({capture.arrived_at for capture in listed}) == 3

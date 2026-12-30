"""What `poros load` reports to Logfire and prints, and the alerts over a daily run's two halves."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, land
from tests.conftest import Alert, Logfire, Provider

MONDAY = date(2027, 1, 4)
ARRIVED = datetime(2027, 1, 6, 1, 30, tzinfo=UTC)
PASSWORD = "invented-password-0123"
BODIES = {
    "bars": '[{"code":"AAA","exchange_short_name":"US","date":"2027-01-04","close":1.5},'
    '{"code":"BBB","exchange_short_name":"US","date":"2027-01-04","close":2.5}]',
    "splits": '[{"code":"AAA","exchange":"US","date":"2027-01-04","split":"2.0/1.0"}]',
    "dividends": "[]",
}


def landed(archive: Path, dataset: str, content: str, session: date = MONDAY) -> Capture:
    return land(
        archive,
        DATASETS[dataset],
        session,
        params={},
        requested_at=ARRIVED,
        arrived_at=ARRIVED,
        content=content.encode(),
    )


@pytest.fixture(autouse=True)
def all_landed(archive: Path, settings: Settings) -> None:
    """One capture of each dataset is there, and a token."""
    for dataset, content in BODIES.items():
        landed(archive, dataset, content)
    settings.LOGFIRE_TOKEN = "invented-token"


def break_clickhouse(settings: Settings, how: str) -> None:
    broken: dict[str, dict[str, Any]] = {
        "unreachable": {"port": 1, "password": PASSWORD},
        "login refused": {"password": PASSWORD},
    }
    settings.CLICKHOUSE = {**settings.CLICKHOUSE, **broken[how]}


def record(sent: Logfire) -> dict[str, Any]:
    """The one record sent, without how long it took and what Logfire adds itself."""
    [found] = sent.records()
    assert found.pop("seconds") >= 0
    return {key: value for key, value in found.items() if not key.startswith(("logfire.", "code."))}


@pytest.mark.usefixtures("clickhouse")
def test_a_load_of_all_datasets_sends_one_record_with_what_it_added(sent: Logfire) -> None:
    call_command("load", "--job", "daily")
    assert record(sent) == {
        "name": "load run",
        "environment": "dev",
        "job": "daily",
        "captures": {"bars": 1, "splits": 1, "dividends": 0},
        "rows": {"bars": 2, "splits": 1, "dividends": 0},
        "result": "ok",
    }


def test_a_capture_that_cannot_be_loaded_is_in_the_record_by_its_file_and_the_rest_is_loaded(
    archive: Path, clickhouse: Client, sent: Logfire
) -> None:
    bad = landed(archive, "bars", '[{"the provider\'s own words": 1}]', date(2027, 1, 5))
    with pytest.raises(CommandError):
        call_command("load")
    found = record(sent)
    assert (found["job"], found["result"]) == ("by hand", "failed")
    assert found["error"] == f"1 captures not loaded: bars/2027-01-05/{bad.response.name}"
    assert found["rows"] == {"bars": 2, "splits": 1, "dividends": 0}
    assert clickhouse.command("SELECT count() FROM bronze_splits") == 1
    assert b"own words" not in b"".join(sent.bodies())


def test_the_record_names_ten_captures_and_counts_the_others(
    archive: Path, clickhouse: Client, sent: Logfire
) -> None:
    for day in range(1, 13):
        landed(archive, "splits", "", date(2027, 2, day))
    with pytest.raises(CommandError):
        call_command("load", "splits")
    error = record(sent)["error"]
    assert error.startswith("12 captures not loaded: splits/2027-02-01/")
    assert error.endswith(".response.gz, and 2 more")
    assert error.count("splits/") == 10
    assert clickhouse.command("SELECT count() FROM bronze_splits") == 1


@pytest.mark.usefixtures("clickhouse")
@pytest.mark.parametrize(
    ("how", "kind"),
    [
        ("unreachable", "(OperationalError)"),
        ("login refused", "(DatabaseError, its code 516)"),
    ],
)
def test_without_clickhouse_the_record_names_each_dataset_and_no_address_or_password_shows(
    settings: Settings,
    sent: Logfire,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    how: str,
    kind: str,
) -> None:
    break_clickhouse(settings, how)
    with pytest.raises(CommandError) as failure:
        call_command("load")
    message = "; ".join(f"{name} not loaded: ClickHouse failed {kind}" for name in BODIES)
    assert str(failure.value) == message
    assert record(sent)["error"] == message

    printed = capfd.readouterr()
    everything = f"{printed.out}{printed.err}{caplog.text}{b''.join(sent.bodies())!r}"
    for secret in (PASSWORD, settings.CLICKHOUSE["host"], "http://", "bronze_"):
        assert secret not in everything


def daily(provider: Provider, settings: Settings, job: str, *, capture: bool, load: bool) -> None:
    """Run both halves as the DAG does, each ending well or failing."""
    provider(lambda _request: httpx.Response(200 if capture else 403, content=b"[]"))
    if not load:
        settings.CLICKHOUSE = {**settings.CLICKHOUSE, "port": 1}
    for command in (["capture", "bars", "--session", "2027-01-04"], ["load"]):
        try:
            call_command(*command, "--job", job)
        except CommandError:
            assert not (capture and load)


@pytest.mark.usefixtures("clickhouse")
@pytest.mark.parametrize(
    ("capture", "load", "job", "environment", "hours_ago", "found"),
    [
        pytest.param(True, True, "daily", "prod", 25, [], id="both good"),
        pytest.param(True, True, "daily", "prod", 27, [(0,)], id="both good too long ago"),
        pytest.param(True, False, "daily", "prod", 1, [(1,)], id="only the load failed"),
        pytest.param(False, True, "daily", "prod", 1, [(1,)], id="only the capture failed"),
        pytest.param(True, True, "backfill", "prod", 1, [(0,)], id="another job"),
        pytest.param(True, True, "daily", "dev", 1, [(0,)], id="elsewhere"),
    ],
)
def test_the_alert_for_no_good_run_is_content_only_with_a_good_capture_and_a_good_load(
    provider: Provider,
    settings: Settings,
    alert: Alert,
    capture: bool,  # noqa: FBT001
    load: bool,  # noqa: FBT001
    job: str,
    environment: str,
    hours_ago: int,
    found: list[tuple[int]],
) -> None:
    settings.LOGFIRE_ENVIRONMENT = environment
    daily(provider, settings, job, capture=capture, load=load)
    assert alert("No good daily run in 26 hours", hours_ago) == found


def test_the_alert_for_no_good_run_finds_something_when_nothing_was_sent(alert: Alert) -> None:
    assert alert("No good daily run in 26 hours", 1) == [(0,)]


@pytest.mark.usefixtures("clickhouse")
@pytest.mark.parametrize(
    ("capture", "load", "environment", "found"),
    [
        pytest.param(True, True, "prod", [], id="both good"),
        pytest.param(False, True, "prod", ["capture run"], id="only the capture failed"),
        pytest.param(True, False, "prod", ["load run"], id="only the load failed"),
        pytest.param(False, False, "dev", [], id="failed elsewhere"),
    ],
)
def test_the_alert_for_a_failed_run_finds_the_servers_half_that_failed(
    provider: Provider,
    settings: Settings,
    alert: Alert,
    capture: bool,  # noqa: FBT001
    load: bool,  # noqa: FBT001
    environment: str,
    found: list[str],
) -> None:
    settings.LOGFIRE_ENVIRONMENT = environment
    daily(provider, settings, "daily", capture=capture, load=load)
    rows = alert("A run failed", 0)
    assert [row[2] for row in rows] == found
    assert all("HTTP 403" in row[-1] or "ClickHouse failed" in row[-1] for row in rows)

"""What `poros load` reports to Logfire and prints, and the alerts over a daily run's parts and the
builds of the models."""

import shutil
from collections.abc import Callable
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
from tests.conftest import EODHD_RAW, Alert, Logfire, Provider
from tests.test_dbt import PROJECT, reported_build
from tests.test_identity_command import land_mapping, land_symbols

MONDAY = date(2027, 1, 4)
ARRIVED = datetime(2027, 1, 6, 1, 30, tzinfo=UTC)
PASSWORD = "invented-password-0123"

type Build = Callable[..., int]
BODIES = {
    "bars": '[{"code":"AAA","exchange_short_name":"US","date":"2027-01-04","close":1.5},'
    '{"code":"BBB","exchange_short_name":"US","date":"2027-01-04","close":2.5}]',
    "splits": '[{"code":"AAA","exchange":"US","date":"2027-01-04","split":"2.0/1.0"}]',
    "dividends": "[]",
}
# The datasets of which `all_landed` lands nothing.
NONE = {
    "symbols": 0,
    "symbol-changes": 0,
    "news": 0,
    "earnings-calendar": 0,
    "economic-events": 0,
    "exchange-details": 0,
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
        "captures": {"bars": 1, "splits": 1, "dividends": 0, **NONE},
        "rows": {"bars": 2, "splits": 1, "dividends": 0, **NONE},
        "untyped": {"bars": 0, "splits": 0, "dividends": 0, **NONE},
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
    assert found["rows"] == {"bars": 2, "splits": 1, "dividends": 0, **NONE}
    assert clickhouse.command(f"SELECT count() FROM {EODHD_RAW}.splits") == 1
    assert b"own words" not in b"".join(sent.bodies())


def test_the_record_counts_the_values_that_were_not_typed_and_the_run_ends_well(
    archive: Path, clickhouse: Client, sent: Logfire
) -> None:
    row = '{"code":"AAA","exchange":"US","date":"2027-01-04","dividend":"1","unadjustedValue":"1"'
    odd = [
        f'{row},"currency":null}}',
        f'{row},"currency":"USD","declarationDate":"1969-12-31"}}',
        f'{row},"currency":"USD","recordDate":"1899-12-31"}}',
    ]
    landed(archive, "dividends", f"[{','.join(odd)}]", date(2027, 1, 5))
    call_command("load")
    found = record(sent)
    assert (found["result"], found["rows"]["dividends"]) == ("ok", 3)
    assert found["untyped"] == {"bars": 0, "splits": 0, "dividends": 3, **NONE}
    assert clickhouse.command(f"SELECT count() FROM {EODHD_RAW}.dividends") == 3
    assert b"1969" not in b"".join(sent.bodies())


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
    assert clickhouse.command(f"SELECT count() FROM {EODHD_RAW}.splits") == 1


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
    message = "; ".join(f"{name} not loaded: ClickHouse failed {kind}" for name in [*BODIES, *NONE])
    assert str(failure.value) == message
    assert record(sent)["error"] == message

    printed = capfd.readouterr()
    everything = f"{printed.out}{printed.err}{caplog.text}{b''.join(sent.bodies())!r}"
    for secret in (PASSWORD, settings.CLICKHOUSE["host"], "http://", "eodhd_raw"):
        assert secret not in everything


@pytest.fixture
def build(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, settings: Settings) -> Build:
    """Build a model as its DAG does. `settings` may have another address by then."""
    return lambda *which: reported_build(monkeypatch, tmp_path, settings, *which)


def daily(
    provider: Provider,
    settings: Settings,
    build: Build,
    job: str,
    *failing: str,
    built: bool = True,
) -> None:
    """Run the seven commands of `daily`, and the builds as the models' DAGs do, of which the
    `failing` ones cannot end well. A failing "build" is that of the prices alone, and "gaps" that
    of the gaps. Without `built`, no build starts."""
    provider(lambda _request: httpx.Response(403 if "capture" in failing else 200, content=b"[]"))
    if "observe" in failing:  # The register's files lack the first.
        (settings.ARCHIVE_DIR / "identity").mkdir()
        (settings.ARCHIVE_DIR / "identity" / "000000002.change.json").touch()
    at = datetime.now(UTC)
    land_symbols(settings.ARCHIVE_DIR, at)
    if "admit" not in failing:
        land_mapping(settings.ARCHIVE_DIR, at, ("AAA", "FIGI-A"))
    commands = {
        "capture": ["capture", "bars", "--session", "2027-01-04"],
        "observe": ["identity", "observe"],
        "admit": ["identity", "admit", "--all"],
        "copy": ["universe", "copy"],
        "load": ["load", "bars", "splits", "dividends"],
        "load_symbols": ["load", "symbols"],
        "load_news": ["load", "symbol-changes", "earnings-calendar", "economic-events", "news"],
        "load_calendar": ["load", "exchange-details"],
    }
    clickhouse = settings.CLICKHOUSE
    for name, command in commands.items():
        port = 1 if name in failing else clickhouse["port"]
        settings.CLICKHOUSE = {**clickhouse, "port": port}
        try:
            own = {"load_news": "daily-news", "load_calendar": "daily-calendar"}
            call_command(*command, "--job", own.get(name, job))
        except CommandError:
            assert name in failing
        if name == "observe":  # Somebody has put the files right.
            (settings.ARCHIVE_DIR / "identity" / "000000002.change.json").unlink(missing_ok=True)
    models = (
        "daily_prices",
        "securities",
        "news",
        "earnings_reports",
        "trading_days",
        "economic_releases",
        "price_gaps",
    )
    for model in models if built else ():
        fails = ("build" in failing and model == "daily_prices") or (
            "gaps" in failing and model == "price_gaps"
        )
        if "build" in failing and model == "price_gaps":
            continue  # Its DAG starts only once the prices are built.
        settings.CLICKHOUSE = {**clickhouse, "port": 1 if fails else clickhouse["port"]}
        assert (build(model) != 0) == fails


@pytest.mark.usefixtures("clickhouse", "db")
@pytest.mark.parametrize(
    ("failing", "job", "environment", "hours_ago", "found"),
    [
        pytest.param([], "daily", "prod", 25, [], id="all good"),
        pytest.param([], "daily", "prod", 27, [(0, 0, None)], id="all good too long ago"),
        pytest.param(["capture"], "daily", "prod", 1, [(5, 6, 6)], id="only the capture failed"),
        pytest.param(["observe"], "daily", "prod", 1, [(5, 6, 6)], id="only the observe failed"),
        pytest.param(["admit"], "daily", "prod", 1, [(5, 6, 6)], id="only the admission failed"),
        pytest.param(["copy"], "daily", "prod", 1, [(5, 6, 6)], id="only the copy failed"),
        pytest.param(["load"], "daily", "prod", 1, [(5, 6, 6)], id="only the load failed"),
        pytest.param(
            ["load_symbols"], "daily", "prod", 1, [(5, 6, 6)], id="only the lists' load failed"
        ),
        pytest.param(["load_news"], "daily", "prod", 1, [], id="only the news' load failed"),
        pytest.param(["load_calendar"], "daily", "prod", 1, [], id="only the calendar's failed"),
        pytest.param(["build"], "daily", "prod", 1, [(6, 5, 6)], id="only one build failed"),
        pytest.param(["gaps"], "daily", "prod", 1, [], id="only the gaps' build failed"),
        pytest.param([], "backfill", "prod", 1, [(0, 6, 6)], id="another job"),
        pytest.param([], "daily", "dev", 1, [(0, 0, None)], id="elsewhere"),
    ],
)
def test_the_alert_for_no_good_run_is_content_only_with_a_good_one_of_each_part(
    provider: Provider,
    settings: Settings,
    build: Build,
    alert: Alert,
    failing: list[str],
    job: str,
    environment: str,
    hours_ago: int,
    found: list[tuple[int | None, ...]],
) -> None:
    settings.LOGFIRE_ENVIRONMENT = environment
    daily(provider, settings, build, job, *failing)
    assert alert("No good daily run in 26 hours", hours_ago) == found


@pytest.mark.usefixtures("clickhouse", "db")
def test_the_alert_for_no_good_run_finds_something_when_no_build_was_sent(
    provider: Provider, settings: Settings, build: Build, alert: Alert
) -> None:
    settings.LOGFIRE_ENVIRONMENT = "prod"
    daily(provider, settings, build, "daily", built=False)
    assert alert("No good daily run in 26 hours", 1) == [(6, 0, None)]


def test_the_alert_for_no_good_run_finds_something_when_nothing_was_sent(alert: Alert) -> None:
    assert alert("No good daily run in 26 hours", 1) == [(0, 0, None)]


@pytest.mark.usefixtures("clickhouse", "db")
@pytest.mark.parametrize(
    ("built", "found"),
    [
        pytest.param([], [(6, 6, 7)], id="its DAG never ran"),
        pytest.param(["added"], [], id="both were built"),
    ],
)
def test_a_model_that_was_added_is_missed_until_it_was_built_by_the_same_query(
    provider: Provider,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    build: Build,
    alert: Alert,
    built: list[str],
    found: list[tuple[int, ...]],
) -> None:
    project = tmp_path / "project"
    shutil.copytree(PROJECT, project, ignore=shutil.ignore_patterns(".venv", "target", "logs"))
    (project / "models" / "added.sql").write_text("SELECT 1 AS one")
    settings.LOGFIRE_ENVIRONMENT = "prod"
    daily(provider, settings, build, "daily", built=False)
    models = [
        "daily_prices",
        "securities",
        "news",
        "earnings_reports",
        "trading_days",
        "economic_releases",
        "price_gaps",
    ]
    for model in [*models, *built]:
        assert reported_build(monkeypatch, tmp_path, settings, model, project) == 0
    assert alert("No good daily run in 26 hours", 1) == found


@pytest.mark.usefixtures("clickhouse", "db")
@pytest.mark.parametrize(
    ("failing", "environment", "found"),
    [
        pytest.param([], "prod", {}, id="all good"),
        pytest.param(["capture"], "prod", {"capture run": "HTTP 403"}, id="the capture"),
        pytest.param(["observe"], "prod", {"observe run": "lacks 000000001"}, id="the observe"),
        pytest.param(["admit"], "prod", {"admit run": "no ID mapping"}, id="the admission"),
        pytest.param(["copy"], "prod", {"copy run": "ClickHouse failed"}, id="the copy"),
        pytest.param(["load"], "prod", {"load run": "ClickHouse failed"}, id="the load"),
        pytest.param(
            ["load_symbols"], "prod", {"load run": "symbols not loaded"}, id="the lists' load"
        ),
        pytest.param(["load_news"], "prod", {"load run": "news not loaded"}, id="the news' load"),
        pytest.param(
            ["load_calendar"],
            "prod",
            {"load run": "exchange-details not loaded"},
            id="the calendar's load",
        ),
        pytest.param(
            ["build"], "prod", {"build run": "daily_prices: dbt build ended with 1"}, id="the build"
        ),
        pytest.param(
            ["capture", "observe", "admit", "copy", "load", "build"], "dev", {}, id="elsewhere"
        ),
    ],
)
def test_the_alert_for_a_failed_run_finds_the_servers_part_that_failed(
    provider: Provider,
    settings: Settings,
    build: Build,
    alert: Alert,
    failing: list[str],
    environment: str,
    found: dict[str, str],
) -> None:
    settings.LOGFIRE_ENVIRONMENT = environment
    daily(provider, settings, build, "daily", *failing)
    rows = alert("A run failed", 0)
    assert [row[2] for row in rows] == list(found)
    assert all(found[name] in f"{model}: {error}" for _, _, name, _, model, error in rows)

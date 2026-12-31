"""What the DAG `daily` hands to its containers. Airflow is not installed here, so stand-ins keep
what the files in `airflow/dags` pass to it."""

import importlib
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import pytest

DAGS = Path(__file__).parents[2] / "airflow" / "dags"
SECRETS = {
    "EODHD_API_KEY": "the-key",
    "POROS_DATABASE_URL": "the-database",
    "POROS_CLICKHOUSE_URL": "the-clickhouse",
    "LOGFIRE_TOKEN": "the-token",
    "AIRFLOW__API__SECRET_KEY": "airflows-own",
}
SETTINGS = {
    "LOGFIRE_ENVIRONMENT": "prod",
    "POROS_ROOT": "/root-folder",
    "POROS_IMAGE": "the-poros-image",
    "POROS_DBT_IMAGE": "the-dbt-image",
}


class Task:
    """Stands in for an operator, and keeps its options and the tasks before it."""

    def __init__(self, **options: Any) -> None:
        self.options = options
        self.after: list[str] = []

    def __rshift__(self, other: "Task") -> "Task":
        other.after.append(self.options["task_id"])
        return other

    def __rrshift__(self, others: list["Task"]) -> "Task":
        for other in others:
            other >> self
        return self


@pytest.fixture
def daily(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    for name, value in (SECRETS | SETTINGS).items():
        monkeypatch.setenv(name, value)
    for name in (
        "airflow.sdk",
        "airflow.timetables.trigger",
        "airflow.providers.standard.operators.empty",
        "airflow.providers.docker.operators.docker",
        "docker",
        "docker.errors",
        "docker.types",
    ):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    sys.modules["airflow.providers.docker.operators.docker"].DockerOperator = Task  # type: ignore[attr-defined]
    sys.modules["airflow.providers.standard.operators.empty"].EmptyOperator = Task  # type: ignore[attr-defined]
    monkeypatch.syspath_prepend(DAGS)
    for name in ("poros_operator", "daily"):  # Loaded anew, and forgotten after the test.
        monkeypatch.setitem(sys.modules, name, MagicMock())
        del sys.modules[name]
    return importlib.import_module("daily")


def test_the_build_gets_clickhouses_address_and_logfires_settings_and_no_other_value(
    daily: ModuleType,
) -> None:
    options = daily.build.options
    assert options["image"] == "the-dbt-image"
    assert options["private_environment"] == {
        "POROS_CLICKHOUSE_URL": "the-clickhouse",
        "LOGFIRE_TOKEN": "the-token",
        "LOGFIRE_ENVIRONMENT": "prod",
    }
    # Airflow keeps and shows this one, so no secret may be in it.
    assert options["environment"] == {"DO_NOT_TRACK": "1"}
    assert options["mounts"] == []


def test_the_build_comes_after_the_load_also_a_failed_one_and_the_run_is_judged_by_it_too(
    daily: ModuleType,
) -> None:
    assert daily.build.after == ["load"]
    assert daily.build.options["trigger_rule"] == "all_done"
    assert daily.all_ended_well.after == ["capture", "observe", "copy", "load", "build"]
    assert "trigger_rule" not in daily.all_ended_well.options

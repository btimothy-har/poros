"""What `daily` and the models' DAGs hand to their containers, and what a model's DAG listens to.
Airflow is not installed here, so stand-ins keep what the files in `airflow/dags` pass to it."""

import importlib
import json
import re
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from django.conf import settings

from tests.test_dbt import PROJECT, dbt

DAGS = Path(__file__).parents[2] / "airflow" / "dags"
SECRETS = {
    "EODHD_API_KEY": "the-key",
    "POROS_DATABASE_URL": "the-database",
    "POROS_CLICKHOUSE_URL": "the-clickhouse",
    "LOGFIRE_TOKEN": "the-token",
    "POROS_API_TOKEN": "the-engines-token",
    "POROS_ENGINE_CLICKHOUSE_URL": "the-engines-clickhouse",
    "AIRFLOW__API__SECRET_KEY": "airflows-own",
}
SETTINGS = {
    "LOGFIRE_ENVIRONMENT": "prod",
    "POROS_ROOT": "/root-folder",
    "POROS_IMAGE": "the-poros-image",
    "POROS_DBT_IMAGE": "the-dbt-image",
    "POROS_TRADE_IMAGE": "the-engines-image",
    "POROS_API_URL": "the-api",
}
# What the prices' load brings, and all of it makes the table of prices.
PRICES = ["eodhd_raw.daily_prices", "eodhd_raw.splits", "eodhd_raw.dividends"]


class Dag:
    """Stands in for a DAG, and keeps its options and its tasks."""

    current: "Dag"

    def __init__(self, dag_id: str, **options: Any) -> None:
        self.dag_id = dag_id
        self.options = options
        self.tasks: dict[str, Task] = {}

    def __enter__(self) -> None:
        Dag.current = self
        ALL.append(self)

    def __exit__(self, *_error: object) -> None:
        pass


class Task:
    """Stands in for an operator, and keeps its options and the tasks before it."""

    def __init__(self, **options: Any) -> None:
        self.options = options
        self.after: list[str] = []
        Dag.current.tasks[options["task_id"]] = self

    def __rshift__(self, other: "Task") -> "Task":
        other.after.append(self.options["task_id"])
        return other

    def __rrshift__(self, others: list["Task"]) -> "Task":
        for other in others:
            other >> self
        return self


ALL: list[Dag] = []


@pytest.fixture
def dags(monkeypatch: pytest.MonkeyPatch) -> dict[str, Dag]:
    """The DAGs of `daily.py`, `models.py` and `engine.py` by name. A signal is only its
    name here."""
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
    sys.modules["airflow.sdk"].DAG = Dag  # type: ignore[attr-defined]
    sys.modules["airflow.sdk"].Asset = str  # type: ignore[attr-defined]
    sys.modules["airflow.providers.docker.operators.docker"].DockerOperator = Task  # type: ignore[attr-defined]
    sys.modules["airflow.providers.standard.operators.empty"].EmptyOperator = Task  # type: ignore[attr-defined]
    monkeypatch.syspath_prepend(DAGS)
    names = ("poros_operator", "daily", "models", "engine")
    for name in names:  # Loaded anew, and forgotten after the test.
        monkeypatch.setitem(sys.modules, name, MagicMock())
        del sys.modules[name]
    ALL.clear()
    for name in names:
        importlib.import_module(name)
    return {dag.dag_id: dag for dag in ALL}


def signals(dag: Dag) -> list[str]:
    """What the DAG's tasks give."""
    return [name for task in dag.tasks.values() for name in task.options.get("outlets", [])]


def test_daily_ends_with_the_loads_which_give_their_signals_and_is_judged_by_its_eight_steps(
    dags: dict[str, Dag],
) -> None:
    daily = dags["daily"]
    steps = ["capture", "observe", "admit", "copy", "load", "load_symbols", "load_news"]
    assert list(daily.tasks) == [
        *steps,
        "news_done",
        "load_calendar",
        "calendar_done",
        "all_ended_well",
    ]
    steps.append("load_calendar")
    assert daily.tasks["load"].after == ["copy"]
    assert daily.tasks["load_symbols"].after == ["load"]
    assert signals(daily) == [
        *PRICES,
        "eodhd_raw.symbols",
        "eodhd_raw.news",
        "eodhd_raw.symbol_changes",
        "eodhd_raw.earnings_calendar",
        "eodhd_raw.economic_events",
        "eodhd_raw.exchange_holidays",
        "eodhd_raw.exchange_early_closes",
    ]
    assert daily.tasks["all_ended_well"].after == steps
    assert "trigger_rule" not in daily.tasks["all_ended_well"].options


def test_a_symbol_list_that_is_refused_holds_back_no_price(dags: dict[str, Dag]) -> None:
    """The prices' load does not read the lists, and gives the prices' signal by itself."""
    load, symbols = (dags["daily"].tasks[name].options for name in ("load", "load_symbols"))
    assert load["command"] == ["load", "bars", "splits", "dividends", "--job", "daily"]
    assert load["outlets"] == PRICES
    assert symbols["command"] == ["load", "symbols", "--job", "daily"]
    assert symbols["outlets"] == ["eodhd_raw.symbols"]
    assert symbols["trigger_rule"] == "all_done"
    assert dags["market_data.securities"].options["schedule"] == ["eodhd_raw.symbols"]
    # The news model waits for the news, for the guards of its older articles, and for the prices.
    assert set(dags["market_data.news"].options["schedule"]) == {
        "eodhd_raw.news",
        "eodhd_raw.symbol_changes",
        "eodhd_raw.daily_prices",
    }
    assert dags["market_data.daily_prices"].options["schedule"] == PRICES
    assert dags["market_data.earnings_reports"].options["schedule"] == [
        "eodhd_raw.earnings_calendar"
    ]
    releases = dags["market_data.economic_releases"].options["schedule"]
    assert releases == ["eodhd_raw.economic_events"]


def test_news_that_is_refused_holds_back_nothing_and_its_model_is_still_built(
    dags: dict[str, Dag],
) -> None:
    daily = dags["daily"]
    news, done = daily.tasks["load_news"], daily.tasks["news_done"]
    # No other load reads news, and no signal of the others waits for this one.
    assert news.after == ["load_symbols"]
    assert news.options["trigger_rule"] == "all_done"
    loaded = ["symbol-changes", "earnings-calendar", "economic-events", "news"]
    assert news.options["command"] == ["load", *loaded, "--job", "daily-news"]
    assert "outlets" not in news.options
    assert done.after == ["load_news"]
    assert done.options["trigger_rule"] == "all_done"  # Also when the load failed.


def test_a_calendar_that_is_refused_holds_back_no_price_and_its_signals_still_come(
    dags: dict[str, Dag],
) -> None:
    daily = dags["daily"]
    calendar, done = daily.tasks["load_calendar"], daily.tasks["calendar_done"]
    # It comes after every other load, and no other load reads the calendar.
    assert calendar.after == ["news_done"]
    assert calendar.options["trigger_rule"] == "all_done"
    assert calendar.options["command"] == ["load", "exchange-details", "--job", "daily-calendar"]
    assert "outlets" not in calendar.options
    assert done.after == ["load_calendar"]
    assert done.options["trigger_rule"] == "all_done"  # Also when the load failed.


def test_the_daily_admission_has_a_ceiling_and_gets_the_database_and_nothing_else(
    dags: dict[str, Dag],
) -> None:
    daily = dags["daily"]
    admit = daily.tasks["admit"]
    assert admit.after == ["observe"]
    assert daily.tasks["copy"].after == ["admit"]
    command = ["identity", "admit", "--all", "--at-most", "100", "--job", "daily"]
    assert admit.options["command"] == command
    assert admit.options["trigger_rule"] == "all_done"  # Or a failed one would stop the load.
    assert admit.options["private_environment"] == {
        "POROS_DATABASE_URL": "the-database",
        "LOGFIRE_TOKEN": "the-token",
        "LOGFIRE_ENVIRONMENT": "prod",
    }
    assert admit.options["environment"] == {}


def test_a_models_dag_builds_that_model_alone_and_gives_a_signal_of_its_tables_name(
    dags: dict[str, Dag],
) -> None:
    dag = dags["market_data.daily_prices"]
    assert dag.options["max_active_runs"] == 1
    # One that came up switched off would lose the first signal.
    assert dag.options["is_paused_upon_creation"] is False
    [build] = dag.tasks.values()
    assert build.options["entrypoint"] == ["python", "/opt/reported_build.py"]
    assert build.options["command"] == ["daily_prices", "market_data.daily_prices"]
    assert build.options["container_name"] == "poros-build-daily_prices"
    assert build.options["outlets"] == ["market_data.daily_prices"]


def test_a_build_gets_clickhouses_address_and_logfires_settings_and_no_other_value(
    dags: dict[str, Dag],
) -> None:
    options = dags["market_data.daily_prices"].tasks["build"].options
    assert options["image"] == "the-dbt-image"
    assert options["private_environment"] == {
        "POROS_CLICKHOUSE_URL": "the-clickhouse",
        "LOGFIRE_TOKEN": "the-token",
        "LOGFIRE_ENVIRONMENT": "prod",
    }
    # Airflow keeps and shows this one, so no secret may be in it.
    assert options["environment"] == {"DO_NOT_TRACK": "1"}
    assert options["mounts"] == []


def test_the_engine_gets_the_api_and_its_own_clickhouse_user_and_nothing_of_postgres(
    dags: dict[str, Dag],
) -> None:
    options = dags["engine"].tasks["engine"].options
    assert options["image"] == "the-engines-image"
    assert options["private_environment"] == {
        "POROS_API_URL": "the-api",
        "POROS_API_TOKEN": "the-engines-token",
        "POROS_ENGINE_CLICKHOUSE_URL": "the-engines-clickhouse",
    }
    assert options["environment"] == {}
    assert options["mounts"] == []


def test_the_engine_starts_only_when_somebody_starts_it(dags: dict[str, Dag]) -> None:
    assert dags["engine"].options["schedule"] is None


def test_a_build_that_is_tried_again_starts_after_clickhouse_has_ended_its_last_query(
    dags: dict[str, Dag],
) -> None:
    [query_limit] = re.findall(r"max_execution_time: (\d+)", (PROJECT / "profiles.yml").read_text())
    dag = dags["market_data.daily_prices"]
    a_query = timedelta(seconds=int(query_limit))
    assert dag.options["default_args"]["retry_delay"] > a_query
    assert dag.tasks["build"].options["execution_timeout"] > a_query


def test_each_model_has_a_dag_that_listens_to_what_the_model_reads(
    dags: dict[str, Dag], tmp_path: Path
) -> None:
    read = dbt("parse", tmp_path)
    assert read.returncode == 0, read.stdout + read.stderr
    manifest = json.loads((tmp_path / "target" / "manifest.json").read_text())
    tables = {
        name: f"{node['schema'].removeprefix(f'{settings.TEST_DATABASE}_')}.{node['name']}"
        for name, node in (manifest["nodes"] | manifest["sources"]).items()
    }
    reads = {
        tables[name]: {tables[parent] for parent in node["depends_on"]["nodes"]}
        for name, node in manifest["nodes"].items()
        if node["resource_type"] == "model"
    }
    # A model's build runs its checks, so it waits for what they read besides the model itself.
    for node in manifest["nodes"].values():
        if node["resource_type"] == "test":
            checked = [name for name in node["depends_on"]["nodes"] if tables.get(name) in reads]
            for name in checked:
                reads[tables[name]] |= {
                    tables[parent] for parent in node["depends_on"]["nodes"] if parent != name
                }
    del dags["daily"], dags["engine"]
    # `daily` fills `reference` just before the raw prices, and it has no signal of its own.
    assert {name: set(dag.options["schedule"]) for name, dag in dags.items()} == {
        table: {parent for parent in parents if not parent.startswith("reference.")}
        for table, parents in reads.items()
    }


def test_somebody_gives_each_signal_that_a_models_dag_listens_to(dags: dict[str, Dag]) -> None:
    given = {name for dag in dags.values() for name in signals(dag)}
    del dags["daily"], dags["engine"]
    listened = {name for dag in dags.values() for name in dag.options["schedule"]}
    assert listened <= given

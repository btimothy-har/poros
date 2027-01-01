"""The DAGs of the models: one for each model in `dbt/models`, named for its table. It builds the
model and runs the model's checks, and nothing else.

It starts when each signal that it listens to has come since its last run, and by hand. A signal is
an Airflow asset, and has the name of the table that was updated. Whoever updates a table gives it,
and does not know who listens. A model's DAG gives one for its own table when its build passed.

**A DAG that is switched off loses the signals of that time,** also once it is on again. Start it by
hand then.

The list is written here because Airflow's image has no dbt. `core/tests/test_dags.py` holds it
against dbt's own graph, so a new model fails `make check` until it is in it.
"""

from datetime import timedelta

from airflow.sdk import DAG, Asset
from poros_operator import BuildOperator

# Each model's table, and the signals that its DAG listens to: every table that the model or one of
# its checks reads, but for those in `reference`. They have no signal, because `daily` fills them
# just before the load, which gives the others. A model that reads nothing else would need one.
MODELS = {
    # The adjusted close is made from the splits and dividends. One load gives all three signals.
    "market_data.daily_prices": [
        "eodhd_raw.daily_prices",
        "eodhd_raw.splits",
        "eodhd_raw.dividends",
    ],
    "market_data.securities": ["eodhd_raw.symbols"],
    "market_data.news": [
        "eodhd_raw.news",
        "eodhd_raw.symbol_changes",
        "eodhd_raw.daily_prices",
    ],
    # The prices are read by a check alone, which holds the calendar against SPY's.
    "market_data.trading_days": [
        "eodhd_raw.exchange_holidays",
        "eodhd_raw.exchange_early_closes",
        "eodhd_raw.daily_prices",
    ],
    "market_data.price_gaps": ["market_data.daily_prices", "market_data.trading_days"],
    "market_data.earnings_reports": ["eodhd_raw.earnings_calendar"],
    "market_data.economic_releases": ["eodhd_raw.economic_events"],
}

# For one try, a model and its checks together. The first model took seconds on a Mac, and nothing
# was measured on the server. ClickHouse ends each query sooner, after `max_execution_time` in
# dbt/profiles.yml, which is 10 minutes. Change these three together.
BUILD_LIMIT = timedelta(minutes=30)
# Longer than those 10 minutes: ClickHouse goes on with a query whose build was stopped, and a build
# that started beside it could add the same rows again.
BUILD_RETRY_DELAY = timedelta(minutes=11)

for table, signals in MODELS.items():
    model = table.split(".")[1]
    with DAG(
        table,
        schedule=[Asset(signal) for signal in signals],
        # A signal that comes during a run waits for its end.
        max_active_runs=1,
        # Otherwise it would lose the first signal, and this has to run unattended.
        is_paused_upon_creation=False,
        default_args={"retries": 2, "retry_delay": BUILD_RETRY_DELAY},
    ):
        BuildOperator(
            task_id="build",
            # The deploy looks for containers whose names begin like this.
            container_name=f"poros-build-{model}",
            model=model,
            job=table,
            execution_timeout=BUILD_LIMIT,
            outlets=[Asset(table)],
        )

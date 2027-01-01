"""The scheduled DAG. It captures what is missing of the last sessions and of the last days' news,
today's news so far, and today's state of the datasets that have no past, follows the admitted
securities through each new ID mapping, admits the shares that are new, copies them and the
universes to ClickHouse, and loads every landed capture that ClickHouse does not hold.

It ends there. Each load that ended well gives a signal, and it is not said here who listens to it.
"""

from datetime import timedelta

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import DAG, Asset
from airflow.timetables.trigger import CronTriggerTimetable
from poros_operator import (
    LAST_DAYS,
    TO_ADMIT,
    TO_CAPTURE,
    TO_COPY,
    TO_LOAD,
    TO_OBSERVE,
    PorosOperator,
)

# The daily run's schedule and limits. The server has no setting for them, so changing one takes a
# new version.
SCHEDULE = CronTriggerTimetable("0 8 * * *", timezone="America/New_York")
# In one run. Prices take 30 at most, three datasets for each of the last weekdays, at 100 of
# EODHD's call units each. News takes 5 units a request: today so far and yesterday take 2 to 4
# requests, and a first start, with 10 days, about 20. The others cost about 1 unit each: the symbol
# list, the symbol changes, the earnings calendar, the economic events, which take 2 requests at
# most, the exchange details, and the ID mapping, which had 111 pages in December 2026. That is
# about 169 at a first start. The mapping has room for 154 pages even when today's news takes the
# 10 that it can take at most. Past news comes after it, and what does not fit waits for the next
# run.
MAX_REQUESTS = "200"
# For one try. A mapping takes under a second, but another program's lock on the register can hold
# it up without end, and the load waits for it.
OBSERVE_LIMIT = timedelta(minutes=10)
# The same lock can hold up an admission.
ADMIT_LIMIT = timedelta(minutes=10)
# In one run. A day has a few new shares, and a month without a run some dozens. An ID is for good,
# so more than that waits for somebody to look, and so does the first admission of the market.
ADMIT_AT_MOST = "100"
# For one try too. A copy takes seconds, but a store that does not answer can hold it up.
COPY_LIMIT = timedelta(minutes=10)

with DAG(
    "daily",
    schedule=SCHEDULE,
    # `--missing` finds what missed days left out, so one run makes up for all of them. Airflow
    # still starts the newest run that was missed. When the stack first comes up, it does so only
    # within a tenth of a day after the capture time. Today's state of a missed day stays missing.
    catchup=False,
    max_active_runs=1,
    # Airflow holds a new DAG back until somebody switches it on, and this has to run unattended.
    is_paused_upon_creation=False,
    # A retry asks only for what has not landed, observes, admits and loads only what is new, and
    # copies all again, which is small. The most that a retry spends again at the provider is the
    # whole ID mapping.
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
):
    capture = PorosOperator(
        task_id="capture",
        container_name="poros-capture",
        command=["capture", "--missing", "--last", LAST_DAYS, "--job", "daily"],
        passed_on=TO_CAPTURE,
        limits={"POROS_CAPTURE_MAX_REQUESTS": MAX_REQUESTS},
    )
    # Also when the capture failed, since the mapping can have landed all the same. It comes before
    # the load, which can take an hour, so that a flag is seen early.
    observe = PorosOperator(
        task_id="observe",
        container_name="poros-observe",
        command=["identity", "observe", "--job", "daily"],
        passed_on=TO_OBSERVE,
        trigger_rule="all_done",
        execution_timeout=OBSERVE_LIMIT,
    )
    # Also when the observe failed: the command itself refuses while a mapping before the newest is
    # not observed. It comes after it, so that a code whose old company has just left it is free.
    admit = PorosOperator(
        task_id="admit",
        container_name="poros-admit",
        command=["identity", "admit", "--all", "--at-most", ADMIT_AT_MOST, "--job", "daily"],
        passed_on=TO_ADMIT,
        trigger_rule="all_done",
        execution_timeout=ADMIT_LIMIT,
    )
    # Also when one of the two failed: then it copies the register as it stands. It comes before the
    # load for the same reason, and is the only task that needs both stores.
    copy = PorosOperator(
        task_id="copy",
        container_name="poros-copy",
        command=["universe", "copy", "--job", "daily"],
        passed_on=TO_COPY,
        archive=False,  # It reads the two stores alone.
        trigger_rule="all_done",
        execution_timeout=COPY_LIMIT,
    )
    # It loads what is there, also when a task before it failed. It has no time limit, because the
    # first load of the whole history takes long, and one that is stopped is only carried on later.
    load = PorosOperator(
        task_id="load",
        container_name="poros-load",
        command=["load", "bars", "splits", "dividends", "--job", "daily"],
        passed_on=TO_LOAD,
        trigger_rule="all_done",
        # The signals that the three tables are up to date, also when there was nothing new to load.
        # Airflow gives them only when the task ended well. The tables that `copy` fills have none
        # of their own: these come after them.
        outlets=[
            Asset("eodhd_raw.daily_prices"),
            Asset("eodhd_raw.splits"),
            Asset("eodhd_raw.dividends"),
        ],
    )
    # The symbol lists have a load of their own, so that one that is refused holds back no price.
    load_symbols = PorosOperator(
        task_id="load_symbols",
        container_name="poros-load-symbols",
        command=["load", "symbols", "--job", "daily"],
        passed_on=TO_LOAD,
        trigger_rule="all_done",
        outlets=[Asset("eodhd_raw.symbols")],
    )
    # The news, the symbol changes that the news model reads, the earnings calendar and the economic
    # events have a load of their own too, so that one that is refused holds back no price. Its job
    # is its own: the alert for a day without a good run counts the loads of `daily`, so this one
    # can neither fail it nor stand in for one of them. When it fails, the alert for a failed run
    # says so.
    load_news = PorosOperator(
        task_id="load_news",
        container_name="poros-load-news",
        command=[
            "load",
            "symbol-changes",
            "earnings-calendar",
            "economic-events",
            "news",
            "--job",
            "daily-news",
        ],
        passed_on=TO_LOAD,
        trigger_rule="all_done",
    )
    # The signals of the four tables, also when the load failed: a refused capture is left out, and
    # the others are in the tables, so the models are built from them. It does nothing else.
    news_done = EmptyOperator(
        task_id="news_done",
        trigger_rule="all_done",
        outlets=[
            Asset("eodhd_raw.news"),
            Asset("eodhd_raw.symbol_changes"),
            Asset("eodhd_raw.earnings_calendar"),
            Asset("eodhd_raw.economic_events"),
        ],
    )
    # The trading calendar has a load of its own as well, and for the same reason a job of its own.
    load_calendar = PorosOperator(
        task_id="load_calendar",
        container_name="poros-load-calendar",
        command=["load", "exchange-details", "--job", "daily-calendar"],
        passed_on=TO_LOAD,
        trigger_rule="all_done",
    )
    # As `news_done`: a refused capture is left out, and the model is built from the others.
    calendar_done = EmptyOperator(
        task_id="calendar_done",
        trigger_rule="all_done",
        outlets=[Asset("eodhd_raw.exchange_holidays"), Asset("eodhd_raw.exchange_early_closes")],
    )
    # It does nothing, and has to stay. Airflow judges a run by its last task alone: if that were
    # the load, a run in which another task failed would count as a success.
    all_ended_well = EmptyOperator(task_id="all_ended_well")
    # One after another, because podman on a Mac cannot always start two containers together.
    capture >> observe >> admit >> copy >> load >> load_symbols >> load_news >> news_done
    news_done >> load_calendar >> calendar_done
    [capture, observe, admit, copy, load, load_symbols, load_news, load_calendar] >> all_ended_well

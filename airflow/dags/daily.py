"""The scheduled DAG. It captures what is missing of the last sessions, and today's state of the
datasets that have no past, follows the admitted securities through each new ID mapping, copies them
and the universes to ClickHouse, loads every landed capture that ClickHouse does not hold, and then
builds the models from what is there.
"""

from datetime import timedelta

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import DAG
from airflow.timetables.trigger import CronTriggerTimetable
from poros_operator import (
    LAST_WEEKDAYS,
    TO_CAPTURE,
    TO_COPY,
    TO_LOAD,
    TO_OBSERVE,
    BuildOperator,
    PorosOperator,
)

# The daily run's schedule and limits. The server has no setting for them, so changing one takes a
# new version.
SCHEDULE = CronTriggerTimetable("0 8 * * *", timezone="America/New_York")
# In one run. Prices take 30 at most, three datasets for each of the last weekdays, at 100 of
# EODHD's call units each. The others cost about 1 unit each: the symbol list, the symbol changes,
# and up to 168 pages of the ID mapping, which had 111 in December 2026.
MAX_REQUESTS = "200"
# For one try. A mapping takes under a second, but another program's lock on the register can hold
# it up without end, and the load waits for it.
OBSERVE_LIMIT = timedelta(minutes=10)
# For one try too. A copy takes seconds, but a store that does not answer can hold it up.
COPY_LIMIT = timedelta(minutes=10)
# For one try too, all models and tests together. On a Mac, with invented rows, the whole command
# took under 2 seconds, but nothing was built at the size of the whole history or measured on the
# server. ClickHouse ends each query sooner, after `max_execution_time` in dbt/profiles.yml, which
# is 10 minutes. Change these three together.
BUILD_LIMIT = timedelta(minutes=30)
# Longer than those 10 minutes: ClickHouse goes on with a query whose build was stopped, and a build
# that started beside it could add the same rows again.
BUILD_RETRY_DELAY = timedelta(minutes=11)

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
    # A retry asks only for what has not landed, observes and loads only what is new, and copies
    # all again, which is small. A build repeats every model and test. The most that a retry spends
    # again at the provider is the whole ID mapping.
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
):
    capture = PorosOperator(
        task_id="capture",
        container_name="poros-capture",
        command=["capture", "--missing", "--last", LAST_WEEKDAYS, "--job", "daily"],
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
    # Also when the observe failed: then it copies the register as it stands. It comes before the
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
        command=["load", "--job", "daily"],
        passed_on=TO_LOAD,
        trigger_rule="all_done",
    )
    # Also when a task before it failed: it builds from what ClickHouse holds.
    build = BuildOperator(
        task_id="build",
        container_name="poros-build",
        job="daily",
        trigger_rule="all_done",
        execution_timeout=BUILD_LIMIT,
        retry_delay=BUILD_RETRY_DELAY,
    )
    # It does nothing, and has to stay. Airflow judges a run by its last task alone: if that were
    # the build, a run in which another task failed would count as a success.
    all_ended_well = EmptyOperator(task_id="all_ended_well")
    # One after another, because podman on a Mac cannot always start two containers together.
    capture >> observe >> copy >> load >> build
    [capture, observe, copy, load, build] >> all_ended_well

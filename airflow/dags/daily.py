"""The scheduled DAG. It captures what is missing of the last sessions, and today's state of the
datasets that have no past, and then loads every landed capture that ClickHouse does not hold."""

from datetime import timedelta

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import DAG
from airflow.timetables.trigger import CronTriggerTimetable
from poros_operator import LAST_WEEKDAYS, TO_CAPTURE, TO_LOAD, PorosOperator

# The daily run's schedule and limits. The server has no setting for them, so changing one takes a
# new version.
SCHEDULE = CronTriggerTimetable("0 8 * * *", timezone="America/New_York")
# In one run. Prices take 30 at most, three datasets for each of the last weekdays, at 100 of
# EODHD's call units each. The others cost about 1 unit each: the symbol list, the symbol changes,
# and up to 168 pages of the ID mapping, which had 111 in December 2026.
MAX_REQUESTS = "200"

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
    # A retry asks only for what has not landed, and loads only what is not loaded. The most that it
    # repeats is the whole ID mapping.
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
):
    capture = PorosOperator(
        task_id="capture",
        container_name="poros-capture",
        command=["capture", "--missing", "--last", LAST_WEEKDAYS, "--job", "daily"],
        passed_on=TO_CAPTURE,
        limits={"POROS_CAPTURE_MAX_REQUESTS": MAX_REQUESTS},
    )
    # It loads what is there, also when the capture failed. It has no time limit, because the first
    # load of the whole history takes long, and a load that is stopped is only carried on later.
    load = PorosOperator(
        task_id="load",
        container_name="poros-load",
        command=["load", "--job", "daily"],
        passed_on=TO_LOAD,
        trigger_rule="all_done",
    )
    # It does nothing, and has to stay. Airflow judges a run by its last task alone: if that were
    # the load, a run whose capture failed would count as a success.
    both_ended_well = EmptyOperator(task_id="both_ended_well")
    capture >> load
    [capture, load] >> both_ended_well

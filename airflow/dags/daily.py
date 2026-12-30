"""The scheduled DAG. Its one task captures what is missing of the last sessions, and today's state
of the datasets that have no past."""

from datetime import timedelta

from airflow.sdk import DAG
from airflow.timetables.trigger import CronTriggerTimetable
from poros_operator import LAST_WEEKDAYS, PorosOperator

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
    # A retry asks only for what has not landed. The most that it repeats is the whole ID mapping.
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
):
    PorosOperator(
        task_id="capture",
        container_name="poros-capture",
        command=["capture", "--missing", "--last", LAST_WEEKDAYS, "--job", "daily"],
        limits={"POROS_CAPTURE_MAX_REQUESTS": MAX_REQUESTS},
    )

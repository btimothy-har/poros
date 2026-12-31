"""The DAG that fills one dataset's history. It has no schedule: every start is somebody's, and
spends real requests that the owner has said yes to."""

from typing import Any

from airflow.exceptions import AirflowFailException
from airflow.sdk import DAG, Param
from poros_operator import LAST_DAYS, TO_CAPTURE, PorosOperator

FIRST_SESSION = "2005-01-03"
CEILING = 6000  # requests that one start may ask for: more than the whole history of the prices


class OnceOperator(PorosOperator):
    """Without retries, Airflow still runs a task again when its scheduler was stopped under it, as
    a deploy does. That would spend the whole number a second time."""

    def execute(self, context: Any) -> Any:
        if context["ti"].try_number > 1:
            raise AirflowFailException(
                "A backfill is never tried again. What it landed stays, and a new start goes on"
                " from there."
            )
        return super().execute(context)


with DAG(
    "backfill",
    schedule=None,
    max_active_runs=1,
    # A start would only wait while the DAG is switched off, and nothing starts it by itself.
    is_paused_upon_creation=False,
    params={
        "dataset": Param(
            "bars",
            type="string",
            enum=["bars", "splits", "dividends", "news"],
            description="The dataset whose history is filled",
        ),
        "requests": Param(
            type="integer",
            minimum=1,
            maximum=CEILING,
            description="How many requests this start may make at most. Each is real spend: 100 of"
            " EODHD's call units and one session, but for news 5 units, and one or two requests a"
            " day. A day of news is only begun while 10 requests are left",
        ),
    },
):
    OnceOperator(
        task_id="capture",
        container_name="poros-backfill",
        command=["capture", "{{ params.dataset }}", "--missing"]
        + ["--before-last", LAST_DAYS, "--job", "backfill"],
        passed_on=TO_CAPTURE,
        limits={
            "POROS_CAPTURE_START": FIRST_SESSION,
            "POROS_CAPTURE_MAX_REQUESTS": "{{ params.requests }}",
        },
        retries=0,
    )

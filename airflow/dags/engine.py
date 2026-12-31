"""The DAG that starts the engine for one plan. It is the trial of the joint between Django and the
engine, so it has no schedule and nothing listens to it: every start is somebody's.

The engine reads the plan through Django's API and a price from ClickHouse, and writes one event.
"""

from airflow.sdk import DAG, Param
from poros_operator import TO_ENGINE, PorosOperator

with DAG(
    "engine",
    schedule=None,
    max_active_runs=1,
    # A start would only wait while the DAG is switched off, and nothing starts it by itself.
    is_paused_upon_creation=False,
    params={
        "plan": Param(type="integer", minimum=1, description="The plan's number"),
        "day": Param(
            type="string", format="date", description="The day whose open the engine reads"
        ),
    },
):
    PorosOperator(
        task_id="engine",
        container_name="poros-engine",
        image="POROS_TRADE_IMAGE",
        command=["--plan", "{{ params.plan }}", "--day", "{{ params.day }}"],
        passed_on=TO_ENGINE,
        archive=False,
        reports=False,
        # Nothing keeps a second try from writing the event a second time.
        retries=0,
    )

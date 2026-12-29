"""Poros's one DAG. Its one task is `poros capture --missing`, in a container of the Poros image."""

import os
from datetime import timedelta
from functools import cached_property
from typing import Any

from airflow.providers.docker.operators.docker import DockerOperator
from airflow.sdk import DAG
from airflow.timetables.trigger import CronTriggerTimetable
from docker import APIClient
from docker.errors import NotFound
from docker.types import Mount

# The daily run's schedule and limits. The server has no setting for them, so changing one takes a
# new version.
SCHEDULE = CronTriggerTimetable("0 8 * * *", timezone="America/New_York")
LIMITS = {
    "POROS_CAPTURE_START": "2005-01-03",  # the first session of the history
    "POROS_CAPTURE_MAX_REQUESTS": "10",  # in one run
}

# Only the scheduler's container has these, and a task runs there.
PASSED_ON = ("EODHD_API_KEY", "EODHD_BASE_URL", "LOGFIRE_TOKEN", "LOGFIRE_ENVIRONMENT")


class PorosOperator(DockerOperator):
    """Run one `poros` command through Podman, which answers Docker's API on its socket."""

    def __init__(self, **options: Any) -> None:
        super().__init__(
            image=os.environ["POROS_IMAGE"],
            docker_url="unix:///run/podman/podman.sock",
            network_mode="poros-server",
            mounts=[Mount("/archive", f"{os.environ['POROS_ROOT']}/archive", type="bind")],
            mount_tmp_dir=False,
            auto_remove="force",
            # `environment` would be kept in Airflow's database and shown on its screen.
            private_environment={
                name: os.environ[name] for name in PASSED_ON if os.environ.get(name)
            }
            | LIMITS,
            do_xcom_push=False,
            **options,
        )

    @cached_property
    def cli(self) -> APIClient:
        """The image's user becomes the account that owns the archive. The operator has no option
        for that, so it is added to what the operator asks for."""
        client = super().cli
        create = client.create_host_config
        client.create_host_config = lambda **options: {
            **create(**options),
            "UsernsMode": "keep-id:uid=1000,gid=1000",
        }
        return client

    def execute(self, context: Any) -> Any:
        """The fixed name keeps a second container from starting beside a running one. One that an
        interrupted run left behind is removed, and Podman refuses that while it still runs."""
        try:
            self.cli.remove_container(self.container_name)
        except NotFound:
            pass
        return super().execute(context)


with DAG(
    "daily",
    schedule=SCHEDULE,
    # `--missing` finds what missed days left out, so one run makes up for all of them. Airflow
    # still starts the newest run that was missed. When the stack first comes up, it does so only
    # within a tenth of a day after the capture time.
    catchup=False,
    max_active_runs=1,
    # Airflow holds a new DAG back until somebody switches it on, and this has to run unattended.
    is_paused_upon_creation=False,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
):
    PorosOperator(
        task_id="capture", container_name="poros-capture", command=["capture", "--missing"]
    )

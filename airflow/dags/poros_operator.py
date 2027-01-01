"""What the DAGs' tasks share: how one runs a `poros` command or builds a model, and which job
has which days."""

import os
from functools import cached_property
from typing import Any

from airflow.providers.docker.operators.docker import DockerOperator
from docker import APIClient
from docker.errors import NotFound
from docker.types import Mount

# `daily` has the last days of each dataset, up to yesterday in New York, and `backfill` all before
# them. So no day is ever due in both. They are weekdays, and calendar days for news.
LAST_DAYS = "10"

# What a task's container gets from the scheduler's, which alone has these and runs the tasks. Every
# one that reports gets Logfire's, and beside them only what its own command needs.
LOGFIRE = ("LOGFIRE_TOKEN", "LOGFIRE_ENVIRONMENT")
TO_CAPTURE = ("EODHD_API_KEY", "EODHD_BASE_URL")
TO_LOAD = ("POROS_CLICKHOUSE_URL",)
TO_OBSERVE = ("POROS_DATABASE_URL",)
TO_ADMIT = ("POROS_DATABASE_URL",)
TO_COPY = ("POROS_DATABASE_URL", "POROS_CLICKHOUSE_URL")
TO_BUILD = ("POROS_CLICKHOUSE_URL",)
# The engine never opens Postgres, so nothing of it may be here. Its ClickHouse user can only read.
TO_ENGINE = ("POROS_API_URL", "POROS_API_TOKEN", "POROS_ENGINE_CLICKHOUSE_URL")


class PorosOperator(DockerOperator):
    """Run one `poros` command through Podman, which answers Docker's API on its socket.

    `limits` are settings of that command. Airflow stores and shows them, so no secret goes there.
    `passed_on` names the variables that it gets besides, which Airflow neither stores nor shows.
    Without `archive`, its container has no way to the archive. Without `reports` it gets nothing of
    Logfire's. `image` is the variable that names the image.
    """

    def __init__(
        self,
        *,
        passed_on: tuple[str, ...],
        limits: dict[str, str] | None = None,
        archive: bool = True,
        reports: bool = True,
        image: str = "POROS_IMAGE",
        **options: Any,
    ) -> None:
        landing = Mount("/archive", f"{os.environ['POROS_ROOT']}/archive", type="bind")
        names = (*LOGFIRE, *passed_on) if reports else passed_on
        super().__init__(
            image=os.environ[image],
            docker_url="unix:///run/podman/podman.sock",
            network_mode="poros-server",
            mounts=[landing] if archive else [],
            mount_tmp_dir=False,
            auto_remove="force",
            environment=limits or {},
            # `environment` is kept in Airflow's database and shown on its screen. This is not.
            private_environment={name: os.environ[name] for name in names if os.environ.get(name)},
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


class BuildOperator(PorosOperator):
    """Build one dbt model and check it, in dbt's own image, and report it as `poros` does."""

    def __init__(self, *, model: str, job: str, **options: Any) -> None:
        super().__init__(
            image="POROS_DBT_IMAGE",
            entrypoint=["python", "/opt/reported_build.py"],
            command=[model, job],
            passed_on=TO_BUILD,
            archive=False,
            # dbt reports each run to its makers without it. The image has it too.
            limits={"DO_NOT_TRACK": "1"},
            **options,
        )

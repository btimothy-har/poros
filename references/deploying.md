# Deploying

The server's stack is one compose file, [`compose.yml`](../compose.yml), run by podman-compose without
root. It has been tried on a Mac only. The server, the delivery of its secrets and the deploy itself are not built yet.

## The stack

| Container | Image | What it does |
| --- | --- | --- |
| `postgres` | Postgres | Poros's database, and beside it Airflow's, with a user that cannot open Poros's |
| `clickhouse` | ClickHouse | Empty until there are loaders |
| `airflow-api` | Airflow 3.4.1, the official image | Airflow's screen, and the API that its other two containers report to. It migrates Airflow's database when it starts |
| `airflow-scheduler` | The same | Starts the runs, and holds each task while it runs |
| `airflow-dag-processor` | The same | Reads the DAG's file |
| `poros` | [`core/Containerfile`](../core/Containerfile) | One-off commands. Not started with the rest |

Three Airflow containers are the fewest that Airflow 3 runs with, each doing one job. Tasks run inside the scheduler's
(the LocalExecutor), so there is no queue and no worker. Nothing here waits for an outside event, so there is no
triggerer.

**Only Airflow's screen is published,** on `127.0.0.1` at `AIRFLOW_PORT`. The login is `admin`.

## The DAG

`daily`, in [`airflow/dags/daily.py`](../airflow/dags/daily.py), has one task, `capture`. It starts a container of the
Poros image that runs `poros capture --missing` ([landing](landing.md)).

- **When:** every day, weekends too, at 08:00 New York time unless `POROS_CAPTURE_TIME` and `POROS_CAPTURE_TIME_ZONE`
  say otherwise. It is switched on from the start.
- **Bringing the stack up for the first time starts a run at once,** for the newest 08:00 that has passed. On the server
  that means real requests to EODHD, as many as `POROS_CAPTURE_MAX_REQUESTS` allows.
- **Never twice at once:** Airflow allows one run at a time, and the container's name, `poros-capture`, is fixed, so
  Podman refuses a second one.
- **Missed days are not made up one by one.** After an outage Airflow starts only the newest missed run, and
  `--missing` fetches whatever is not there.
- **A failed task is tried twice more,** 5 minutes apart. Then the run has failed.
- **The key is handed over as the operator's `private_environment`,** which Airflow keeps out of its database and its
  screen. Never use `environment` or `env_file` for it: both are stored.

## The env file

Every setting and secret comes from one file, named by `podman-compose --env-file`.
[`server.env.example`](../server.env.example) has every name.

- **On the server** it is `/run/drydock/secrets/app-poros/secrets.env`, which drydock writes. It is gone after a reboot
  until drydock writes it again.
- **When it is missing or empty,** the command stops with `required variable … is missing a value`, and starts nothing.
- **Each value is one line.** The passwords become part of addresses, so they are letters and digits only.
- **Leave `EODHD_BASE_URL` out on the server.** The example's value is the stand-in.
- **`LOGFIRE_ENVIRONMENT` is not in it.** The compose file itself says `prod`, and the stand-in's says `dev`. The
  server's secrets come from the same place as the ones on Brian's Mac, which would otherwise report as the server.
- **`LOGFIRE_TOKEN` may be left out.** Then nothing is sent.

A variable that is set in the shell wins over the file.

## The root folder

All state is under `POROS_ROOT`, `/data/poros` on the server. There are no named volumes. podman-compose makes the
folders that are missing.

| Folder | Holds |
| --- | --- |
| `archive` | Landing. It cannot be had again |
| `postgres` | Poros's and Airflow's databases, the record of past runs included |
| `clickhouse` | ClickHouse's data |
| `airflow-logs` | The log of each task |

The files belong to the account that runs podman: each container's own user is mapped to it (`keep-id`). The passwords
of the databases, and the login's, are set when these folders are first filled. Changing one in the env file later does
not change it there.

## What the machine needs

- podman and podman-compose.
- The account's podman socket, at the path in `POROS_PODMAN_SOCKET`: `systemctl --user enable --now podman.socket`.
- `loginctl enable-linger` for the account. Without it, the socket and the containers stop when its last session ends.

## On a Mac

[`core/tests/stand_in/compose.yml`](../core/tests/stand_in/compose.yml) adds a stand-in for EODHD to the stack,
[`eodhd.py`](../core/tests/stand_in/eodhd.py) beside it. It answers invented rows to the example
file's key and refuses any other, so no real call is made. Its containers and ports are apart from those of
`make stores`.

```sh
mkdir -p var && cp server.env.example var/server.env
# In var/server.env, set POROS_ROOT to a full path under your home folder, such as this copy's var/server,
# and POROS_PODMAN_SOCKET to what this prints:
podman machine ssh 'echo $XDG_RUNTIME_DIR/podman/podman.sock'

stack() { podman-compose --env-file var/server.env -f compose.yml -f core/tests/stand_in/compose.yml "$@"; }

stack up --detach --wait --build                                                  # build and start everything
podman exec poros-server_airflow-scheduler_1 airflow dags trigger daily           # a run now
stack --profile commands run --rm poros migrate                                   # a one-off command
stack down                                                                        # stop. The root folder stays
```

If a pull stops because a registry login helper is missing, put `{}` in a file and name it in `REGISTRY_AUTH_FILE`, as
`make stores` does.

**Without the stand-in,** `up` does not build the Poros image, so it has to be there first:
`stack --profile commands build poros`.

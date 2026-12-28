# Deploying

The server's stack is one compose file, [`compose.yml`](../compose.yml), run by podman-compose without
root. A deploy is one GitHub Actions run, started by hand, that takes a version's tag. No real one has been done yet: the
part that runs on the server was tried on a Mac and on a throwaway Ubuntu machine, against a stand-in for EODHD.

## Deploying a version

**It changes the server and waits for Brian's yes, every time.** Start the workflow `deploy` from `main`, with the tag:

```sh
gh workflow run deploy.yml --ref main -f version=v0.3.0
```

**Going back is the same,** with the older tag. The workflow and [`.github/deploy/switch-version.sh`](../.github/deploy/switch-version.sh)
always come from `main`, and the image and the stack's files from the tag. A tag from before the stack (`v0.2.0` and older) is
refused, and so is anything that is not an existing `v` tag.

What a run does:

1. **Builds the image** from the tag and publishes it as `ghcr.io/btimothy-har/poros:<tag>`. A version that is published
   already is used as it is.
2. **Joins the tailnet** and sends the tag's files to the server, in one login as `app-poros`.
3. **Checks, while the old version still runs:** the secrets, that the new version can use the settings, and that every
   image is there.
4. **Stops the old version,** a capture that is running too. What it landed stays, and the next run goes on from there.
5. **Starts the databases, runs `poros migrate`,** and starts the rest.
6. **Ends well only when every container is healthy.** Otherwise the run fails and names what is not. Nothing goes back by
   itself: deploy the version that worked.

**Going back does not undo a migration,** Poros's or Airflow's. A version that changes a table says in its release notes
whether an older one still runs on it.

**The log of a run is public,** so it shows only the script's own words. What podman said is in `deploy.log` in the root
folder. Nothing in the workflow may print an address, a container's log or a value from a file on the server.

## Before the first deploy

In this order. `<server>` is the server's name on the tailnet.

1. **The app's account on the server.** `drydock app add <server> poros --private --port 18080` makes `app-poros`, its
   folder `/data/poros` and its login key, which goes into 1Password as `login key <server> poros`. The port is the one
   that Airflow's screen gets.
2. **The secrets. This is the one step that cannot be done today, and the first deploy waits for it.** They are in the
   1Password Environment `poros`, by the names in [the table below](#where-each-value-lives), and drydock is to write them
   to `/run/drydock/secrets/app-poros/secrets.env`. drydock 0.5.0 cannot give an app its Environment yet. Poros has no
   other way to deliver them, on purpose, and a deploy stops with a message while the file is missing. To see whether it
   is there:

   ```sh
   ssh app-poros@<server> 'cut -d= -f1 /run/drydock/secrets/app-poros/secrets.env'   # the names, not the values
   ```

3. **The settings, the cap first of all.** The first start can run a capture at once, with real requests to EODHD, and
   about 11,500 are missing. `POROS_CAPTURE_MAX_REQUESTS` is how many one run may make. At 100 of the 100,000 call units
   a day each, 900 is close to the most that a day allows. The deploy refuses settings that do not name it.

   ```sh
   ssh app-poros@<server> 'cat > /data/poros/settings.env' <<'END'
   POROS_ROOT=/data/poros
   AIRFLOW_PORT=18080
   POROS_CAPTURE_TIME=08:00
   POROS_CAPTURE_TIME_ZONE=America/New_York
   POROS_CAPTURE_START=2005-01-03
   POROS_CAPTURE_MAX_REQUESTS=10
   END
   ```

4. **The tailnet's policy** lets GitHub's runners reach the server's SSH, and nothing else:

   ```json
   "tagOwners": {"tag:github-actions": ["autogroup:admin"]},
   "grants": [{"src": ["tag:github-actions"], "dst": ["tag:drydock-server"], "ip": ["tcp:22"]}]
   ```

   A policy that allows everything to everybody, as a new tailnet's does, needs only the first line. The OAuth client
   behind `TS_OAUTH_ID` has the scope Auth Keys (write) and that tag.
5. **Two more secrets of the repository on GitHub.** `POROS_SSH_HOST` is the server's full name on the tailnet, which
   stays the same when the server is made anew:

   ```sh
   op read 'op://<vault>/login key <server> poros/private key?ssh-format=openssh' | gh secret set POROS_SSH_KEY
   gh secret set POROS_SSH_HOST    # asks for the value
   ```

6. **A tag that has the stack in it,** on `main` ([releasing](releasing.md)).
7. **Run the deploy.** GitHub may start a new package as private. Then the first run stops after publishing, before it
   touches the server, and says so. Open the package `poros` on GitHub, **Package settings**, **Change visibility**,
   **Public**, and run the deploy again. The image holds only what is in this repository.
8. **Look.** Airflow's screen is at the app's private address, login `admin`. When the deploy ended within 2 hours and
   24 minutes after the capture time, a run of `daily` has started by itself. Otherwise start one with **Trigger**, or wait
   for the next capture time. When it has ended well, raise the cap: [changing a setting](#changing-a-setting).

**If GitHub refuses the job because `main` is not allowed to deploy to `production`:** that environment lets only
protected branches deploy, and `main` is protected by a ruleset, which may not count. In the repository's **Settings**,
**Environments**, **production**, change **Deployment branches** to **Selected branches and tags** and add `main`.

**A server that was made anew** needs steps 1 and 2 again, and a new `POROS_SSH_KEY`. `/data/poros` comes back with its volume,
the settings included. The deploy switches podman's socket on itself, and lets the containers start
again after a reboot.

## Where each value lives

| Value | Where |
| --- | --- |
| `TS_OAUTH_ID`, `TS_OAUTH_SECRET`, `POROS_SSH_KEY`, `POROS_SSH_HOST` | Secrets of the repository on GitHub |
| `EODHD_API_KEY`, `LOGFIRE_TOKEN` (may be left out), `POROS_DATABASE_PASSWORD`, `POROS_CLICKHOUSE_PASSWORD`, `AIRFLOW_DATABASE_PASSWORD`, `AIRFLOW_ADMIN_PASSWORD`, `AIRFLOW_SECRET_KEY` | The 1Password Environment, which drydock writes to the secrets file. Brian's Mac reads the same Environment, so nothing goes there that differs between the two |
| `POROS_ROOT`, `AIRFLOW_PORT`, `POROS_CAPTURE_TIME`, `POROS_CAPTURE_TIME_ZONE`, `POROS_CAPTURE_START`, `POROS_CAPTURE_MAX_REQUESTS` | `/data/poros/settings.env` on the server. It wins over the secrets file |
| `POROS_PODMAN_SOCKET` | The deploy asks podman. A line in the settings file wins |
| `POROS_IMAGE` | The deploy sets it from the tag |
| `LOGFIRE_ENVIRONMENT` | `compose.yml` itself |

### Changing a setting

Change the line on the server, then deploy the version that runs already. No new version is needed.

```sh
ssh app-poros@<server> "sed -i 's/^POROS_CAPTURE_MAX_REQUESTS=.*/POROS_CAPTURE_MAX_REQUESTS=900/' /data/poros/settings.env"
ssh app-poros@<server> 'cat /data/poros/release-version'    # what runs
```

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
- **Bringing the stack up for the first time can start a run at once:** Airflow makes up for the newest 08:00 when no
  more than a tenth of a day has passed since, which is 2 hours and 24 minutes. On the server that means real requests
  to EODHD, as many as `POROS_CAPTURE_MAX_REQUESTS` allows.
- **Never twice at once:** Airflow allows one run at a time, and the container's name, `poros-capture`, is fixed, so
  Podman refuses a second one.
- **Missed days are not made up one by one.** After an outage Airflow starts only the newest missed run, and
  `--missing` fetches whatever is not there.
- **A failed task is tried twice more,** 5 minutes apart. Then the run has failed.
- **The key is handed over as the operator's `private_environment`,** which Airflow keeps out of its database and its
  screen. Never use `environment` or `env_file` for it: both are stored.

## The env file

The compose file takes its values from the file that `podman-compose --env-file` names, and from the shell, which wins. On
the server the first is the secrets file, and the deploy puts the settings file into the shell. For a trial, one file
holds everything: [`server.env.example`](../server.env.example) has every name.

- **On the server** it is `/run/drydock/secrets/app-poros/secrets.env`, which drydock writes. It is gone after a reboot
  until drydock writes it again.
- **When it is missing or empty,** the command stops with `required variable … is missing a value`, and starts nothing.
- **Each value is one line.** The passwords become part of addresses, so they are letters and digits only.
- **Leave `EODHD_BASE_URL` out on the server.** The example's value is the stand-in.
- **`LOGFIRE_ENVIRONMENT` is not in it.** The compose file itself says `prod`, and the stand-in's says `dev`. The
  server's secrets come from the same place as the ones on Brian's Mac, which would otherwise report as the server.
- **`LOGFIRE_TOKEN` may be left out.** Then nothing is sent.

## The root folder

All state is under `POROS_ROOT`, `/data/poros` on the server. There are no named volumes. podman-compose makes the
folders that are missing.

| Folder | Holds |
| --- | --- |
| `archive` | Landing. It cannot be had again |
| `postgres` | Poros's and Airflow's databases, the record of past runs included |
| `clickhouse` | ClickHouse's data |
| `airflow-logs` | The log of each task |
| `settings.env` | The plain settings, only on the server. One `NAME=value` a line, read as text: nothing in it is run. A remark may follow a value, after a space and `#` |
| `release` | The files of the version that runs. Each deploy replaces them, and writes its name to `release-version` |
| `deploy.log` | What podman said during the deploys |

The files belong to the account that runs podman: each container's own user is mapped to it (`keep-id`). The passwords
of the databases, and the login's, are set when these folders are first filled. Changing one in the env file later does
not change it there.

## What the machine needs

- podman and podman-compose.
- The account's podman socket, at the path in `POROS_PODMAN_SOCKET`. The deploy switches it on, from the units that come
  with drydock's podman.
- `loginctl enable-linger` for the account. Without it, the socket and the containers stop when its last session ends.
  drydock does this.

## On a Mac

[`core/tests/stand_in/compose.yml`](../core/tests/stand_in/compose.yml) adds a stand-in for EODHD to the stack,
[`eodhd.py`](../core/tests/stand_in/eodhd.py) beside it. It answers invented rows to the example file's key and refuses
any other, so no real call is made. Its containers and ports are apart from those of `make stores`.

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

**To try the deploy itself,** give `.github/deploy/switch-version.sh` a settings and a secrets file of your own through
`POROS_SETTINGS` and `POROS_SECRETS`, `POROS_STAND_IN=yes`, a version, an image that podman has already, and the
repository's folder.

**Without the stand-in,** `up` does not build the Poros image, so it has to be there first:
`stack --profile commands build poros`.

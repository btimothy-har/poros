# Deploying

The server's stack is one compose file, [`compose.yml`](../compose.yml), run by podman-compose without
root. A deploy is one GitHub Actions run, started by hand, that takes a version's tag. The first real one
put `v0.3.0` on the server on 30 December 2026, [at the second try](#the-first-start-of-an-image).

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
2. **Joins the tailnet** and sends the tag's files to the server, in one login as the app's account.
3. **Checks, while the old version still runs:** that the env file is there, its port and its root folder, that the new
   version can use the rest, that every image is there, and that Airflow can load the daily run. The new version's
   settings and the daily run are checked in a container each, with a limit of 10 minutes.
4. **Stops the old version,** a capture that is running too. What it landed stays, and the next run goes on from there.
5. **Starts the databases, runs `poros migrate`,** and starts the rest.
6. **Ends well only when every container is healthy.** Otherwise the run fails and names what is not. Nothing goes back by
   itself: deploy the version that worked.

**Going back does not undo a migration,** Poros's or Airflow's. A version that changes a table says in its release notes
whether an older one still runs on it.

**The log of a run is public,** so it shows only the script's own words. What podman said is in `deploy.log` in the root
folder. Nothing in the workflow may print an address, the account's name, the env file's path, a value from it or a
container's log.

### The first start of an image

**On a new server, and after a change of Airflow's version, the check of the daily run can take minutes.** The first time
that a container of an image starts under a `keep-id` user, podman without root copies the whole image for that user,
unless `podman info` says `Supports shifting: true`. It keeps the copy, so later starts don't pay.

| Image, on the server | Its first start's copy |
| --- | --- |
| Airflow, 2.35 GB | 116 seconds |
| Poros, 344 MB | 13 seconds |
| Postgres and ClickHouse | 3 and 2 seconds |

The first real deploy failed on this. The check's limit was 2 minutes then, which left Airflow under 4 seconds, and the
run said that Airflow could not read the daily run. Started again, it passed that check in 11 seconds. Now a check that
runs out of time says that it was **cut off at its limit**, which says nothing about the DAG or the settings. Look at
the server's disk, or for a check that hangs, and start the deploy again: a copy that was finished is used.

## Before the first deploy

In this order. `<server>` is the server's name on the tailnet, and `<app>` the name that the app has in drydock. drydock
makes the other names from it: the account is `app-<app>`, its folder `/data/<app>`, and its env file
`/run/drydock/secrets/app-<app>/secrets.env`.

1. **The app's account on the server.** `drydock app add <server> <app> --private --port 18080` makes the account, its
   folder and its login key, which goes into 1Password as `login key <server> <app>`. The port is the one that Airflow's
   screen gets.
2. **The app's Environment.** 1Password has two for Poros: `poros-production` for the server's app, and
   `poros-development` for Brian's Mac. `poros-production` holds the names in [the table below](#where-each-value-lives),
   with `POROS_ROOT` set to `/data/<app>` and `AIRFLOW_PORT` to the port of step 1. Giving it to the app is
   [drydock's own steps](https://github.com/btimothy-har/drydock/blob/main/docs/secrets.md), with drydock 0.6.0 or newer:
   on the app's page, choose the Environment, then give the token of a service account that may read this Environment and
   no other. The server then writes the env file, and drydock lists the names in it. To see them again:

   ```sh
   ssh app-<app>@<server> 'cut -d= -f1 /run/drydock/secrets/app-<app>/secrets.env'   # the names, not the values
   ```

3. **The cap, which is in the code.** The first start can run a capture at once, with real requests to EODHD, and about
   11,500 are missing. [`airflow/dags/daily.py`](../airflow/dags/daily.py) lets one run make 10. See that the version to
   deploy says so.
4. **The tailnet's policy** lets GitHub's runners reach the server's SSH, and nothing else:

   ```json
   "tagOwners": {"tag:github-actions": ["autogroup:admin"]},
   "grants": [{"src": ["tag:github-actions"], "dst": ["tag:drydock-server"], "ip": ["tcp:22"]}]
   ```

   A policy that allows everything to everybody, as a new tailnet's does, needs only the first line. The OAuth client
   behind `TS_OAUTH_ID` has the scope Auth Keys (write) and that tag.
5. **Four secrets of GitHub's environment `production`,** which only runs from `main` can read. Each command asks for the
   value, but for the key's:

   ```sh
   op read 'op://<vault>/login key <server> <app>/private key?ssh-format=openssh' | gh secret set DEPLOY_SSH_KEY --env production
   gh secret set DEPLOY_HOST --env production               # the server's full name on the tailnet
   gh secret set DEPLOY_SSH_USER --env production           # the account
   gh secret set ENVIRONMENT_CONFIG_FILE --env production   # the full path of the env file on the server
   ```

6. **A tag that has the stack in it,** on `main` ([releasing](releasing.md)).
7. **Run the deploy.** GitHub may start a new package as private. Then the first run stops after publishing, before it
   touches the server, and says so. Open the package `poros` on GitHub, **Package settings**, **Change visibility**,
   **Public**, and run the deploy again. The image holds only what is in this repository.
8. **Look.** Airflow's screen is at the app's private address, login `admin`. When the deploy ended within 2 hours and
   24 minutes after 08:00 in New York, a run of `daily` has started by itself. Otherwise start one with **Trigger**, or
   wait for the next 08:00. When it has ended well, the cap goes to 900 in the next version: at 100 of the 100,000 call
   units a day each, that is close to the most that a day allows.

**A server that was made anew** needs the app added again under the same name, `drydock app secrets <server> <app>`, and
a new `DEPLOY_SSH_KEY` if the login key changed. The root folder comes back with its volume. The deploy switches podman's
socket on itself, and lets the containers start again after a reboot.

## Where each value lives

| Value | Where |
| --- | --- |
| `TS_OAUTH_ID`, `TS_OAUTH_SECRET` | Secrets of the repository on GitHub |
| `DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_SSH_USER`, `ENVIRONMENT_CONFIG_FILE` | Secrets of GitHub's environment `production` |
| `EODHD_API_KEY`, `LOGFIRE_TOKEN` (may be left out), `POROS_DATABASE_PASSWORD`, `POROS_CLICKHOUSE_PASSWORD`, `AIRFLOW_DATABASE_PASSWORD`, `AIRFLOW_ADMIN_PASSWORD`, `AIRFLOW_SECRET_KEY`, `POROS_ROOT`, `AIRFLOW_PORT` (8080 when left out) | The 1Password Environment `poros-production`, which drydock writes to the env file on the server |
| When the daily run starts, the first session it fetches, and how many requests it may make | [`airflow/dags/daily.py`](../airflow/dags/daily.py). A change is a new version |
| `POROS_PODMAN_SOCKET` | The deploy asks podman |
| `POROS_IMAGE` | The deploy sets it from the tag |
| `LOGFIRE_ENVIRONMENT` | `compose.yml` itself |

### Changing a setting

Change it in `poros-production` in the 1Password app, have the server read it again, and deploy the version that runs
already. What runs keeps the old value until that deploy. No new version is needed.

```sh
drydock app secrets <server> <app>
ssh app-<app>@<server> 'cat /data/<app>/release-version'    # what runs
```

**The passwords are not changed this way:** the databases and the login keep the ones they were
[first filled with](#the-root-folder).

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

- **When, and how much, is in the file itself:** every day, weekends too, at 08:00 New York time, from the session of
  2005-01-03 on, with at most 10 requests a run. The server has no setting for any of it. It is switched on from the start.
- **Bringing the stack up for the first time can start a run at once:** Airflow makes up for the newest 08:00 when no
  more than a tenth of a day has passed since, which is 2 hours and 24 minutes. On the server that means real requests
  to EODHD, as many as the cap allows.
- **Never twice at once:** Airflow allows one run at a time, and the container's name, `poros-capture`, is fixed, so
  Podman refuses a second one.
- **Missed days are not made up one by one.** After an outage Airflow starts only the newest missed run, and
  `--missing` fetches whatever is not there.
- **A failed task is tried twice more,** 5 minutes apart. Then the run has failed.
- **The key is handed over as the operator's `private_environment`,** which Airflow keeps out of its database and its
  screen. Never use `environment` or `env_file` for it: both are stored.
- **A capture that somebody starts by hand does not have the DAG's cap.** `run --rm poros capture --missing` has no limit
  unless it is given one, with `run --rm -e POROS_CAPTURE_MAX_REQUESTS=10 poros capture --missing`.

## The env file

The compose file takes its values from the file that `podman-compose --env-file` names, and from the shell, which wins.
[`server.env.example`](../server.env.example) has every name, for a trial.

- **On the server** drydock writes it, from the app's Environment. The deploy gets its path from the secret
  `ENVIRONMENT_CONFIG_FILE`. It is gone after a reboot until drydock writes it again.
- **It is read as text,** by the deploy and by podman-compose. Nothing in it is run.
- **When it is missing or empty,** the command stops with `required variable … is missing a value`, and starts nothing.
- **Each value is one line.** The passwords become part of addresses, so they are letters and digits only.
- **Leave three of the example's names out on the server:** `EODHD_BASE_URL`, whose value there is the stand-in, and
  `POROS_IMAGE` and `POROS_PODMAN_SOCKET`, which the deploy sets itself.
- **`LOGFIRE_TOKEN` may be left out.** Then nothing is sent.
- **`LOGFIRE_ENVIRONMENT` is not in it.** The compose file itself says `prod`, and the stand-in's says `dev`, so no
  machine reports as the server by a slip in its file.

## The root folder

All state is under `POROS_ROOT`, the app's own folder on the server. There are no named volumes. podman-compose makes the
folders that are missing.

| Folder | Holds |
| --- | --- |
| `archive` | Landing. It cannot be had again |
| `postgres` | Poros's and Airflow's databases, the record of past runs included |
| `clickhouse` | ClickHouse's data |
| `airflow-logs` | The log of each task |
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

**To try the deploy itself,** run `.github/deploy/switch-version.sh` with `POROS_STAND_IN=yes`, a version, an image that
podman has already, the repository's folder and the full path of an env file of your own. It puts that version in place
of the stack that runs on the Mac. `POROS_DEPLOY_CHECK_LIMIT` sets the limit of each check, in seconds, to see one cut
off.

**Without the stand-in,** `up` does not build the Poros image, so it has to be there first:
`stack --profile commands build poros`.

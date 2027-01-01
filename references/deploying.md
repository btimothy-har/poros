# Deploying

The server's stack is one compose file, [`compose.yml`](../compose.yml), run by podman-compose without
root, and started and stopped by [one systemd unit](#the-unit). A deploy is one GitHub Actions run, started by hand, that takes a version's tag. The first real one
put `v0.3.0` on the server on 30 December 2026, [at the second try](#the-first-start-of-an-image).

## Deploying a version

**It changes the server and waits for Brian's yes, every time.** Start the workflow `deploy` from `main`, with the tag:

```sh
gh workflow run deploy.yml --ref main -f version=v0.3.0
```

**Going back is the same,** with the older tag. To 0.5.0 and before, [read this first](#going-back-to-050). The workflow and [`.github/deploy/switch-version.sh`](../.github/deploy/switch-version.sh)
always come from `main`, and the image and the stack's files from the tag. A tag from before the stack (`v0.2.0` and older) is
refused, and so is anything that is not an existing `v` tag.

What a run does:

1. **Builds the two images** from the tag and publishes them: Poros's as `ghcr.io/btimothy-har/poros:<tag>`, and dbt's as
   `ghcr.io/btimothy-har/poros-dbt:<tag>`. One that is published already is used as it is. A tag from before dbt was on
   the server (`v0.5.0` and older) has only the first.
2. **Joins the tailnet** and sends the tag's files to the server, in one login as the app's account.
3. **Checks, while the old version still runs:** that the env file is there, its port and its root folder, that the new
   version can use the rest, that every image is there, that dbt can read the models, and that Airflow can load each file of the DAGs. The new version's
   settings, the models and the DAGs are checked in a container each, with a limit of 10 minutes.
4. **Stops the old version** through [the unit](#the-unit), and with it a capture, an observe, an admission, a copy, a load or a build that is running, a [backfill](#a-backfill) too. What it
   landed, observed, admitted, loaded or built stays, and a copy leaves whole tables. The next daily run goes on from there, and a backfill has to be started again. A signal that no model's DAG has taken yet is kept.
5. **Puts the tag's files, its unit and its images' names in place, and starts the unit,** which starts the databases, runs `poros migrate` and starts the rest.
6. **Ends well only when every container is healthy.** Otherwise the run fails and names what is not, and the unit goes on trying. Nothing goes back by
   itself: deploy the version that worked.

**Going back does not undo a migration,** Poros's or Airflow's. A version that changes a table says in its release notes
whether an older one still runs on it.

**The log of a run is public,** so it shows only the script's own words. What podman said is in `deploy.log` in the root
folder. Nothing in the workflow may print an address, the account's name, the env file's path, a value from it or a
container's log.

### The first start of an image

**On a new server, and after a change of Airflow's version, the check of the DAGs can take minutes.** The first time
that a container of an image starts under a `keep-id` user, podman without root copies the whole image for that user,
unless `podman info` says `Supports shifting: true`. It keeps the copy, so later starts don't pay.

| Image, on the server | Its first start's copy |
| --- | --- |
| Airflow, 2.35 GB | 116 seconds |
| Poros, 344 MB | 13 seconds |
| dbt, 379 MB | Not measured yet. By its size, about as long as Poros's |
| Postgres and ClickHouse | 3 and 2 seconds |

**dbt's copy falls into the deploy,** because the check of the models is the first start of its image. Without that check it
would fall into the first build of a model.

The first real deploy failed on this. The check's limit was 2 minutes then, which left Airflow under 4 seconds, and the
run said that Airflow could not read the daily run. Started again, it passed that check in 11 seconds. Now a check that
runs out of time says that it was **cut off at its limit**, which says nothing about the DAGs, the models or the settings. Look at
the server's disk, or for a check that hangs, and start the deploy again: a copy that was finished is used.

## The seats' files

A deploy copies all of the tag's files to `release/` in [the root folder](#the-root-folder), [`seats/`](../seats/README.md) among them, and the waker's service in `compose.yml` there mounts
that folder. So a version runs with its own [seats' files](thinking.md#a-seat), and nobody sets a folder on the server: **the deploy ignores `POROS_SEATS_DIR` in the env file.** A command of `compose` by hand does not, so
leave the name out of the file.

Going back to an older tag brings that tag's files back. Where a seat's file then differs from the newest version, the waker records the next one. **No deploy starts the waker yet,** so so far the files only lie there. A tag from before `seats/` has no such folder.

## Before the first deploy

In this order. `<server>` is the server's name on the tailnet, and `<app>` the name that the app has in drydock. drydock
makes the other names from it: the account is `app-<app>`, its folder `/data/<app>`, and its env file
`/run/drydock/secrets/app-<app>/secrets.env`.

**The names follow one pattern: repository, environment, service.** The app on the server is `poros-production`, and that
name is meant for [the pages](#the-pages). Airflow's screen is its second service, `poros-production-airflow`. Each is an
address of its own on the tailnet, and leads to a port of the server's loopback that comes from the env file:
`POROS_PAGES_PORT` for the pages, and `AIRFLOW_PORT` for Airflow.

1. **The app's account on the server.** `drydock app add <server> <app> --private --port 18090` makes the account, its
   folder and its login key, which goes into 1Password as `login key <server> <app>`. The port is the pages'. Then
   `drydock app address <server> <app> --service airflow --private --port 18080` adds
   [the service](https://github.com/btimothy-har/drydock/blob/main/docs/apps/addresses.md#services-of-an-app) for Airflow's
   screen, with drydock 0.11 or newer. Both ports are examples.
2. **The app's environment,** which is its settings and secrets. `poros-production` has one on the server, and
   `poros-development` is the one for Brian's Mac. The app's holds the names in [the table below](#where-each-value-lives),
   with `POROS_ROOT` set to `/data/<app>`, and `AIRFLOW_PORT` to the service's port of step 1. `POROS_PAGES_PORT` is the app's, and is needed only when the pages run. Giving it to the app is
   [drydock's own steps](https://github.com/btimothy-har/drydock/blob/main/docs/secrets.md), with drydock 0.6.0 or newer:
   on the app's page, choose the environment, then give the token of a service account that may read this one and
   no other. The server then writes the env file, and drydock lists the names in it. To see them again:

   ```sh
   ssh app-<app>@<server> 'cut -d= -f1 /run/drydock/secrets/app-<app>/secrets.env'   # the names, not the values
   ```

3. **The first run's spend.** The first start can run `daily` at once, with real requests to EODHD: 30 for the last 10
   weekdays of three datasets, at 100 call units each, about 115 for today's state, at about 1 unit each, and about 20 for the news, at 5 each. The
   history is only fetched when somebody starts [a backfill](#a-backfill).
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
   touches the server, and names the package. Open `poros` or `poros-dbt` on GitHub, **Package settings**, **Change
   visibility**, **Public**, and run the deploy again. The images hold only what is in this repository. A server that ran
   before dbt was on it meets this once more, for `poros-dbt`.
8. **Look.** Airflow's screen is at the address of the app's service `airflow`, login `admin`. When the deploy ended within 2 hours and
   24 minutes after 08:00 in New York, a run of `daily` has started by itself. Otherwise start one with **Trigger**, or
   wait for the next 08:00.

**A server that was made anew** needs the app added again under the same name, `drydock app secrets <server> <app>`, and
a new `DEPLOY_SSH_KEY` if the login key changed. The root folder comes back with its volume. The deploy switches podman's
socket on itself, and puts the unit in place.

## Where each value lives

| Value | Where |
| --- | --- |
| `TS_OAUTH_ID`, `TS_OAUTH_SECRET` | Secrets of the repository on GitHub |
| `DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_SSH_USER`, `ENVIRONMENT_CONFIG_FILE` | Secrets of GitHub's environment `production` |
| `EODHD_API_KEY`, `LOGFIRE_TOKEN` (may be left out), `POROS_DATABASE_PASSWORD`, `POROS_CLICKHOUSE_PASSWORD`, `AIRFLOW_DATABASE_PASSWORD`, `AIRFLOW_ADMIN_PASSWORD`, `AIRFLOW_SECRET_KEY`, `POROS_ROOT`, `AIRFLOW_PORT` (8080 when left out) | The environment of the app `poros-production`, which drydock writes to the env file on the server |
| When the daily run starts, and how many requests it may make | [`airflow/dags/daily.py`](../airflow/dags/daily.py). A change is a new version |
| A backfill's first session, and the most requests that one start may ask for | [`airflow/dags/backfill.py`](../airflow/dags/backfill.py), the same |
| How many days `daily` looks after, weekdays or for news calendar days, and `backfill` leaves to it | [`airflow/dags/poros_operator.py`](../airflow/dags/poros_operator.py), the same |
| `POROS_PODMAN_SOCKET` | The deploy asks podman |
| `POROS_SEATS_DIR` | Nowhere: [the seats' files](#the-seats-files) come with the version, and a deploy ignores it |
| `POROS_LOOKUP_UNITS_A_DAY` | Nowhere yet, and nothing needs it until [the thinking side is on the server](thinking.md#what-the-server-will-need) |
| `POROS_PAGES_SECRET_KEY`, `POROS_PAGES_PORT` (8090 when left out), `POROS_PAGES_ORIGIN` (may be left out) | Nowhere yet, and nothing needs them until [the thinking side is on the server](thinking.md#what-the-server-will-need) |
| `POROS_API_TOKEN`, `POROS_ENGINE_CLICKHOUSE_PASSWORD`, `POROS_ENGINE_CLICKHOUSE_PASSWORD_SHA256` | Nowhere yet, and nothing needs them until [the engine is on the server](joint.md#what-the-server-will-need) |
| `POROS_IMAGE`, `POROS_DBT_IMAGE` | The deploy sets them from the tag, and writes them down for [the unit](#the-unit) |
| `COMPOSE_PROFILES` | Nowhere yet. In the app's environment it [switches a profile on](#switching-a-profile-on) |
| `LOGFIRE_ENVIRONMENT` | `compose.yml` itself |

### Changing a setting

Change it in the app's environment, which the owner does in the 1Password app, have the server read it again, and deploy the version that runs
already. What runs keeps the old value until that deploy, or until the stack starts again for another reason, such as a reboot. No new version is needed.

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
| `clickhouse` | ClickHouse | [Bronze](bronze.md), which `daily` loads, [the spine](spine.md), which it copies, and [the models](dbt.md), which their own DAGs build |
| `airflow-api` | Airflow 3.4.1, the official image | Airflow's screen, and the API that its other two containers report to. It migrates Airflow's database when it starts |
| `airflow-scheduler` | The same | Starts the runs, and holds each task while it runs |
| `airflow-dag-processor` | The same | Reads the DAGs' files |
| `poros` | [`core/Containerfile`](../core/Containerfile) | One-off commands. Not started with the rest |
| `dbt` | [`dbt/Containerfile`](../dbt/Containerfile) | One-off commands of dbt's, such as `run --rm dbt build --full-refresh`. Not started with the rest, and it sends no record |

The thinking side's parts, `waker`, `gate` and `sandbox`, are in the compose file under profiles of their own, and no deploy starts them
([thinking](thinking.md)). The engine's two parts, `api` and `trade`, are in the compose file too, under profiles of their own. A deploy starts neither
([the joint](joint.md#in-the-stack)).

Three Airflow containers are the fewest that Airflow 3 runs with, each doing one job. Tasks run inside the scheduler's
(the LocalExecutor), so there is no queue and no worker. Nothing here waits for an outside event, so there is no
triggerer.

**Only Airflow's screen is published,** on `127.0.0.1` at `AIRFLOW_PORT`, for the address `poros-production-airflow`. The login is `admin`. With the profile `thinking`, [the pages](#the-pages) are published there too, at `POROS_PAGES_PORT`, for the address `poros-production`, which leads to nothing until then.

## The pages

[The pages](thinking.md#the-pages) on which a person reads what the seats did come with the profile `thinking`, as the service `pages`, **on `127.0.0.1` at `POROS_PAGES_PORT`, 8090 when left out.** No deploy
starts it. Poros opens it to no network: over the tailnet it is to be reached at the app's own address, `poros-production`.

**The loopback port stays the only one that is published.** Something on the machine can serve it under another name, as drydock does on the tailnet, with TLS ended there.
The pages then get a request for another host, with an `Origin` of `https://<name>:<port>`, over plain HTTP, and refuse it. `POROS_PAGES_ORIGIN`, set to that address as the browser has it, adds the host to those
that they answer to, and the origin to those that the login's form takes. Without a port it is `https://<name>`. Left empty, which it is by default, nothing changes. Another form of value stops the service.

It needs `POROS_PAGES_SECRET_KEY` in the env file, which `openssl rand -hex 32` makes, and the tables that `poros migrate` makes. **The first user is made by a command,** which asks for a name and a password:

```sh
stack --profile commands run --rm poros createsuperuser
stack --profile commands run --rm poros changepassword <name>    # a new password, later
```

`stack` is `podman-compose` with the env file and the compose file, as [on a Mac](#on-a-mac).

## The unit

**One systemd user unit, [`poros.service`](../systemd/poros.service), starts and stops the whole stack.** Nothing else does: not a deploy by itself, and not podman after a reboot. Why it is like this: decision
[70](decisions/070-one-unit-starts-the-whole-stack.md). The unit runs [`stack.sh`](../systemd/stack.sh), which reads the env file and gives it to podman-compose. `compose.yml` names no secrets file.

A deploy puts these into the app's account, from the tag's folder `systemd/`. A tag from before the unit gets today's:

| In `~/.config` | What it is |
| --- | --- |
| `systemd/user/poros.service` | The unit, enabled |
| `systemd/user/scope.d/poros.conf` | Has every container wait for the unit when the account stops. Without it systemd ends the databases at the same moment as those who write to them |
| `poros/stack.env` | The root folder, the env file's path and the two images, for a start with no deploy. It holds no secret |

On the server, as the app's account:

```sh
systemctl --user status poros.service       # does it run, wait or fail?
journalctl --user -u poros.service -n 50    # what it said. What podman said is in deploy.log
systemctl --user restart poros.service      # everything down, and up again with containers made anew
```

**A start** takes down what is left of an earlier stack, makes the databases' containers, runs `poros migrate`, makes the rest, and ends well only when every container is healthy. It asks for nothing that an old container
remembers. It may take 23 minutes, because podman may have to copy or fetch whole images. Usually it is one to two minutes.

- **While the env file is missing, or lacks a value, it touches nothing,** says `waiting, and trying again soon` with the reason, and is tried again every 10 seconds, without end.
- **A start that fails** says what is not healthy, takes everything down and is tried again in the same way. So a version that can't run goes up and down until another is deployed.
- **The services are those of `compose.yml` without a profile.** The engine and the thinking side stay off.

**A stop** takes 90 seconds at most, and usually far less. Airflow and the tasks' containers get 20 seconds to end, and then the two databases 35. What is left is killed, every container of Poros is removed, and its two networks too. The
tasks' containers are found by their names, which all begin with `poros-`, so **a container that is started through podman's socket has to be named like that.** A stop does not need the env file.

**A container that dies by itself** is started again by podman, as `restart: always` in `compose.yml` says. The unit does not notice. `podman-restart.service`, podman's own way to start containers after a reboot, is switched off by a deploy, because two would start the stack twice.

### What drydock does, and expects

- **It stops and starts the whole account,** `user@<uid>.service`, and never calls the unit: when the server restarts, and when the data moves to another volume. The unit goes with the account.
- **The account has 5 minutes to stop.** Then what is left is killed.
- **The env file can come later than the first start,** after a reboot. That is what the waiting is for.
- **When a secret changes, drydock writes the file and restarts nothing.** [Changing a setting](#changing-a-setting) says what to do.
- **What has to last is under `/data/<app>`.** The account's home, with podman's images and the unit, is not there. On a server that was made anew, a deploy brings them.

### What a stop in the middle leaves

A deploy, a reboot and a move all stop what runs, and wait for no task.

| Stopped during | What is left | What puts it right |
| --- | --- | --- |
| A capture | Every capture that has [its manifest](landing.md#manifest), which is written last. The one it was in counts as not there, and a whole ID mapping can be lost so | The next `daily` asks for what is missing. A backfill has to be started again |
| A load | Every capture that was loaded, each one whole | The next load adds the others |
| An admission | [All or nobody](#the-daily-admission) | The next `daily` admits who is missing |
| A copy | [Whole tables](spine.md#the-copy), of which some can be new and some old | The next copy |
| A build of a model | The table from before it or the new one | The next load's signal, or a start by hand |

When the stack is up again, Airflow tries a task of `daily` that was cut off once more, if it has a try left. Otherwise the next day's run does the work.

### Switching a profile on

Put `COMPOSE_PROFILES` into the app's environment, such as `COMPOSE_PROFILES=thinking`, with a comma between two, [as any setting](#changing-a-setting). podman-compose reads it from the env file. The unit then starts the profile's services with the
rest, waits until they are healthy and stops them too. A service that ends by itself, as the waker does without `POROS_WAKER=on`, counts as a start that failed. Nothing is edited on the server. The profile's own images and values have to be there first, and an image that a deploy names belongs in the list with which `switch-version.sh` writes `stack.env`: [the engine](joint.md#what-the-server-will-need), [the thinking side](thinking.md#what-the-server-will-need).

### The first deploy with the unit

**0.9.0 is the first version with the unit.** These points are in [its release notes](../docs/releases/0.9.0.md) too.

**It was done on 1 January 2027,** on the server's podman 6.2.1, and the deploy moved the server over by itself: the unit enabled and active, `podman-restart.service` off, five containers healthy, and Airflow on its new port with the old one closed. **A restart of the server under the unit has not been tried.** The points stay for a server that still runs the old way.

- **Nothing has to be done by hand before it,** and no setting is new. A server that runs the old way is moved over by the deploy itself: it stops the old containers, switches `podman-restart.service` off, puts the unit in place, enables it and starts it.
- **Choose a day on which nothing else is tried,** and a time when neither `daily` nor a backfill runs. The stack is down for a minute or two, as in any deploy.
- **If it fails while it checks,** the old version still runs, and the line says so.
- **If it fails after `stopping what runs` and before `starting version`,** nothing runs and nothing will start by itself, also not after a reboot. Run the deploy again. The data is not touched.
- **If it fails after `starting version`,** the unit is there and goes on trying. The lines that begin with `stack:` say how far it came. Deploy again, or deploy the version that worked.
- **Look afterwards:** `systemctl --user is-enabled poros.service` says `enabled`, and for `podman-restart.service` it does not. Then, when it suits, restart the server once with drydock, and see that the stack comes back.
- **Going back to 0.8.0** is a deploy like any other, and it runs under the unit too.

## The DAGs

`daily` and `backfill` bring the data in. Each has a task `capture`, which starts a container of the Poros image that runs
`poros capture` ([landing](landing.md#keeping-it-up-to-date)). `daily` then has a task `observe`, [below](#the-daily-observe),
then a task `admit`, [the same](#the-daily-admission), then a task `copy`, [the same](#the-daily-copy), then a task `load`, a task `load_symbols`, [the same](#the-daily-load), then a task `load_news`, [the same](#the-daily-news), and last a task `load_calendar`, [the same](#the-daily-calendar). **It ends there.** Each model
has [a DAG of its own](#the-models-dags), which starts when `daily` has loaded. The DAG `engine` is [on trial](joint.md#in-the-stack), and fails on
the server, which has neither its image nor its API. All DAGs are switched on from the start, and only
`backfill` and `engine` never start by themselves. This table is of the first two:

| | `daily` | `backfill` |
| --- | --- | --- |
| File | [`airflow/dags/daily.py`](../airflow/dags/daily.py) | [`airflow/dags/backfill.py`](../airflow/dags/backfill.py) |
| Starts | Every day, weekends too, at 08:00 New York time | Only when somebody starts it |
| Datasets | All nine | One: bars, unless the start names another |
| Sessions | What is missing of the last 10 weekdays, and [today's state](landing.md#todays-state) of the five that have no past. For [news](landing.md#news) the last 10 calendar days, and today so far | What is missing before those, back to 2005-01-03, newest first |
| Requests in one run | 200 at most, [see below](#what-a-daily-run-costs) | As many as the start says, 6,000 at most |
| After a failure | Each task is tried twice more, 5 minutes apart | Never tried again |
| Takes | About a quarter of an hour, nearly all of it for the ID mapping. [The first load](#the-first-load) takes much longer | About 6 seconds a request for prices. Not measured for news |
| Container | `poros-capture`, then `poros-observe`, then `poros-admit`, then `poros-copy`, then `poros-load`, then `poros-load-symbols`, then `poros-load-news`, then `poros-load-calendar` | `poros-backfill` |

- **The limits are in the files,** and the server has no setting for them.
- **These two can run at the same time.** Neither waits for the other, and no session is fetched twice, because their sessions
  don't overlap. The one exception is a `daily` that runs past midnight in New York, when the 10 weekdays move on: a
  backfill started in those minutes could fetch the oldest of its sessions too.
- **No DAG runs twice at once,** a model's neither: Airflow allows one run of each at a time, and the containers' names are fixed, so Podman
  refuses a second one.
- **Started in the very same moment, one of the two can fail at once,** before any request. On a Mac, podman could not
  always start two such containers together, with errors of `crun` such as `` mount `devpts` ``. Half a second apart, it
  always could. `daily` is tried again, and a backfill has to be started again. So don't start one at 08:00 sharp.
- **Bringing the stack up for the first time can start `daily` at once:** Airflow makes up for the newest 08:00 when no
  more than a tenth of a day has passed since, which is 2 hours and 24 minutes. On the server that means real requests
  to EODHD, as many as the cap allows.
- **Missed days are not made up one by one.** After an outage Airflow starts only the newest missed run of `daily`, which
  fetches what is missing of the last 10 weekdays, and of the last 10 calendar days for news. After a longer outage, the older sessions are a backfill's. What today's news were on the morning of a missed day can't be had again either. The symbol
  list, the symbol changes, the earnings calendar, the economic events, the exchange details and the ID mapping of a missed day stay missing: the provider only tells today's.
- **The key, and the addresses of ClickHouse and Poros's database with their passwords, are handed over as the operator's `private_environment`,** which
  Airflow keeps out of its database and its screen. Never use `environment` or `env_file` for them: both are stored. A
  capture gets only the key, an observe and an admission only the database's address, and a load and a build only ClickHouse's. **A copy is the one task
  that needs two stores:** it gets both addresses, and nothing else but Logfire's settings, which every task gets but the engine's. A copy,
  a build and the engine are the three without the archive. [What the engine gets](joint.md#in-the-stack) is all its own.
- **Airflow never opens Poros's database, but its scheduler's container holds the address, password included,** as it holds
  the key and ClickHouse's address. It only hands it on, and the containers of the tasks `observe`, `admit` and `copy` open the
  database. The engine's token and the password of its ClickHouse user are held there in the same way.
  Airflow's API and its DAG processor don't have it.
- **A capture that somebody starts by hand, without a DAG, has no cap.** `run --rm poros capture --missing` has no limit
  unless it is given one, with `run --rm -e POROS_CAPTURE_MAX_REQUESTS=10 poros capture --missing`.

### The daily observe

The task `observe` runs `poros identity observe` ([identity](identity.md#observing)), which follows each admitted security
through every ID mapping that has landed since the last one, and flags what a person has to decide. Why it is where it is:
decision [45](decisions/045-daily-follows-the-admitted-securities.md).

- **It runs when `capture` has ended with all its tries, well or not,** and before the load, so that a flag is seen early.
- **A raised flag does not fail the run.** [An alert](observability.md#a-flag-is-open) tells of one on a member of a universe, every day until it is closed.
- **While no security is admitted,** it ends well and changes nothing.
- **A try is stopped after 10 minutes,** and its container removed. It can only take that long when something else holds a
  lock on the register, such as a `poros shell` with a transaction left open. The next try goes on from the register's files.
- **The tasks after it run whatever becomes of it:** about 10 minutes later when it fails three times, and about 40 when
  all three tries are stopped at the limit.

### The daily admission

The task `admit` runs `poros identity admit --all --at-most 100` ([identity](identity.md#the-daily-admission)), which gives a
security ID to every plain share of the day's symbol list that has none. It changes no universe. Why it is like this: decision
[62](decisions/062-every-plain-share-is-admitted-each-day.md).

- **With more than 100 new shares it admits none and fails,** and its message has the number, the ceiling and the command for a look.
  Until the whole market was admitted by hand once, **that is so each day by design.** The run then ends as failed too, while the other
  tasks do their work.
- **It runs when `observe` has ended with all its tries, well or not.** When an older mapping is not observed it admits nobody
  and fails. The next run makes up for it.
- **A code that fails a check does not fail the run.** It is counted in the record.
- **A try is stopped after 10 minutes,** and can only take that long when something holds a lock on the register. A stopped one
  has admitted all or nobody.
- **The copy and the load run whatever becomes of it,** 10 minutes later when it fails three times.

**The version that brings this task is deployed in this order,** before the next 08:00 in New York. IDs are for good, so the deploy
waits until the owner has said yes to the wide admission too:

1. **Deploy it.** That admits nobody.
2. **Look,** in [the `poros` container](#the-stack), with the moment from which captures count. It has to be before the first bars that were
   fetched. Read the codes and the counts by reason:

   ```sh
   poros identity admit --all --since <moment> --reason "…" --look
   ```

3. **Admit the codes first that the earlier start is not true for,** by name and without `--since`, so that they start at the mapping's
   moment. Otherwise a ticker that changed hands since then gets the rows that were fetched under it for the company before, for good.
   They are the codes that

   - the landed symbol changes name since that moment, as the old code or the new one,
   - or the first ID mapping that landed after that moment shows with another FIGI than the newest one, or does not show.

   ```sh
   poros identity admit --file changed.txt
   ```

   A code among them that fails a check is listed and ends the command with an error, and the others are admitted all the same.

4. **Admit the rest,** with the line of the look without `--look`. It leaves the ones of step 3 as they are.
5. **See that the next `daily` ends well,** and then change the query of "No good daily run in 26 hours". The other two alerts' can be
   [changed](observability.md#creating-them) right after the deploy.

### The daily copy

The task `copy` runs `poros universe copy` ([the spine](spine.md#the-copy)), which replaces the tables in ClickHouse that say
which security a bronze row belongs to and who is in which universe. Why it is where it is: decision
[47](decisions/047-the-spine-is-copied-into-clickhouse.md).

- **It runs when `admit` has ended with all its tries, well or not,** and before the load. After a failed observe or admission it
  copies the register as the database holds it.
- **While nothing is admitted,** it ends well and the tables are empty.
- **When it fails, the run ends as failed, and the tables stay as they were.** Only one that is stopped while it puts the
  new tables in place can leave [some new and some old](spine.md#the-copy), each of them whole.
- **A try is stopped after 10 minutes.** It can only take that long when a store does not answer.
- **The load runs whatever becomes of it,** as late as after a failed observe. When several fail, the waits add up.

### The daily load

The task `load` runs `poros load bars splits dividends` ([bronze](bronze.md#loading)), which loads every landed capture of
those that ClickHouse lacks, whichever run landed it. So `daily` also picks up what a backfill landed. The task
`load_symbols` then runs `poros load symbols` in the same way. It is apart, so that a symbol list that the loader refuses
holds back no price.

- **`load` runs when `capture`, `observe`, `admit` and `copy` have ended with all their tries, well or not,** and `load_symbols`
  when `load` has. Neither touches what the capture landed.
- **The run ends as failed when any of the eight failed.** A task `all_ended_well` sees to that. It does nothing,
  and has to stay: Airflow judges a run by its last task, so without it a failed capture and a good load would count as a
  success.
- **Each load that ended well gives a signal,** also when there was nothing new to load: `load` gives `eodhd_raw.daily_prices`, `eodhd_raw.splits` and
  `eodhd_raw.dividends`, which `market_data.daily_prices` all reads, and `load_symbols` gives `eodhd_raw.symbols`, and the models that listen [are built](#the-models-dags). After a load that failed, its
  models are not.
- **On a day on which a symbol list is refused,** `load_symbols` and `all_ended_well` are red, `market_data.daily_prices` is
  built as on any day, and `market_data.securities` is not built and keeps its last rows. It stays so until the loader can
  read the list ([bronze](bronze.md#a-capture-that-cannot-be-loaded)).
- **A failed or stopped load is tried again alone,** and goes on from what is loaded.
- **There is no time limit.** One could only cut off a healthy first load. A ClickHouse that stops answering ends the load
  after 5 minutes, and the alert for [no good daily run](observability.md#no-good-daily-run-in-26-hours) covers a run that
  hangs.
- **Don't start a load by hand around 08:00.** While it runs, the one of `daily` is [refused](bronze.md#loading) and fails.
- **When only the scheduler's container stops, the load runs on.** Its next try is refused while it does.

### The daily news

The task `load_news` runs `poros load symbol-changes earnings-calendar economic-events news --job daily-news` ([bronze](bronze.md#eodhd_rawnews)) after
`load_symbols`, whatever became of the tasks before it. It is apart, so that a page of news or a calendar that the loader refuses holds back
no price and no securities table. A task `news_done` then gives the signals `eodhd_raw.news`, `eodhd_raw.symbol_changes`,
`eodhd_raw.earnings_calendar` and `eodhd_raw.economic_events`.

- **`news_done` gives them also when the load failed.** A refused capture is left out, and the others are in the tables, so
  `market_data.news`, `market_data.earnings_reports` and `market_data.economic_releases` are still built, from those. `load_news` and `all_ended_well` are red, and
  [the alert for a failed run](observability.md#a-run-failed) comes every day until [the capture can be loaded](bronze.md#a-capture-that-cannot-be-loaded).
- **The first run with this task loads every landed day of news,** which `daily` has no time limit for. On the server that was on 1 January 2027:
  `load_news` took 800 seconds for the news of 2026, and that whole run of `daily` 16 minutes, with most of the day's captures landed before. [Times and sizes](dbt.md#market_datanews) are on dbt's page.
- **Until the model's first build,** the alert "No good daily run in 26 hours" finds a model without a good build.

### The daily calendar

The task `load_calendar` runs `poros load exchange-details --job daily-calendar`
([bronze](bronze.md#eodhd_rawexchange_holidays-and-eodhd_rawexchange_early_closes)) after the other loads, whatever became of
the tasks before it. It is apart, so that an answer that the loader refuses holds back no price. A task `calendar_done` then
gives the signals `eodhd_raw.exchange_holidays` and `eodhd_raw.exchange_early_closes`.

- **`calendar_done` gives them also when the load failed,** so that `market_data.trading_days` is still built, from the captures
  that are in the tables. `load_calendar` and `all_ended_well` are red, and
  [the alert for a failed run](observability.md#a-run-failed) comes every day until [the capture can be loaded](bronze.md#a-capture-that-cannot-be-loaded).
- **A capture that fails is the task `capture`'s failure,** and holds back no other dataset
  ([landing](landing.md#keeping-it-up-to-date)).

### The models' DAGs

Each dbt model has a DAG of its own, named for its table. So far there are seven, `market_data.daily_prices`, `market_data.securities`, `market_data.news`, `market_data.earnings_reports`, `market_data.economic_releases`, `market_data.trading_days` and `market_data.price_gaps`. They all come from
the list in [`airflow/dags/models.py`](../airflow/dags/models.py). Why it is like this: decision
[52](decisions/052-each-model-has-a-dag-of-its-own.md).

A DAG has one task, `build`. It builds that one model and runs [its checks](dbt.md), in dbt's own image, in a container such as
`poros-build-daily_prices`. A small script in that image, [`dbt/reported_build.py`](../dbt/reported_build.py), starts dbt and then
[reports the run](observability.md#by-build).

- **It starts by itself when what the model reads was updated.** Whoever updates a table gives a signal with the table's name,
  which is an asset of Airflow's, and Airflow shows them under **Assets**. `daily` gives `eodhd_raw.daily_prices`, `eodhd_raw.splits`, `eodhd_raw.dividends`, `eodhd_raw.symbols`, `eodhd_raw.news`, `eodhd_raw.symbol_changes`, `eodhd_raw.earnings_calendar`, `eodhd_raw.economic_events`, `eodhd_raw.exchange_holidays` and `eodhd_raw.exchange_early_closes`, and a model's DAG
  gives one for its own table, such as `market_data.daily_prices`, so that another DAG can listen to it. A signal is only given
  when the task ended well. A `poros load` or a `dbt build` that somebody runs by hand gives none.
- **To start one by hand,** open it on Airflow's screen and choose **Trigger**, or on the server as the app's account:

  ```sh
  podman exec poros-server_airflow-scheduler_1 airflow dags trigger market_data.daily_prices
  ```

- **A DAG that is switched off (paused) loses the signals of that time,** and does not make up for them when it is on again. So after
  you switch one on, start it by hand, or its table stays old until the next day's load. While it is off, "No good daily run in 26
  hours" [fires](observability.md#no-good-daily-run-in-26-hours), except for `market_data.price_gaps`, which it does not count: no alert
  tells that that one is off.
- **A signal that comes during a run waits,** and starts a run of its own afterwards. One that nobody has taken yet when a deploy stops
  the scheduler is kept, and starts a run once it is back.
- **The tables in `reference` give no signal,** because `copy` fills them just before the load. When only the copy failed, the model is
  built from the last good one. When a load failed, the models that listen to it are not built that day, even if the copy brought something new.
- **A failed model or a failed check fails this run and not `daily`'s.** dbt checks after it has written, so a model whose check failed
  [holds the rows](dbt.md#what-is-odd-about-the-new-engine) that the check found.
- **While no security is admitted,** it ends well and the model is empty.
- **It gets ClickHouse's address, Logfire's settings and `DO_NOT_TRACK`,** and nothing else. dbt itself does not get
  Logfire's token.
- **Three limits belong together,** the same for every model, and whoever changes one looks at the other two:

  | Limit | Now | Where |
  | --- | --- | --- |
  | One query of a model or a check | 10 minutes, `max_execution_time` | [`dbt/profiles.yml`](../dbt/profiles.yml) |
  | One try, a model and all its checks | 30 minutes, `BUILD_LIMIT` | [`airflow/dags/models.py`](../airflow/dags/models.py) |
  | The wait before a retry, of which there are two | 11 minutes, `BUILD_RETRY_DELAY` | The same |

- **A query over its limit is ended by ClickHouse, and the build fails with a reason:** "A run failed" says
  `<model> (error, ClickHouse's code 159 TIMEOUT_EXCEEDED)`. **A try over its limit is stopped without a record,** and only
  "No good daily run in 26 hours" tells of it. Of `price_gaps`, which that alert does not count, nothing tells.
- **The wait is longer than a query's limit on purpose.** ClickHouse goes on with a query whose client is gone, as seen with an
  insert on ClickHouse 26.8. A build beside it could add the same rows again.
- **On the server the builds of the prices and of the news took 96 and 145 seconds** on 1 January 2027. [How long a build takes](dbt.md#how-long-a-build-takes) has more, and the query
  to look with.

### The first load

**The first `daily` of 0.4.0 finds the whole history unloaded, and loads it.** Nothing has to be done by hand. When it is
stopped, by a deploy or a failure, at most the capture that it was in is missing. Everything else is there, and the next
try or the next day's run goes on.

**It needs about 25 GB of free disk when it starts.** That is an estimate: about 12 GB for 5,700 sessions, as scaled up from
322,000 real rows, and about as much again for a while, because ClickHouse keeps parts that it has merged for some minutes.

Measured on a Mac on 30 December 2026, with invented rows:

| | |
| --- | --- |
| 300 sessions of 47,000 rows | 0.5 seconds each, about 95,000 rows a second |
| The same, stopped by force after 40 seconds | 77 captures were there, all whole. The next load added the other 223 |
| Memory at its peak | 0.2 GB for the loader and 1.1 GB for ClickHouse |
| Disk | 0.85 GB at the end, and 2.9 GB with the merged parts that were not removed yet |
| Parts that were not merged yet | 13 at most, so merging kept up |
| 5,700 captures of each dataset with nothing new, as on any later day | 1.5 seconds for bars, 3.6 for splits, 1.4 for dividends |

- **Scaled up from that:** 5,700 full sessions take about 48 minutes on that Mac.
- **Not measured:** the server's speed and disk, and how ClickHouse merges at the full size.

### Going back to 0.5.0

From 0.6.0 on, the tables in ClickHouse have [new names](decisions/049-a-database-is-named-for-what-it-holds.md). The first `copy` of
`daily` renames them, or whichever command comes first. **0.5.0 knows only the old names.** When it is deployed again:

- **Its first `daily` makes empty tables under the old names,** in the database `poros`, copies the codes and members, and
  **loads the whole history again.** That takes the time and the disk of [a first load](#the-first-load), beside what is there.
- **The new tables stay as they were,** with all their rows, and grow old.
- **Coming forward again,** the new tables are used as before, and the load adds what has landed since. The old ones are left
  alone, because both names exist. Drop them by hand once nobody needs them, and before you ever drop a new one, or the old one
  is renamed into its place. They are `poros.bronze_bars`,
  `poros.bronze_splits`, `poros.bronze_dividends`, `poros.spine_code`, `poros.spine_member` and `poros.spine_sector`.

Tried on a Mac with 200,020 invented rows and the code of 0.5.0. There is no command that takes the new names back.

### What a daily run costs

The cap counts requests, and they do not cost the same:

| | Requests | EODHD's call units |
| --- | --- | --- |
| Bars, splits and dividends | 3 after a session, and 30 at most, because the run looks at 10 weekdays | 100 each: 300, and 3,000 at most |
| The symbol list, the symbol changes, the earnings calendar and the exchange details | 4 | About 1 each. The provider's page says 1 for the earnings calendar, and no counter was read |
| The economic events | 1 or 2 pages | Taken as 1 each. No counter was read |
| News of today so far | 1 or 2, and 10 at most | 5 each: 5 to 10, and 50 at most |
| The ID mapping | 111 pages on 30 December 2026. 154 are left for it when the others take all of theirs | About 1 each |
| News of past days | 1 or 2 for yesterday. About 10 to 20 at a first start, for 10 days | 5 each: 5 to 10, and 50 to 100 at a first start |
| **One usual run** | **About 124** | **About 434** |
| **The run of a first start** | **About 169** | **About 3,223** |
| **Any run** | **200 at most** | **About 3,400 at most, with a mapping of 111 pages** |

- **When the mapping outgrows the cap,** it fails after its first page and says so, and the others still land.
- **Past news takes what the mapping leaves,** and [begins a day only while 10 requests are left](landing.md#news). What does not
  fit is fetched by the next run, and the run ends well. Today's news comes before the mapping, so it always fits.
- **A day of news with 10,000 articles or more fails the run,** each day until it is older than 10 days, for 10 requests a try.
- **A retry asks only for what has not landed.** The most that it repeats is the whole ID mapping, since a mapping that
  stopped halfway keeps nothing: about 13 minutes and 111 units, at most twice.
- **A failure in the prices does not keep today's state from landing, nor the other way round.** The run still ends as
  failed.
- **A deploy stops a daily run that is running,** and a mapping that was being fetched starts again from its first page.

### A backfill

**Every start is real spend and waits for Brian's yes, every time.** A request costs 100 of EODHD's call units, and [for news](#a-backfill-of-news) 5. The
account has 100,000 a day, which another app shares. The whole history of one dataset is about 5,730 requests, so about
573,000 units and an estimated 10 hours. Brian tops up extra units for the bars. Whether EODHD draws on those by itself
when the day's are used up was not checked. If it does not, the backfill fails there.

- **On Airflow's screen:** open `backfill`, choose **Trigger**, and fill in `dataset` and `requests`.
- **From the command line,** on the server as the app's account:

  ```sh
  podman exec poros-server_airflow-scheduler_1 airflow dags trigger backfill --conf '{"dataset": "bars", "requests": 6000}'
  ```

#### A backfill of news

It goes back from 11 days ago, one calendar day after another, newest first:

```sh
podman exec poros-server_airflow-scheduler_1 airflow dags trigger backfill --conf '{"dataset": "news", "requests": 700}'
```

| | Requests | EODHD's call units |
| --- | --- | --- |
| One day | 1 or 2, by the two days that were counted | 5 or 10 |
| All of 2026, 365 days | 365 to 730 | 1,825 to 3,650 |

- **Only `requests` says where it stops,** and not a date. With too many it goes on into 2025, and with too few another start goes
  on from there. The last lines of the task's log say which day it reached.
- **It needs at least 10,** and leaves up to 9 unused, because [no day is begun that might not fit](landing.md#news).
- **It goes back to 2005 when it may,** and an old day without news costs a request too.

#### What holds for every backfill

**`requests` has to be given.** A start without it, or with more than 6,000, is refused with the reason, and no run is made.

**What it landed stays,** however it ends, and the next start goes on from there. When nothing is missing it makes no
request and ends well.

**A deploy stops a backfill that runs.** Airflow then gives the run a second try by itself, which `backfill.py` refuses, so
the run ends as failed with two tries and nothing more is spent. Deploy before a backfill or after it, or start it again
once the deploy has ended, with Brian's yes for the rest.

**When only the scheduler's container stops, the backfill's runs on,** up to the number that it was given, although Airflow
shows the run as failed after a while. `podman ps --filter name=poros-backfill` shows whether it still runs, and
`podman stop poros-backfill` ends it. Until it has ended, a new start fails.

## The env file

The compose file takes its values from the file that `podman-compose --env-file` names, and from the shell, which wins.
[`server.env.example`](../server.env.example) has every name, for a trial.

- **On the server** drydock writes it, from the app's environment. The deploy gets its path from the secret
  `ENVIRONMENT_CONFIG_FILE`. It is gone after a reboot until drydock writes it again.
- **It is read as text,** by the deploy and by podman-compose. Nothing in it is run.
- **When it is missing or empty,** the command stops with `required variable … is missing a value`, and starts nothing. [The unit](#the-unit) waits for it.
- **Each value is one line.** The passwords become part of addresses, so they are letters and digits only.
- **The engine's four names may be left out,** and are, until it is [on the server](joint.md#what-the-server-will-need). So may [the agent's](thinking.md#what-the-server-will-need).
- **Leave four more of the example's names out on the server:** `EODHD_BASE_URL`, whose value there is the stand-in, and
  `POROS_IMAGE`, `POROS_DBT_IMAGE` and `POROS_PODMAN_SOCKET`, which the deploy sets itself.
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
| `deploy.log` | What podman said during the deploys, and each time that the unit started or stopped the stack |

The files belong to the account that runs podman: each container's own user is mapped to it (`keep-id`). The passwords
of the databases, and the login's, are set when these folders are first filled. Changing one in the env file later does
not change it there.

## What the machine needs

- podman and podman-compose.
- The account's podman socket, at the path in `POROS_PODMAN_SOCKET`. The deploy switches it on, from the units that come
  with drydock's podman.
- systemd, whose manager for the account runs [the unit](#the-unit).
- `loginctl enable-linger` for the account. Without it, the unit does not start at boot, and the socket and the containers stop when its last session ends.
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

stack --profile commands build                                                    # build the two images
stack up --detach --wait                                                          # start everything
podman exec poros-server_airflow-scheduler_1 airflow dags trigger daily           # a run now, and the models after it
podman exec poros-server_airflow-scheduler_1 airflow dags trigger backfill --conf '{"requests": 20}'
stack --profile commands run --rm poros migrate                                   # a one-off command
stack down                                                                        # stop. The root folder stays
```

**To try the register,** run `daily`, which admits the stand-in's share `AAA`, admit its ETF `BBB` by name, then change what its ID mapping shows: `renamed` has `AAA` go on as
another code, and `flagged` gives `BBB` another FIGI too. The capture of `daily` lands one mapping a day, so a second one on
the same day is captured by hand, and the next `daily` observes it.

```sh
stack --profile commands run --rm poros identity admit --etf BBB
podman exec poros-server_eodhd_1 sh -c 'echo renamed > /tmp/mapping'
stack --profile commands run --rm poros capture id-mapping --session "$(TZ=America/New_York date +%F)"
```

If a pull stops because a registry login helper is missing, put `{}` in a file and name it in `REGISTRY_AUTH_FILE`, as
`make stores` does.

**To try the deploy itself,** run `.github/deploy/switch-version.sh` with `POROS_STAND_IN=yes`, a version, a Poros image and
a dbt image that podman has already, the repository's folder and the full path of an env file of your own. It puts that version in place
of the stack that runs on the Mac. There is no systemd there, so it runs `stack.sh` itself, and nothing starts the stack again after the Mac does. **Look first with `podman ps --all --filter name=^poros-`:** it takes down whatever has such a name, also another working copy's trial or its run of `sandbox/tests/reach.sh`. `POROS_DEPLOY_CHECK_LIMIT` sets the limit of each check, in seconds, to see one cut
off.

**The unit itself is proven in a Linux machine** that [`machine.sh`](../systemd/tests/machine.sh) makes and removes, with systemd and a podman of its own. GitHub's runner does it when a file changes that the proof is about, and so can a Mac, in about 10 minutes. The
proof, [`prove.sh`](../systemd/tests/prove.sh), makes an account as drydock does, deploys 0.8.0 the old way and today's version over it, kills a container, stops and starts the account with and without the env file and in the middle of a start, and goes back to 0.8.0 through the unit.

```sh
mkdir var/old && git archive v0.8.0 | tar -x -C var/old
PODMAN="podman --connection podman-machine-default-root" systemd/tests/machine.sh var/old
```

**`up` does not build dbt's image,** and without the stand-in not Poros's either, so build both first, as above.

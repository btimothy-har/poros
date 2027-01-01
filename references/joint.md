# The joint

How the Python side and the engine meet. The engine is the Rust program `poros-trade`, in `trade`. It never opens Postgres, and goes
through Django's API. Why it is built like this is in decision [56](decisions/056-the-engines-types-come-from-one-description.md).

**So far this is a trial of the joint, and the engine has no rule of trading.** It reads one plan, reads one price, and writes one event:

```text
a seat, in Python ── submit() ──▶ Postgres ◀── Django ◀── the API ──▶ the engine ◀── ClickHouse
                                                 one event  ◀──────────┘    one price, read only
```

**What stays, and what is the trial's:**

| Stays | The trial's, and goes when the engine works a plan |
| --- | --- |
| The plan, its table and `submit()` | The event `price_read` and its details |
| The table of events: a plan, a kind, a moment and details | That a person names the plan and the day |
| Both requests of the API, and the token | The DAG `engine` as it is |
| `trade/api.json` and the types that come from it | |
| The exact numbers, the read-only user and the engine's image | |

## A plan

What a seat writes, in `core/poros/trading/plans.py`:

| Field | Is |
| --- | --- |
| `seat` | Who wrote it |
| `security` | [Poros's own ID](identity.md), never a ticker |
| `thesis` | A text |
| `conviction` | `low`, `medium` or `high` |
| `horizon` | In sessions. It is the time limit too |
| `entry_good_for` | For how many sessions the entry, at the next open, is good |
| `target`, `stop` | Prices, each only if the seat wants it |
| `replaces` | The plan that this one takes the place of. Only one plan can |

- **Poros adds `submitted_at` itself.** The engine is to act from the next open after it, and never before.
- **The engine's are `state`** (`waiting`, `open`, `closed`, `rejected`) **and `reason`,** which a rejected plan must have. Nothing changes them yet,
  and the API has no request for it.
- **A plan is never edited or deleted, and an event neither.** The database refuses it (decision [57](decisions/057-a-plan-is-written-once.md)).
- **Any other field is refused,** a size, an order or a ticker among them.

`poros plan submit FILE` writes one from a JSON file and prints its number, and `poros plan show NUMBER` prints it with its events.

## The API

`core/poros/trading/api.py`. The engine is its only caller. The agent submits a plan, and looks up a company, through [an API of its own](thinking.md#the-gate).

| Request | Does |
| --- | --- |
| `GET /api/plans/{plan_id}` | Gives a plan |
| `POST /api/plans/{plan_id}/events` | Writes an event |

- **A price is a text with a plain decimal,** such as `"101.25"`, of 20 digits before the point and 18 after at most. A JSON number is
  refused, and so is `1E-18`. A plan's price comes back with all 18 places, which is the same number.
- **The engine sends `Authorization: Bearer <token>`,** and gets a 401 without the right one.

### Changing it

1. Change `api.py`.
2. `make api` writes `trade/api.json`.
3. `make trade` shows what no longer compiles. Make the engine follow.

**One change is not caught,** because it breaks nothing: a new field in an answer, which the engine does not read.

## What is checked, and where

| What | Where |
| --- | --- |
| `api.json` is Django's own description | `core/tests/test_trading.py` |
| The engine follows `api.json` | `make trade`: its types are made from it, and one of its tests holds the paths, methods and statuses |
| A plan goes in and an event comes back, with two prices of 38 digits, exactly | `core/tests/test_engine.py` |
| The engine's container gets nothing of Postgres | `core/tests/test_dags.py`, which holds the whole list |
| The engine's user reads `market_data` and can do nothing else, and nobody gets in while no password is set | `trade/tests/read-only.sh`, in CI's job `engine` |

`make check` runs all but the last. **The round trip in the stack is tried by hand,** [below](#a-round-trip-on-a-mac).

## In the stack

- **`api`** serves the API from the Poros image, with gunicorn and one worker of eight threads, and publishes no port. It holds [more than the engine needs](thinking.md#what-the-api-service-holds). It is under the profiles `engine` and `thinking`, and
  does not start without a `POROS_API_TOKEN` of 32 characters or more.
- **`trade`** only names the engine's image, for a build.
- **The DAG `engine`** starts a container of that image for one plan and one day. It has no schedule. It is never tried again,
  because nothing keeps a second try from writing the event twice.
- **The engine's container gets three values:** the API's address, the token, and the address of ClickHouse with the engine's user. It is on
  the stack's network, where Postgres answers too, but has no login for it, and no code that speaks to it.
- **The user `engine` comes from [`clickhouse/engine.xml`](../clickhouse/engine.xml),** which the compose file puts into ClickHouse. ClickHouse
  gets the SHA-256 of its password. **Without one the user is there and nobody can log in.** With an empty password, anybody could.

### A round trip on a Mac

First [the stack with the stand-in](deploying.md#on-a-mac), with `stack` as defined there. The example env file has the engine's values.

```sh
stack --profile commands --profile engine-image build
stack --profile engine up --detach --wait
poros() { stack --profile commands run --rm --no-deps -T poros "$@"; }
sql() { podman exec poros-server_clickhouse_1 clickhouse-client --user poros --password not-a-real-password --query "$1"; }

# An invented security, and an invented price of it
poros migrate
today=$(TZ=America/New_York date +%F)
poros capture id-mapping --session "$today" && poros capture symbols --session "$today"
poros identity admit AAA
sql "CREATE DATABASE market_data"
sql "CREATE TABLE market_data.daily_prices (security_id Int64, date Date, open Nullable(Decimal(38, 18))) ORDER BY (security_id, date)"
sql "INSERT INTO market_data.daily_prices VALUES (1, '2026-12-30', '88888888888888888888.123456789012345678')"

echo '{"seat": "trader", "security": 1, "thesis": "Invented", "conviction": "low", "horizon": 20,
  "entry_good_for": 3, "target": "99999999999999999999.999999999999999999"}' | poros plan submit -
podman exec poros-server_airflow-scheduler_1 airflow dags trigger engine --conf '{"plan": 1, "day": "2026-12-30"}'
poros plan show 1
stack --profile engine down
```

Run on 31 December 2026: Airflow's run took 3 seconds and ended well, and `trading_event` in Postgres had one row, of the kind `price_read`, with
`"open": "88888888888888888888.123456789012345678"` and `"target": "99999999999999999999.999999999999999999"`. The token and the password
were neither in Airflow's logs nor in its database.

## What the server will need

**A deploy brings two empty tables, `trading_plan` and `trading_event`, a DAG that nobody starts, and a ClickHouse user that nobody can log in
as.** It starts no new container and needs no new value. That was tried on a Mac with the deploy's own script and an env file without the
engine's names. For the engine to run there, a later version has to bring:

1. **Its image:** the deploy workflow builds and publishes `trade`, as it does `dbt`, and `switch-version.sh` sets `POROS_TRADE_IMAGE` and writes it into `stack.env` for [the unit](deploying.md#the-unit). The
   new package has to be made public once.
2. **Three values in the environment of the app `poros-production`:** `POROS_API_TOKEN` (`openssl rand -hex 32`), `POROS_ENGINE_CLICKHOUSE_PASSWORD`, of letters and digits
   only, and `POROS_ENGINE_CLICKHOUSE_PASSWORD_SHA256`.
3. **The API started with the stack:** the profile `engine` [switched on](deploying.md#switching-a-profile-on). Then the unit starts it and waits until it is healthy. The container `poros-engine` is removed at each stop already.

## What is not settled

- **When the engine is built, and when the API runs on the server.** The engine is built on this joint later.
- **What makes an event count once.** Whoever has the engine tried again has to answer that first.
- **How the workspace in Rust is split.** It is one package now, and the question stays in the [roadmap](../docs/roadmap.md#open-questions).
- **An API and an engine of two versions.** Both come from one tag, and nothing checks it while they run.

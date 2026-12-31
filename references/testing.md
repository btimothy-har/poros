# Testing

`make stores` starts Postgres and ClickHouse in podman, and `make check` runs everything that CI runs. Each part is also
a target of its own: `make format`, `lint`, `imports`, `types`, `django-check`, `trade` and `test`. The first two only report:
`uv run ruff format` and `uv run ruff check --fix`, run in `core/`, change files. For one test, run
`uv run pytest tests/<file> -k <name>` there.

The tests of the models run dbt from an environment of its own, which uv makes the first time ([dbt](dbt.md)).

## The engine

`make trade` checks the Rust side alone: `cargo fmt`, `clippy`, where a warning is an error, and its own tests. **The test of both
sides together is `core/tests/test_engine.py`:** it builds the engine and runs it between Django's API and ClickHouse, so `make test`
needs cargo too. What each check catches is in [the joint](joint.md#what-is-checked-and-where).

- **The API there answers from the test's own thread.** pytest-django's `live_server` cannot be used, for
  [the reason below](#the-databases-in-clickhouse): it empties every table.
- **The read-only user needs a ClickHouse of its own,** because the shared one lets nobody make a user. `trade/tests/read-only.sh`
  starts two and removes them.
- **cargo keeps what it built** in `trade/target`, about 600 MB. So a second `make trade` takes a second.

**What Rust costs,** measured on 31 December 2026:

| | Time |
| --- | --- |
| `make trade` on a Mac (M5 Max), with nothing built yet, and after that | 13 seconds, 1 second |
| CI's job `check`: fetching the toolchain, and `make trade` | 10 and 38 seconds, of 2 minutes 48 in all |
| CI's job `engine`: the read-only user, and the image | 20 and 41 seconds, beside the other jobs |

What keeps it down: the image is built in a job of its own, so nobody waits for it, the crates bring no async runtime, and a build has no debug
information. **CI caches nothing of it,** as it caches nothing of uv's. A cache could save most of the 38 seconds, if they come to hurt.

## The sandbox

`sandbox/tests/reach.sh` is not in `make check`: it needs the stack's own names and builds three images. CI runs it, and [thinking](thinking.md#what-is-checked-and-where) says what it shows.

## The stores

- **All working copies on a machine share the two stores,** so don't stop them. `make stores` leaves running ones as
  they are.
- **They are defined in [`compose.stores.yml`](../compose.stores.yml).** `compose.yml`, beside it, is the server's stack
  ([deploying](deploying.md)).
- **Each copy's tests use databases named after its path,** in both stores, so copies can run at the same time. Within
  one copy, run the tests once at a time.
- **Tests refuse to run when either store is not local** (`core/tests/conftest.py`), because they create and drop databases.
- **The versions of the stores** are in `compose.stores.yml`, `compose.yml` and `.github/workflows/check.yml`. Change all
  three together.

### The databases in ClickHouse

**The database in `POROS_CLICKHOUSE_URL` decides what the other databases are called,** for `poros`, for the numbered SQL files
and for dbt alike:

| The address names | The databases are |
| --- | --- |
| `poros`, as on the server | `eodhd_raw`, `reference`, `market_data` |
| Any other, such as a copy's `test_poros_0123456789ab` | `test_poros_0123456789ab_eodhd_raw`, `…_reference`, `…_market_data` |

So a test can only reach its own copy's tables. In a test, take the names from `EODHD_RAW`, `REFERENCE` and `MARKET_DATA` in
`core/tests/conftest.py`. For a try by hand, name a database of your own in the address, make it first, and drop all four
afterwards.

| A test that needs | Uses |
| --- | --- |
| Postgres | `@pytest.mark.django_db` |
| ClickHouse | The `clickhouse` fixture: a client on an empty database of this copy's own, without the other databases until something makes them |

**A test cannot use `transaction=True`.** It truncates every table when it ends, and the database refuses that for the
register of security IDs. The plain mark rolls everything back instead. For an empty database halfway through a test, go
back to a savepoint, as `core/tests/test_identity.py` does.

## Settings

They come from the environment, and [`.env.example`](../.env.example) lists every variable. The defaults are the local
stores, so no `.env` is needed. `make` reads one if it is there. For `poros`, use
`uv run --project core --env-file .env poros` at the root.

## What a test never does

It never calls a real provider or a real model (hard limit 6 in [AGENTS.md](../AGENTS.md#hard-limits)). It uses a fake
transport and invented rows, never real EODHD data: the repository is public.

Nothing is sent to Logfire either, token or not: `core/tests/conftest.py` answers in its place for the whole test run. The
`sent` fixture holds what would have gone there.

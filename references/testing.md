# Testing

`make stores` starts Postgres and ClickHouse in podman, and `make check` runs everything that CI runs. Each part is also
a target of its own: `make format`, `lint`, `imports`, `types`, `django-check` and `test`. The first two only report:
`uv run ruff format` and `uv run ruff check --fix`, run in `core/`, change files. For one test, run
`uv run pytest tests/<file> -k <name>` there.

The tests of the models run dbt from an environment of its own, which uv makes the first time ([dbt](dbt.md)).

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

| A test that needs | Uses |
| --- | --- |
| Postgres | `@pytest.mark.django_db` |
| ClickHouse | The `clickhouse` fixture: a client on an empty database of this copy's own |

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

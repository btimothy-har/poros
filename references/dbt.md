# dbt

dbt builds the models in ClickHouse, from [bronze](bronze.md) and [the spine](spine.md). The project is in `dbt`. It runs on
`dbt-oss`, dbt's new engine, whose support for ClickHouse is a beta, so it is on trial
(decision [48](decisions/048-dbt-oss-on-trial.md)). From the version after 0.5.0 on, a step of `daily` builds every model
on the server once a day ([deploying](deploying.md#the-daily-build)), in the image that the deploy publishes as `poros-dbt`.

## Running it

```sh
make dbt                                      # build the models in the local ClickHouse, and test them
make dbt DBT="build --full-refresh"           # build them again from nothing
make dbt DBT="compile"                        # any other command of dbt's
```

It needs the tables of `bronze` and `reference`, which `poros load` and `poros universe copy` make. After an update that
renames a table, run one of the two first.

- **The address is `POROS_CLICKHOUSE_URL`,** as for `poros`. `profiles.yml` takes it apart, and needs every part, the port too:
  `http://user:password@host:port/database`. **It does not decode a `%40`,** as `poros` does, so a password must not need one.
- **`make dbt` does not read `.env`,** because that file holds keys that dbt has no use for. Set the address in the shell, or
  leave it out for the local store.
- **Use `make dbt`, not `dbt` itself.** dbt reports each run to its makers unless `DO_NOT_TRACK=1` is set, and only the
  environment counts: see [below](#what-is-odd-about-the-new-engine).
- **The models are in the database `silver`,** which dbt makes, and read from `bronze` and `reference`. That is so when the
  address names the database `poros`. With any other, X, they are `X_silver`, `X_bronze` and `X_reference`, by
  [the same rule as `poros`](testing.md#the-databases-in-clickhouse). `profiles.yml` and `models/sources.yml` have it.
- **Gold has no database yet.** dbt would name it `silver_gold` by itself, so the first gold model needs dbt's macro
  `generate_schema_name`.

## Writing a model

**Whatever is in `dbt/models` is built on the server every day,** once a version with it is deployed. A model that fails, or whose test
fails, fails the daily run and [Brian gets an email](observability.md#a-run-failed).

- **Each query has to fit into 10 minutes on the server,** a model's build and a test's alike, and all of them together into 30.
  ClickHouse ends a query at the first limit, and the build fails with its code 159. The first is `max_execution_time` in
  `dbt/profiles.yml`, and it [belongs together](deploying.md#the-daily-build) with the step's own two in `airflow/dags/daily.py`.
  It also holds for `make dbt` and `--full-refresh`. **Both numbers are guesses:** nothing was measured on the server, where
  bronze has about 217 million bars. Measure a model that reads all of them.
- **One SQL file in `dbt/models`,** with a `.yml` file of the same name for its description and its tests.
- **Name what it reads** with `source('bronze', 'daily_prices')`. A table that is not yet in `sources.yml` goes there.
- **The universe's name is the variable `universe`** in `dbt_project.yml`. No model names one.
- **Test an ID for zero if you use a `LEFT JOIN`.** ClickHouse gives 0 and not null where nothing matched, unless
  `join_use_nulls` is on, and `not_null` lets a 0 through.
- **Give every column an `AS`,** also when the name stays the same, so that the table's columns are the ones you mean.

### Adding a day without a rewrite

`materialized='incremental'` with `incremental_strategy='append'` runs one `INSERT INTO … SELECT` with the new rows, and leaves
the parts that are there. ClickHouse joins small parts later by itself, as in any table. What to know:

- **The model has to leave out what is in it already,** in its `is_incremental()` part.
- **Leave out rows, not captures.** A bar can get its security after its capture was built, when a person closes a flag or
  admits a security from an earlier moment. A filter by capture never adds it.
- **Append takes nothing away.** When the copy takes a code or a member back, the rows stay until `--full-refresh`.
- **A build that breaks halfway can leave some of its rows,** because ClickHouse writes a large insert in blocks. Seen in
  ClickHouse itself: an insert of 5,000,000 rows that failed at the last one left 3,335,859 behind. A filter by row adds the
  rest at the next build. One by capture would take the capture for done.
- **`--full-refresh` builds beside the old table** and then swaps the two.
- **The other strategies were read in dbt's code, not run.** With a `unique_key` and no strategy, `legacy` copies the whole table.
  `insert_overwrite` replaces each partition that has a new row.

## The trial model

`trial_prices` is [the spine's query](spine.md#the-query) as a table: the daily prices of each member with its security ID, the numbers as
bronze has them, and a session that was captured twice there twice. **Nothing may read it.** The first real model replaces it.

Measured on 31 December 2026 on a Mac, in the shared ClickHouse 26.8, with 4,000,000 invented bars: 800 sessions of 5,000 codes,
half of them members.

| Run | Rows read | Rows written | The insert | ClickHouse's memory | The whole command | dbt's memory |
| --- | --- | --- | --- | --- | --- | --- |
| The first build | 4,007,500 | 2,000,000 | 0.32 s | 358 MiB | 1.1 s | 134 MB |
| One more session | 6,012,500 | 2,500 | 0.16 s | 164 MiB | 0.9 s | 133 MB |
| Nothing new | 6,015,000 | 0 | 0.13 s | 164 MiB | 1.0 s | 132 MB |

After the second run the part with 2,000,000 rows was still there, with the same name and time, beside a new one with 2,500.

**Each run still reads all of bronze and every key of the model,** because it leaves out rows and not captures. The whole history
is about 70 times as many bars, and nothing was measured at that size. A real model needs a smaller window, or a test of this.

## What is fixed, and where it comes from

| What | Fetched from | Fixed by |
| --- | --- | --- |
| `dbt-oss` 2.0.15 on PyPI, a source package of 5 KB | PyPI | Its hash in `dbt/uv.lock` |
| The program, a wheel for the machine | dbt's releases on GitHub, while the package above is installed | A SHA-256 inside that package |
| The driver for ClickHouse, 0.1.1 | `public.cdn.getdbt.com` | A SHA-256 inside the program |

- **Not fixed:** `packaging`, which the package's installer uses for a moment, and the base image, as in `core/Containerfile`.
- **A newer version:** change the number in `dbt/pyproject.toml`, run `uv lock --project dbt`, and run `make check` and the
  [offline check](#what-ci-checks).
- **On a Mac or in CI's tests** dbt fetches its driver at the first run and keeps it in the user's cache folder.
- **In the image it is there already.** `dbt system install-drivers` puts it in while the image is built. The command fetches the
  drivers of all databases, 487 MB, and only ClickHouse's 9 MB goes into the image, which has 379 MB. Logfire's SDK, for the script that reports a build, is
  27 MB of that. Its version is fixed in `dbt/uv.lock`, and is the one that `core` has.

## What CI checks

| What is shown | Where |
| --- | --- |
| A price with 18 decimal places, a very large one and a null come out as they went in | `core/tests/test_dbt.py`, in `make check` |
| A new session adds one part and leaves the others, by ClickHouse's own list of parts | The same |
| dbt's tests fail on a row that is there twice, and on one without a security ID | The same |
| A build sends one record, also a failed one, and nothing that is secret | The same |
| The image builds the model with nothing but ClickHouse in reach, also as the daily run starts it | `dbt/tests/offline.sh`, in the job `image` |

```sh
podman build --tag localhost/poros-dbt:dev dbt && dbt/tests/offline.sh localhost/poros-dbt:dev
```

It starts a ClickHouse of its own on a network without a way out, and first sees that dbt fails there without its driver.

## What is odd about the new engine

Seen on `dbt-oss` 2.0.15:

- **`send_anonymous_usage_stats: false` in `dbt_project.yml` does nothing.** With it alone, a run looked up and reached
  `p.vx.dbt.com`. With `DO_NOT_TRACK=1` in the environment, a trace of the image's connections had ClickHouse and the
  name server, and no other address.
- **`profiles.yml` has filters but no methods:** `| split(':')` works, and `.split(':')` fails with "string has no method named split".
- **It writes `.user.yml` beside `profiles.yml`,** an ID for each user, also with the statistics off. Git ignores it.
- **Each run makes and drops two small tables,** `__dbt_exchange_test_…`, to see whether ClickHouse can swap tables. So its user
  has to be allowed to make tables.
- **`dbt show` runs the model as the next build would,** so an incremental model that is up to date shows no rows.
- **`run_results.json` calls a failed connection `Compilation Error`.** The real reason is only in what dbt prints.
- **A failed test ends the command with 1,** and the table stays as it was built. dbt tests after it has written.

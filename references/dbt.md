# dbt

dbt builds the models in ClickHouse, from [bronze](bronze.md) and [the spine](spine.md). The project is in `dbt`. It runs on
`dbt-oss`, dbt's new engine, whose support for ClickHouse is a beta, so it is on trial
(decision [48](decisions/048-dbt-oss-on-trial.md)). From the version after 0.5.0 on, each model has a DAG on
the server that builds it when `daily` has loaded ([deploying](deploying.md#the-models-dags)), in the image that the deploy publishes as `poros-dbt`.

## Running it

```sh
make dbt                                      # build the models in the local ClickHouse, and test them
make dbt DBT="build --full-refresh"           # build them again from nothing
make dbt DBT="build --select daily_prices"     # one model with its tests, as its DAG does
make dbt DBT="compile"                        # any other command of dbt's
```

**`dbt build` by hand still builds every model,** in the order that they need, and tests them. So does `run --rm dbt build` with the
server's stack. It sends no record and gives no signal, so no other DAG starts after it.

It needs the tables of `eodhd_raw` and `reference`, which `poros load` and `poros universe copy` make. After an update that
renames a table, run one of the two first.

- **The address is `POROS_CLICKHOUSE_URL`,** as for `poros`. `profiles.yml` takes it apart, and needs every part, the port too:
  `http://user:password@host:port/database`. **It does not decode a `%40`,** as `poros` does, so a password must not need one.
- **`make dbt` does not read `.env`,** because that file holds keys that dbt has no use for. Set the address in the shell, or
  leave it out for the local store.
- **Use `make dbt`, not `dbt` itself.** dbt reports each run to its makers unless `DO_NOT_TRACK=1` is set, and only the
  environment counts: see [below](#what-is-odd-about-the-new-engine).
- **The models are in the database `market_data`,** which dbt makes, and read from `eodhd_raw` and `reference`. That is so when the
  address names the database `poros`. With any other, X, they are `X_market_data`, `X_eodhd_raw` and `X_reference`, by
  [the same rule as `poros`](testing.md#the-databases-in-clickhouse). `profiles.yml` and `models/sources.yml` have it.
- **Gold has no database yet,** and no name for one. dbt would put `market_data_` in front of it by itself, so the first gold
  model needs dbt's macro `generate_schema_name`.

## Writing a model

**Whatever is in `dbt/models` is built on the server every day,** once a version with it is deployed. A model that fails, or whose test
fails, fails the run of its own DAG, and [Brian gets an email](observability.md#a-run-failed).

**A new model needs, beside its SQL file:**

1. A `.yml` file of the same name, for its description and its tests. **The descriptions of the model and its columns are what a seat is told of them:** dbt makes them comments in ClickHouse (`persist_docs`), and [a seat's tool](thinking.md#the-tools) reads them there. So write them for somebody who sees nothing else, and without the name of the engine.
2. A line in `MODELS` in [`airflow/dags/models.py`](../airflow/dags/models.py): its table, and the signals that its DAG listens to, which
   are all the tables that the model and its checks read, but for those in `reference`. `make check` holds the list against dbt's own graph, and
   fails when a model has no line, a line no model, or the tables are not the same.
3. A signal for each of them. Models give their own. Of the raw tables `daily_prices`, `splits`, `dividends`, `symbols`, `news`,
   `symbol_changes`, `earnings_calendar`, `economic_events`, `exchange_holidays` and `exchange_early_closes` have one so far, and `outlets` in `airflow/dags/daily.py` is where the next one goes. **A model that reads `reference` alone would need a signal from `copy`,**
   and nothing gives one yet.

No alert changes. **With more than one signal, a DAG waits until each has come.** Models that listen to the same signal start at the same
moment, which podman on a Mac [cannot always do](deploying.md#the-dags).

- **Each query has to fit into 10 minutes on the server,** a model's build and a test's alike, and a model with all its tests into 30.
  ClickHouse ends a query at the first limit, and the build fails with its code 159. The first is `max_execution_time` in
  `dbt/profiles.yml`, and it [belongs together](deploying.md#the-models-dags) with the two in `airflow/dags/models.py`.
  It also holds for `make dbt` and `--full-refresh`. **Both numbers are guesses,** with room so far: on the server, where
  bronze has about 217 million bars, the prices and the news [took 96 and 145 seconds](#how-long-a-build-takes). Measure a model that
  reads all of them.
- **Name what it reads** with `source('eodhd_raw', 'daily_prices')`. A table that is not yet in `sources.yml` goes there.
- **The universes' names are the list `universes`** in `dbt_project.yml`. No model names one. A security that is in two of
  them on a day is there twice after a join to `reference.universe_members`, so keep one, as `daily_prices` does.
- **Test an ID for zero if you use a `LEFT JOIN`.** ClickHouse gives 0 and not null where nothing matched, unless
  `join_use_nulls` is on, and `not_null` lets a 0 through.
- **Say what has to hold of every row** with the test `holds` and a `condition`, and give it a name that reads well when it
  fails. It is ours, in `dbt/macros`. A null passes, as in SQL's own checks, so a column that must be there needs
  `ifNull(…, 0) > 0` or the like.
- **Give every column an `AS`,** also when the name stays the same, so that the table's columns are the ones you mean.

### Adding a day without a rewrite

**No model does this now.** What follows was tried on 31 December 2026, and is kept for a table that is too large to build whole.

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

## The models

`market_data.daily_prices` has one row for each member of those universes and day, `market_data.securities` one row for each admitted security, as it is today, `market_data.news` one for each article, with the securities that it names, `market_data.earnings_reports` one for each security and period that it reports, `market_data.economic_releases` one for each release of the economic events, and `market_data.trading_days` one for each calendar day, with whether it is a session. `market_data.price_gaps` has one for each security and session without a price. What is in them and what is checked is in [silver](silver.md).

### What a reader sees during a build

`materialized='table'` builds the table whole. As ClickHouse's log of the statements shows, dbt

1. fills a new table beside the old one, `daily_prices__dbt_backup`,
2. swaps the two with `EXCHANGE TABLES`, in one step, and drops the old one,
3. runs the checks on the new one.

So a reader has the old table or the new one, and never an empty or half-built one. Only the very first build has no old table,
and fills the new one in its place.

**A build that fails its checks has already swapped its table in.** The command ends with 1, and the table with the bad rows
stays until a build passes. So whoever reads silver has to know that its last build passed. On the server
that is the last run of the DAG [`market_data.daily_prices`](deploying.md#the-models-dags). It gives its signal only when the build passed.

### How long a build takes

**On the server,** at the first builds of 0.9.0 on 1 January 2027, `market_data.daily_prices` took 96 seconds, with our own adjusted close, and
[`market_data.news`](#market_datanews) 145. The others were not noted. What follows is from a Mac.

Measured on 31 December 2026 on a Mac (M5 Max, 9 cores and 8 GB for podman), in the shared ClickHouse 26.8, with invented rows
that were still in memory. Each is the second of two builds, with all checks passed.

| | The market, 340 sessions of 40,000 codes, 500 of them members | The members alone, 500 on 5,737 days |
| --- | --- | --- |
| Rows read | 13,601,000 | 2,869,500 |
| Rows written | 170,000 | 2,868,500 |
| The `INSERT` | 0.24 s | 0.72 s |
| ClickHouse's memory for it | 87 MiB | 717 MiB |
| The slowest check | 0.01 s | 0.03 s |
| The whole command | 1.3 s | 1.8 s |
| dbt's memory | 135 MB | 135 MB |
| On disk: bronze, silver | 855 MiB, not noted | 169 MiB, 184 MiB |

**The real size,** about 217 million rows in bronze, of which about 2.9 million come out, was not built on the Mac. Reckoned from the two:
16 times the first for the reading and once the second for the writing, so about 5 seconds and under 1 GiB of memory.

- **A limit of 600 seconds for a query is far away,** as far as a Mac can say. ClickHouse would have to be about 100 times slower.
- **A Mac cannot say how fast the server's disk is.** Bronze is about 9 GB there. If none of it is in memory, 600 seconds are
  enough from 15 MB a second on.
- **While a build runs, silver is there twice,** so it needs about another 0.2 GB.

**With [our own adjusted close](silver.md#the-adjusted-close),** measured on 1 January 2027 on the same Mac, in a database that was dropped
afterwards: 11.5 million invented bars of 5,750 days, 2,875,000 of them of 500 members, and 120,000 dividends. The `INSERT`
took 2.1 s and 1.3 GiB, and the slowest check 0.02 s. It reads the bars three times over, so for the real 217 million that is
about 15 seconds on a Mac. The server took 96 for the whole build. A first shape, which multiplied the factors for each price and not once for each security, took 17.7 s and
2.8 GiB.

**After a build on the server, run this.** It gives the time, the rows and the memory of the slowest
statements:

```sql
SELECT query_duration_ms, read_rows, formatReadableSize(read_bytes), written_rows,
    formatReadableSize(memory_usage),
    substring(replaceRegexpOne(query, '(?s)^/\\*.*?\\*/\\s*', ''), 1, 80) -- without dbt's own comment
FROM system.query_log
WHERE type != 'QueryStart' AND event_time > now() - INTERVAL 1 HOUR AND query LIKE '%market_data%'
ORDER BY query_duration_ms DESC
LIMIT 5
```

### `market_data.securities`

Measured on 1 January 2027 on the same Mac, with invented rows: 6,000 admitted securities, and 30 symbol lists of 50,000
rows and then one more, 1,550,000 rows in bronze, 14 MiB on disk. Real names compress less well than invented ones.

| Step | Took |
| --- | --- |
| The first load of the 30 lists | 6.8 s |
| A day's load of one list | 0.3 s |
| The copy of the register | 0.1 s |
| `dbt build --select securities`, the whole command with its tests | 0.8 s |
| Of which the `INSERT` | 22 ms, 34 MiB of ClickHouse's memory |

The model reads one list and not all of them, so its build does not grow with the days.

### `market_data.news`

Measured on 1 January 2027 on the same Mac, with a year of invented articles of about the size of real ones: 401,500
articles with their full texts, 1,100 a day, 0.64 GB of files. Of 5,749 admitted securities an article named none, one,
two, three or eight, and 3 in 100 also named one company that was written of far more than the rest.

| Building | Took |
| --- | --- |
| `dbt build --select news`, over 50 million bars | 9.5 s, and 0.72 GiB of ClickHouse's memory |
| `eodhd_raw.news`, and `market_data.news`, on disk, in ZSTD(3) | About 0.55 GiB each |

**The three reads,** as the user `sandbox` is limited: its profile `readonly`, and nothing else. The caches of marks and
of uncompressed blocks were emptied before each.

| Read | 7 days | 30 days | 365 days |
| --- | --- | --- | --- |
| A company that is much written of, its last 20 articles with 500 characters of each | 23 ms, 18 MiB | 10 ms, 18 MiB | 14 ms, 18 MiB |
| An ordinary company, the same | 10 ms, 18 MiB | 20 ms, 35 MiB | 32 ms, 90 MiB |
| The newest 100 articles of the span, moments, IDs and titles | 1 ms, 5 MiB | 2 ms, 5 MiB | 2 ms, 6 MiB |
| A search for a phrase that is there, titles and texts | 31 ms, 20 MiB | 106 ms, 37 MiB | 257 ms, 175 MiB |
| A search for a word that is nowhere, so that every text of the span is read | 27 ms, 20 MiB | 101 ms, 20 MiB | 744 ms, 72 MiB |

- **The table is sorted by the moment of publication,** so each read is of its span of days, from the newest back, and
  stops when it has enough. A company's news needs no order by company at this size.
- **Search is `ILIKE` on the title and the text, with no index.** A search of a whole year that finds nothing reads 1.7 GiB
  of text in under a second. The server's ClickHouse has a text index: with one over both, a word that is nowhere took 4 ms
  in place of 744 ms, for 0.12 GiB more on disk. It finds whole words, which `ILIKE` does not ask for.
- **Against the server:** its ClickHouse has no memory limit of its own in `compose.yml`, so it takes up to 0.9 of the
  machine's 12 GB ([decision 9](decisions/009-a-server-of-its-own-in-singapore.md)), which the rest of the stack shares. The build's 0.72 GiB is under a tenth of the machine, and its 9.5 s
  are far from the 600 s that dbt gives a query.
- **On the server,** on 1 January 2027, the first build took 145 seconds for 798,651 articles, and the table has 1.12 GiB. The first load
  before it took 800 seconds for 798,770 rows, 1.18 GiB in `eodhd_raw.news`. The three reads were not measured there.
- **The model is there twice for a while.** The old
  table is there beside the new one while the model is built, and ClickHouse keeps it for 8 minutes after the swap. Builds
  that follow each other within that time each leave a copy of the model behind.
- **The build grows with all the news ever loaded,** since the model is built whole.
- **The loader was measured on a heavier year,** 876,000 articles in 1.40 GB of files: 221 s for the first load, with 0.2 GB
  of the loader's memory, and 1.1 s for a day's load.

**Why the model's query has settings.** Left to itself ClickHouse may hold the texts in memory for the join, and not the
narrow rows with the IDs. With the model's first shape that took 4.5 GiB for the heavier year.

### `market_data.earnings_reports`

Measured on 1 January 2027 on the same Mac, with invented rows: 120 captures of 40,000 rows each, 4,800,000 rows, of which
5,000 in each capture end in `.US`. 5,800 securities were admitted, 500 of them members, and 2 rows in 100 changed from a
capture to the next. One answer was 8.1 MB of JSON, about twice [the real one of three months](data-quality.md#earnings-calendar).

| Step | Took |
| --- | --- |
| The first load of the 120 captures | 42 s, and 0.23 GB of the loader's memory |
| The captures on disk, in gzip | 89 MB |
| `eodhd_raw.earnings_calendar` on disk | 144 MiB |
| `dbt build --select earnings_reports`, the whole command with its tests | 1.0 s |
| Of which the `INSERT` | 0.14 s, 136 MiB of ClickHouse's memory |
| `market_data.earnings_reports` on disk, 4,900 rows | 123 KiB |
| One company's reports, or everybody who reports in a week | 2 ms each |

At this size a year of daily captures is about 450 MiB of bronze, and the build reads all of it. A Mac cannot say how fast
the server is.

### `market_data.trading_days`

Measured on 1 January 2027 on the same Mac, with an invented calendar and 20 million invented bars. The model has about
11,300 rows, and its build is a fraction of a second. Each of its two checks against SPY scans the code and the date of
every bar: 21 ms and 3 MiB of ClickHouse's memory over 20 million, so under a second is expected for the server's 217
million. A Mac cannot say how fast the server's disk is.

### `market_data.price_gaps`

Measured on 1 January 2027 on the same Mac, with an invented calendar and 2.9 million invented prices of 504 members. The
model's build took 0.2 s and about 320 MiB of ClickHouse's memory.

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
| A price with 18 decimal places, a very large one and a volume with decimals come out as they went in | `core/tests/test_dbt.py`, in `make check` |
| A day captured twice has one row, only members on their days have any, and a row goes when the register takes it back | The same |
| Each check fails the build on its bad row | The same |
| A build sends one record, also a failed one, and nothing that is secret | The same |
| The image builds the model with nothing but ClickHouse in reach, also as the model's DAG starts it | `dbt/tests/offline.sh`, in the job `image` |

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

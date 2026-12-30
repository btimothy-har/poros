# Bronze

Bronze is what [landing](landing.md) holds, typed, in ClickHouse. Nothing is removed and nothing is corrected. It has the bars, the splits and the dividends, and no DAG loads them yet: somebody runs the commands.

## Loading

```sh
uv run --project core --env-file .env poros load bars
uv run --project core --env-file .env poros load splits
uv run --project core --env-file .env poros load dividends
```

Each loads every landed capture of its dataset that its table does not hold yet, the oldest arrival first. They need two settings, `POROS_ARCHIVE_DIR` for the archive and `POROS_CLICKHOUSE_URL` for the database, and make the tables that are not there. Without an `.env`, leave out `--env-file .env` and set them in the shell.

- **Run again, it adds nothing.** The table is the only record of what is loaded: a capture whose session and arrival are in it is not opened again. A run that stopped halfway is carried on by the next one.
- **A capture goes in whole or not at all,** in one insert.
- **One load at a time.** Two at once would both add what is missing.
- **To rebuild,** drop the table and load again.
- **An answer of `[]` has no rows,** and is no failure. It leaves no trace in the table, so each run reads it again. That is cheap: on 30 December 2026, reading, checking and parsing 2,000 invented empty captures took 0.1 seconds on a Mac, with a warm cache. The server's disk was not measured.

Each capture gets a line, and the run ends with one that counts the captures and rows it added, and the captures that were there.

### A capture that cannot be loaded

None of its rows go in. The others are loaded, and then the command fails and names each bad one with its file and the reason. It does so on every run until the loader can read that file, because landing never changes. The reasons:

- The files are damaged or missing, or the body does not match its manifest.
- The body is empty, is not JSON, or is not a list.
- A row is not an object, or has a field twice or one that is not among its dataset's.
- A field that has to be there is missing, empty or not a text, or a text has a broken character.
- A date is not a day as `YYYY-MM-DD` from 1970-01-01 to 2149-06-06.
- A number is not as its dataset sends it, or has more digits than the column holds. A price or the volume is a JSON number. A dividend's amount is a text of digits, with at most a minus sign and a point.

What has to be there:

| Dataset | Has to be there | May be null or missing |
| --- | --- | --- |
| Bars | `code`, `exchange_short_name`, `date` | The prices and the volume |
| Splits | `code`, `exchange`, `date`, `split` | Nothing |
| Dividends | `code`, `exchange`, `date`, `dividend`, `unadjustedValue`, `currency` | `declarationDate`, `recordDate`, `paymentDate`, `period` |

## The tables

One table for each dataset, with one row for each row of each capture. All three begin with the capture:

| Column | Type | Holds |
| --- | --- | --- |
| `session` | `Date` | The session that was asked for |
| `arrived_at` | `DateTime64(6, 'UTC')` | When the answer arrived |

Then come the provider's fields, under its own names.

- **`session` and `arrived_at` say which capture a row came from,** and so name its file: `bars/2027-01-04/20270105T013000.123456Z.response.gz` for bars of the session 2027-01-04 that arrived 2027-01-05 01:30:00.123456.
- **A session captured twice is there twice,** and two rows for one code both stay. Choosing is silver's job.
- **The `date` in a row need not be the session.**
- **A number's value is exact, not its spelling:** `12.3400` reads back as `12.34`.

### `bronze_bars`

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code |
| `exchange_short_name` | `LowCardinality(String)` | As the provider sent it, such as `US` |
| `date` | `Date` | The date in the row |
| `open`, `high`, `low`, `close`, `adjusted_close`, `volume` | `Nullable(Decimal(38, 18))` | The number exactly as in the file. Null when it was null or missing |

A zero, a negative number or a missing close is no error here. What real files hold is in [data quality](data-quality.md#bars).

### `bronze_splits`

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code |
| `exchange` | `LowCardinality(String)` | As the provider sent it, such as `US` |
| `date` | `Date` | The date in the row |
| `split` | `String` | The ratio as the text that was sent, such as `2.000000/1.000000`. Bronze does not read it |

### `bronze_dividends`

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code |
| `exchange` | `LowCardinality(String)` | As the provider sent it, such as `US` |
| `date` | `Date` | The date in the row |
| `dividend`, `unadjustedValue` | `Decimal(38, 18)` | The amount exactly as in the file's text |
| `currency` | `LowCardinality(String)` | Such as `USD` |
| `declarationDate`, `recordDate`, `paymentDate` | `Nullable(Date)` | Null when it was null or missing |
| `period` | `LowCardinality(Nullable(String))` | The word as sent, such as `Semiannual`. Null when it was null or missing |

## How the tables are defined

By the numbered SQL files in `core/poros/warehouse/raw/tables`, one statement each. Every load runs them all, in order, and so do the tests, through the command. So:

- **Each file has to be safe to run again,** as `CREATE TABLE IF NOT EXISTS` and `ADD COLUMN IF NOT EXISTS` are.
- **A file that has been merged is never edited,** since a table that is already there would not change. A change is the next file.

## The code

`core/poros/warehouse/raw/loading.py` holds what the loads share. `bars.py`, `splits.py` and `dividends.py` beside it each name a table and, for each of the provider's fields, the rule that reads it.

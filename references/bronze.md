# Bronze

Bronze is what [landing](landing.md) holds, typed, in ClickHouse. Nothing is removed and nothing is corrected. So far it has the bars only, and no DAG loads them yet: somebody runs the command.

## Loading

```sh
uv run --project core --env-file .env poros load bars
```

It loads every landed capture of bars that the table does not hold yet, the oldest arrival first. It needs two settings, `POROS_ARCHIVE_DIR` for the archive and `POROS_CLICKHOUSE_URL` for the database, and makes the table if it is not there. Without an `.env`, leave out `--env-file .env` and set them in the shell.

- **Run again, it adds nothing.** The table is the only record of what is loaded: a capture whose session and arrival are in it is not opened again. A run that stopped halfway is carried on by the next one.
- **A capture goes in whole or not at all,** in one insert.
- **One load at a time.** Two at once would both add what is missing.
- **To rebuild,** drop the table and load again.
- **An answer of `[]` has no rows,** so it leaves no trace in the table, and each run reads it again.

Each capture gets a line, and the run ends with one that counts the captures and rows it added, and the captures that were there.

### A capture that cannot be loaded

None of its rows go in. The others are loaded, and then the command fails and names each bad one with its file and the reason. It does so on every run until the loader can read that file, because landing never changes. The reasons:

- The files are damaged or missing, or the body does not match its manifest.
- The body is empty, is not JSON, or is not a list.
- A row is not an object, or has a field twice or one that is not among the nine.
- `code`, `exchange_short_name` or `date` is missing, empty or not a text, or has a broken character, or `date` is not a day as `YYYY-MM-DD` from 1970-01-01 to 2149-06-06.
- A price or the volume is not a JSON number, or has more digits than the column holds.

## The table `bronze_bars`

One row for each row of each capture.

| Column | Type | Holds |
| --- | --- | --- |
| `session` | `Date` | The session that was asked for |
| `arrived_at` | `DateTime64(6, 'UTC')` | When the answer arrived |
| `code` | `String` | The provider's code |
| `exchange_short_name` | `LowCardinality(String)` | As the provider sent it, such as `US` |
| `date` | `Date` | The date in the row, which need not be the session |
| `open`, `high`, `low`, `close`, `adjusted_close`, `volume` | `Nullable(Decimal(38, 18))` | The number exactly as in the file. Null when it was null or missing |

- **`session` and `arrived_at` say which capture a row came from,** and so name its file: `bars/2027-01-04/20270105T013000.123456Z.response.gz` for the session 2027-01-04 and the arrival 2027-01-05 01:30:00.123456.
- **A session captured twice is there twice,** and two rows for one code both stay. Choosing is silver's job.
- **A zero, a negative number or a missing close is no error here.** What real files hold is in [data quality](data-quality.md#bars).
- **The value is exact, not its spelling:** `12.3400` reads back as `12.34`.

## How the tables are defined

By the numbered SQL files in `core/poros/warehouse/raw/tables`, one statement each. Every load runs them all, in order, and so do the tests, through the command. So:

- **Each file has to be safe to run again,** as `CREATE TABLE IF NOT EXISTS` and `ADD COLUMN IF NOT EXISTS` are.
- **A file that has been merged is never edited,** since a table that is already there would not change. A change is the next file.

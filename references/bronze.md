# Bronze

Bronze is what [landing](landing.md) holds, typed, in ClickHouse. It is the word for this layer. Its database is `eodhd_raw`. Nothing is removed and nothing is corrected. It has the bars, the splits, the dividends, the symbol lists, the symbol changes, the news, the earnings calendar, the economic events, and the exchange's holidays and early closes. The DAG `daily` loads them on the server ([deploying](deploying.md#the-daily-load)), and a command does it by hand.

## Loading

```sh
uv run --project core --env-file .env poros load          # all eight datasets
uv run --project core --env-file .env poros load bars    # one of them, or several
```

It loads every landed capture that the dataset's table does not hold yet, the oldest arrival first. When one dataset fails, the others are still loaded, and the command fails at its end. It needs two settings, `POROS_ARCHIVE_DIR` for the archive and `POROS_CLICKHOUSE_URL` for the database, and make the tables that are not there. Without an `.env`, leave out `--env-file .env` and set them in the shell.

- **Run again, it adds nothing.** The table is the only record of what is loaded: a capture whose session and arrival are in it is not opened again. A run that stopped halfway is carried on by the next one.
- **A capture goes in whole or not at all,** in one insert. A split or a dividend with [a value that cannot be typed](#a-value-that-cannot-be-typed) is in it, without that value.
- **One load at a time.** Two at once would both add what is missing. So a load takes a lock on the archive's folder, and a second one stops at once with `another load is running, so this one did nothing`. The lock leaves no file and is gone when its load ends, however it ends. **It only works when both loads see the same folder on the same machine.** Two machines that load into one ClickHouse are not kept apart.
- **To rebuild,** empty the table with `TRUNCATE TABLE` and load again. A table that was dropped comes back too, but not always empty: where an older version left one under the old name ([going back](deploying.md#going-back-to-050)), that one is renamed into its place.
- **An answer of `[]` has no rows,** and is no failure. It leaves no trace in the table, so each run reads it again. That is cheap: on 30 December 2026, reading, checking and parsing 2,000 invented empty captures took 0.1 seconds on a Mac, with a warm cache. The server's disk was not measured.
- **An insert that is sent twice goes in once.** ClickHouse's client sends an insert again by itself when the connection closes before the answer, even when the first one had gone in. So each table remembers its last 100 inserts, and one with the same rows as one of those adds nothing (decision [46](decisions/046-bronze-drops-an-insert-that-comes-twice.md)). Two captures never have the same rows, since every row carries its capture's `session` and `arrived_at`, so a session captured twice is still there twice.
- **After you delete rows by hand, a load may say it added them and not have.** See [after a delete by hand](#after-a-delete-by-hand) before you do.

Each capture gets a line, and each dataset ends with one that counts the captures and rows it added, the values it did not type, and the captures that were there.

### A value that cannot be typed

**For every dataset but bars, the row is loaded and the value is left out** (decisions [58](decisions/058-an-odd-value-of-a-split-or-a-dividend-is-left-out.md) and [64](decisions/064-a-seat-finds-a-security-in-one-model.md)). Its column is null, or empty where it cannot be null (a code, a list, the sentiment), and the row's `untyped` says which field it was and what was written:

| In the file | In `untyped`, under the field's name |
| --- | --- |
| A text, null or a boolean | As JSON, such as `"1899-12-31"` with its quotes, or `null` |
| A number where a text belongs | The number. Its value is kept, not always its spelling |
| A list or an object | `a list or an object, which only landing has` |
| No such field, though it has to be there | An empty text |

A value cannot be typed when it breaks a rule [below](#the-reasons-and-the-rules): a missing or empty field that has to be there, a date before 1970 or that is no day, an amount with too many digits, and so on. A field that may be null or missing, and is, is not one. The command ends well, and the count is in its lines and in [the run's record](observability.md#by-load), which raises no alert. To find them:

```sql
SELECT session, arrived_at, code, date, untyped FROM eodhd_raw.dividends WHERE notEmpty(untyped);
```

**Bars have no `untyped`:** one bad value keeps out the whole capture.

### A capture that cannot be loaded

None of its rows go in. The command prints its file and the reason, loads the others, and then fails with the names of the bad ones, ten for each dataset at most.

**It fails like that on every run until the loader can read that file,** because landing never changes. On the server that is an alert every day, and it is meant to be: somebody has to look.

1. Read the reason in the log of the task `load` on Airflow's screen. The alert has only the file's name.
2. Never change or delete the file.
3. If the answer is good and the loader is too strict, as with a new field, change the loader, in a ticket. The next load takes the capture.
4. If the answer itself is bad, capture the session again with `--session`. The new capture is loaded beside it. The bad one goes on failing, so what the loader does with it needs a ticket too.

### The reasons, and the rules

A capture of any dataset is refused when, on any of its pages:

- The files are damaged or missing, or the body does not match its manifest.
- The body is empty, is not JSON, or is not a list. The earnings calendar's is an object, which has to have one list under `earnings`. For the exchange details, it has no object under `ExchangeHolidays` or `ExchangeEarlyCloseDays`.
- A row is not an object, or has a field twice or one that is not among its dataset's.

**A capture of many pages, as news are, goes in with all its pages or not at all.** The message names the page at fault, and
its row within that page.

A value breaks its rule when one of these is so. In bars it refuses the capture, and in the other datasets it is [left out](#a-value-that-cannot-be-typed):

- A field that has to be there is missing, empty or not a text, or a text has a broken character.
- A date is not a day as `YYYY-MM-DD` from 1970-01-01 to 2149-06-06.
- A `date` of an economic event is not a day and a time as `YYYY-MM-DD HH:MM:SS`, or its `updated_at` is no whole number.
- A moment of news is not one with a time zone, a list is not a list of texts, or the sentiment is not an object of numbers.
- A number is not as its dataset sends it, or has more digits than the column holds. A price or the volume is a JSON number. A dividend's amount is a text of digits, with at most a minus sign and a point.

What has to be there:

| Dataset | Has to be there | May be null or missing |
| --- | --- | --- |
| Bars | `code`, `exchange_short_name`, `date` | The prices and the volume |
| Splits | `code`, `exchange`, `date`, `split` | Nothing |
| Dividends | `code`, `exchange`, `date`, `dividend`, `unadjustedValue`, `currency` | `declarationDate`, `recordDate`, `paymentDate`, `period` |
| Symbol lists | `Code` | `Name`, `Country`, `Exchange`, `Currency`, `Type`, `Isin` |
| Symbol changes | `old_symbol`, `new_symbol` | `company_name`, `effective`, `exchange` |
| Holidays and early closes | `Date` | `Holiday`, `Type`, `EarlyClose` |
| Earnings calendar | `code` | `report_date`, `date`, `before_after_market`, `currency`, `actual`, `estimate`, `difference`, `percent` |
| Economic events | `id` | All the others |
| News | Nothing | `date`, `title`, `content`, `link`, `symbols`, `tags`, `sentiment`. A missing list is empty |

### Is a capture in a table twice?

```sh
uv run --project core --env-file .env poros load --check          # all eight datasets
uv run --project core --env-file .env poros load bars --check     # one of them
```

It counts each capture's rows in its table and in its file, and loads nothing and changes no row. Run it when you suspect a double, and once on tables that were loaded before they remembered their inserts (version 0.4.0 and before), since that only protects what is inserted from then on. It reads every file that is in a table. Parsing alone took 1.6 µs a row on a Mac, so allow ten minutes or more for 270 million rows; the server was not timed. No DAG runs it, and it sends nothing to Logfire.

- **`… 2000 rows in eodhd_raw.daily_prices, 1000 in its file`** is a capture that went in more than once, or whose rows were added by hand. Repair it as below.
- **`… not checked, …`** means there is nothing to compare with: the capture's file is missing from the archive that the command reads, or cannot be read. First see that `POROS_ARCHIVE_DIR` is the archive that was loaded.

It fails when there is either.

### After a delete by hand

A table goes on remembering an insert after its rows are deleted. So the next load prints that it added them, adds nothing, and does the same every time until 100 newer inserts have pushed it out. **Before that load, make the table forget:**

```sql
-- arrived_at is in UTC, as the check prints it.
DELETE FROM eodhd_raw.daily_prices WHERE session = '2027-01-04' AND arrived_at = '2027-01-05 01:30:00.123456';
ALTER TABLE eodhd_raw.daily_prices MODIFY SETTING non_replicated_deduplication_window = 0;
```

```sh
uv run --project core --env-file .env poros load bars
```

The load sets the window back to 100 before it inserts. Do this while no load is running. If a load already said it added the rows and they are not there, run the `ALTER` and load again. `TRUNCATE` and `DROP TABLE` make a table forget by themselves.

## The tables

They are in the database `eodhd_raw`, one for each dataset but for `exchange-details`, which has two. The dataset `bars` is in `daily_prices`, `symbol-changes` in `symbol_changes`, `earnings-calendar` in `earnings_calendar`, `economic-events` in `economic_events`, and the others have their own names. Each has one row for each row of each capture. All four begin with the capture:

| Column | Type | Holds |
| --- | --- | --- |
| `session` | `Date` | The session that was asked for |
| `arrived_at` | `DateTime64(6, 'UTC')` | When the answer arrived |

Then come the provider's fields, under its own names. All but bars end with `untyped`, a `Map(LowCardinality(String), String)` that is empty for [a row with every value typed](#a-value-that-cannot-be-typed). Null in their tables below also stands for a value that was not typed.

- **`session` and `arrived_at` say which capture a row came from,** and so name its file: `bars/2027-01-04/20270105T013000.123456Z.response.gz` for bars of the session 2027-01-04 that arrived 2027-01-05 01:30:00.123456.
- **A session captured twice is there twice,** and two rows for one code both stay. Choosing is silver's job.
- **The `date` in a row need not be the session.**
- **A number's value is exact, not its spelling:** `12.3400` reads back as `12.34`.

### `eodhd_raw.daily_prices`

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code |
| `exchange_short_name` | `LowCardinality(String)` | As the provider sent it, such as `US` |
| `date` | `Date` | The date in the row |
| `open`, `high`, `low`, `close`, `adjusted_close`, `volume` | `Nullable(Decimal(38, 18))` | The number exactly as in the file. Null when it was null or missing |

A zero, a negative number or a missing close is no error here. What real files hold is in [data quality](data-quality.md#bars).

### `eodhd_raw.splits`

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code |
| `exchange` | `LowCardinality(Nullable(String))` | As the provider sent it, such as `US` |
| `date` | `Nullable(Date)` | The date in the row |
| `split` | `Nullable(String)` | The ratio as the text that was sent, such as `2.000000/1.000000`. Bronze does not read it, and [silver](silver.md#the-adjusted-close) does |

### `eodhd_raw.dividends`

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code |
| `exchange` | `LowCardinality(Nullable(String))` | As the provider sent it, such as `US` |
| `date` | `Nullable(Date)` | The date in the row |
| `dividend`, `unadjustedValue` | `Nullable(Decimal(38, 18))` | The amount exactly as in the file's text. `unadjustedValue` is the cash as paid, which [silver](silver.md#the-adjusted-close) uses, and `dividend` is adjusted for the splits up to the fetch |
| `currency` | `LowCardinality(Nullable(String))` | Such as `USD` |
| `declarationDate`, `recordDate`, `paymentDate` | `Nullable(Date)` | Null when it was null or missing |
| `period` | `LowCardinality(Nullable(String))` | The word as sent, such as `Semiannual`. Null when it was null or missing |

### `eodhd_raw.symbols`

The symbol list tells only today's state, so its `session` is the day that it was captured, and there is one of some 50,000 rows a day.

| Column | Type | Holds |
| --- | --- | --- |
| `Code` | `String` | The provider's code, without `.US`. Empty when it could not be typed |
| `Name` | `Nullable(String)` | The company's or fund's name |
| `Country`, `Exchange`, `Currency`, `Type` | `LowCardinality(Nullable(String))` | As sent, such as `USA`, `NYSE`, `USD` and `Common Stock` |
| `Isin` | `Nullable(String)` | Mostly null ([data quality](data-quality.md#symbol-list)) |

A list can be refused like any capture. On the server it has [a task of its own](deploying.md#the-daily-load), so that holds back no price.

### `eodhd_raw.symbol_changes`

Each capture has the changes of the 30 days before it, so one change is there once for each capture that holds it.

| Column | Type | Holds |
| --- | --- | --- |
| `old_symbol`, `new_symbol` | `String` | The two codes. Empty when it could not be typed |
| `company_name` | `Nullable(String)` | As sent |
| `effective` | `Nullable(Date)` | The day of the change |
| `exchange` | `LowCardinality(Nullable(String))` | As sent |

### `eodhd_raw.news`

**Every article of every capture,** so one article is there once for each capture that holds it, changed or not. A reader takes
[`market_data.news`](silver.md#market_datanews), which keeps one.

| Column | Type | Holds |
| --- | --- | --- |
| `requested_at` | `DateTime64(6, 'UTC')` | When the capture's first page was asked for. **`toDate(requested_at, 'America/New_York') > session` is a whole day,** and otherwise it is today so far |
| `date` | `Nullable(DateTime64(6, 'UTC'))` | When the article was published |
| `title`, `content`, `link` | `Nullable(String)` | As sent, compressed with ZSTD |
| `symbols`, `tags` | `Array(String)` | As sent |
| `sentiment` | `Map(LowCardinality(String), Decimal(38, 18))` | The provider's numbers under its own names, such as `polarity`. A null one is left out, and a key that is not there reads as 0, so ask `mapContains` first |

### `eodhd_raw.earnings_calendar`

**Every row of every capture,** for every market. A capture has the report days from 30 days before its own day to 120
after it, so one period is there once for each capture that holds it, as the provider had it then. **A replay reads this
table by `arrived_at`.** A reader who wants our companies as known now takes
[`market_data.earnings_reports`](silver.md#market_dataearnings_reports).

| Column | Type | Holds |
| --- | --- | --- |
| `code` | `String` | The provider's code, with its market's ending, such as `.US` |
| `report_date` | `Nullable(Date)` | The day of the report, past or to come |
| `date` | `Nullable(Date)` | The end of the period that is reported |
| `before_after_market` | `LowCardinality(Nullable(String))` | As sent, often null |
| `currency` | `LowCardinality(Nullable(String))` | As sent |
| `actual`, `estimate`, `difference`, `percent` | `Nullable(Decimal(38, 18))` | The number exactly as in the file. A `difference` of 0 can also mean that there is [no estimate](data-quality.md#a-row-often-has-no-estimate-and-no-time-of-day) |

The answer's `type`, `description`, `from` and `to` say what was asked for, and stay in landing.

### `eodhd_raw.economic_events`

**Every row of every capture,** so one release is there once for each capture that holds it, as the provider had it then.
A replay reads this table by `arrived_at`, and a reader who wants what is known now takes
[`market_data.economic_releases`](silver.md#market_dataeconomic_releases). It has `requested_at` after the capture's two columns, as `news` has.

| Column | Type | Holds |
| --- | --- | --- |
| `id` | `String` | The provider's key of the release |
| `type` | `Nullable(String)` | The release's name |
| `category`, `importance`, `status`, `country` | `LowCardinality(Nullable(String))` | As sent |
| `date` | `Nullable(String)` | When it is due or came out, **as written,** such as `2027-01-13 13:30:00`. The provider names [no time zone](data-quality.md#a-releases-date-names-no-time-zone) |
| `period`, `comparison` | `Nullable(String)` | As sent, such as `Dec 2026` and `mom` |
| `actual`, `estimate`, `previous`, `previous_revised_from`, `change`, `change_percentage` | `Nullable(Decimal(38, 18))` | The number exactly as in the file |
| `unit`, `scale` | `LowCardinality(Nullable(String))` | As sent |
| `updated_at` | `Nullable(Int64)` | A whole number of the provider's, whose unit is not known |

On the server the news, the symbol changes, the earnings calendar and the economic events have [a task of their own](deploying.md#the-daily-news).

### `eodhd_raw.exchange_holidays` and `eodhd_raw.exchange_early_closes`

The two parts of one answer of the [exchange details](landing.md#the-exchange-details), `ExchangeHolidays` and
`ExchangeEarlyCloseDays`. The rows are the values of each object, and an empty list there has none. Every capture has the
whole calendar, so a day is there once for each capture. [`market_data.trading_days`](silver.md#market_datatrading_days)
reads the newest. The rest of the answer stays in landing.

| Column | Type | Holds |
| --- | --- | --- |
| `Date` | `Nullable(Date)` | The day |
| `Holiday` | `Nullable(String)` | Its name |
| `Type` | `LowCardinality(Nullable(String))` | As sent, such as `official` |
| `EarlyClose` | `Nullable(String)` | Only in `exchange_early_closes`: when the day closes, as the text that was sent. Bronze does not read it |

- **A capture that one of the two refuses is in neither,** for both are read before either is written.
- **A run that stops between the two is finished by the next,** which loads the one that lacks the capture.
- On the server the calendar has [a task of its own](deploying.md#the-daily-calendar).

## How the tables are defined

By the numbered SQL files in `core/poros/warehouse/raw/tables`, one statement each. Files 007 to 009 and 013 are those of [the reference tables](spine.md#the-tables). Every load and every copy of the reference tables runs them all, in order, and so do the tests, through the command. So:

- **Each file has to be safe to run again,** as `CREATE TABLE IF NOT EXISTS` and `ADD COLUMN IF NOT EXISTS` are.
- **What a merged file defines is never edited,** since a table that is already there would not change. A change is the next file.
- **Only a table's name is changed in the files themselves,** together with a line in `_MOVED` in `__init__.py` beside them, from the old name to the new. A store that has the table under its old name gets it renamed before the files run, so they find it there.

**Files 010 and 011 rewrite the changed columns of splits and dividends once,** so that they take null. ClickHouse does it at the first load or copy that runs them, and later runs do nothing. No value changes.

**A rename rewrites no row,** whatever the table's size: ClickHouse moves the table as it is, and it goes on remembering its last inserts. It happens in the first load, copy or `load --check` of the new version, and nobody has to do anything. A run that is cut off between two tables is finished by the next. When a table is there under both names, an older version ran in between, and the old one is left alone ([going back](deploying.md#going-back-to-050)).

**The files name the databases as `{eodhd_raw:Identifier}` and `{reference:Identifier}`,** which ClickHouse fills in. On the server they are `eodhd_raw` and `reference`. [Any other address](testing.md#the-databases-in-clickhouse) gives longer names. How a table gets its name is decision [49](decisions/049-a-database-is-named-for-what-it-holds.md).

## The code

`core/poros/warehouse/raw/loading.py` holds what the loads share. `bars.py`, `splits.py`, `dividends.py`, `symbols.py`, `symbol_changes.py`, `news.py`, `earnings_calendar.py` and `economic_events.py` beside it each name a table and, for each of the provider's fields, the rule that reads it.

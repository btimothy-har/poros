# The spine in ClickHouse

"The spine" is our word for what ties a price to a security and a security to a universe. In ClickHouse it is the database `reference`.

The [register](identity.md) and the [universes](universe.md) live in Postgres, where dbt cannot reach them. So `daily` copies what a model needs of them into four tables in ClickHouse, once a day. A fifth, [`provider_adjustments`](#provider_adjustments), is no copy. Three answer two questions about a bronze row: which security is it, and is that security in universe X on the row's day? The fourth says which securities there are today, for [`market_data.securities`](silver.md#market_datasecurities). The code is in `core/poros/warehouse/universe/copying.py`. Why it is like this is in decision [47](decisions/047-the-spine-is-copied-into-clickhouse.md).

**Postgres stays the truth.** The copy can be made again at any time, and nothing else writes the four.

## The query

Each member's daily prices in the universe `sp-500`, by security. [`market_data.daily_prices`](silver.md) is made by this query, over every universe that [its variable](dbt.md) names, with the newest capture of each day:

```sql
SELECT price.date, code.security_id, price.close
FROM eodhd_raw.daily_prices AS price
JOIN reference.security_codes AS code
  ON code.code = price.code
  AND code.arrived_since <= price.arrived_at AND price.arrived_at < code.arrived_until
JOIN reference.universe_members AS member
  ON member.security_id = code.security_id AND member.universe = 'sp-500'
  AND member.day_since <= price.date AND price.date < member.day_until
```

| Columns | Are | Compare them with |
| --- | --- | --- |
| `arrived_since`, `arrived_until` | Moments of capture | The row's `arrived_at`, never its `date` or `session` ([why](identity.md#moments-of-capture)) |
| `day_since`, `day_until` | Market dates | The row's `date`, the day that the row is about |

**News is the one exception:** [`market_data.news`](silver.md#which-securities-an-article-gets) compares the moments of
capture with the moment an article was published, because the provider's news mostly keeps the ticker of that day.

**ClickHouse compares a day with a moment without complaint,** so only these names tell a wrong comparison from a right one.

- **The first join resolves the row,** as `resolve` does. A row whose code was nobody's, or in doubt, has no match and drops out.
- **Without the second join, every security's rows are there,** also of one in no universe. **That is how to tell it from a member:** it has rows in `reference.security_codes` and none in `reference.universe_members`.
- **Keep the universe's name in the second join.** Without it, a security in two universes has each of its rows twice. A query over several universes has to keep one of them, as silver's model does.
- **Neither join doubles a row otherwise.** Postgres refuses a code on two securities at one moment, and a security twice in one universe on one day.
- **A misspelt universe gives no rows, and no error.**
- **Splits and dividends** are read in the same way, by their own `arrived_at` and `date`.

The sector is a `LEFT JOIN`, because there is none for the days before the first file that names one:

```sql
SELECT price.date, code.security_id, sector.sector
FROM eodhd_raw.daily_prices AS price
JOIN reference.security_codes AS code
  ON code.code = price.code
  AND code.arrived_since <= price.arrived_at AND price.arrived_at < code.arrived_until
LEFT JOIN reference.security_sectors AS sector
  ON sector.security_id = code.security_id
  AND sector.day_since <= price.date AND price.date < sector.day_until
```

Where there is none, `sector` is an empty text, or null when the setting `join_use_nulls` is on.

## The tables

| Table | Columns | A row says |
| --- | --- | --- |
| `reference.securities` | `security_id`, `code`, `code_in_doubt`, `register_known_at` | The security is admitted. It holds this code at the moment of the copy |
| `reference.security_codes` | `code`, `security_id`, `arrived_since`, `arrived_until` | In captures that arrived between these moments, the code surely was this security's |
| `reference.universe_members` | `universe`, `security_id`, `day_since`, `day_until` | The security is in the universe between these days |
| `reference.security_sectors` | `security_id`, `sector`, `day_since`, `day_until` | The security is in this sector between these days |

- **The start is included and the end is not,** as in Postgres. **What still holds ends on 2200-01-01,** and is never null.
- **`reference.securities` is today's state,** one row for each admitted security. `code` is empty when it holds none, and also while in doubt it is there, with `code_in_doubt` true, which is so when a lookup by the ID is refused. `register_known_at` is the newest moment of capture that the register knows.
- **There are no flags in the other three.** The moments of a flag that no person has closed are cut out of the code's period, so a code can have a gap, or no row at all. When a person closes the flag, the next copy gives those moments back.
- **What was taken back,** and so never held, is not copied.
- **No FIGI and no CIK is here,** and no reason of a flag. A model needs the ID and the doubt alone.
- **The days are `Date32`,** because `Date` starts in 1970, and some members have been in the S&P 500 for longer.

### `provider_adjustments`

From which moment on the provider's adjusted close of a security held the split or dividend of a day. Only
[`market_data.daily_prices`](silver.md#an-event-in-doubt) reads it, for events of the day on which old prices were fetched.

| Column | Type | Holds |
| --- | --- | --- |
| `security_id` | `Int64` | The security |
| `ex_day` | `Date` | The day of the split or dividend |
| `held_since` | `DateTime64(6, 'UTC')` | A price that arrived at this moment or later holds it, and an earlier one does not. It is a moment of `ex_day` in New York |
| `settled_at` | `DateTime64(6, 'UTC')` | When the answer was written. Of two answers the newer counts |

**It is not in Postgres, and `copy` does not touch it.** It is an answer about the provider's data and not about who a
security is. [`poros adjusted`](silver.md#the-comparison-with-the-providers-own-series) alone writes it, and can find it out again.

All five are defined by the numbered files 007 to 009, 013 and 020 in `core/poros/warehouse/raw/tables`, [as the bronze tables are](bronze.md#how-the-tables-are-defined).

## The copy

```sh
uv run --project core --env-file .env poros universe copy
```

It prints how many rows each table has. `securities` and `security_codes` have every admitted security, and most are in no universe. With 5,800 invented ones a copy took 0.1 seconds on a Mac. On the server `daily` runs it ([deploying](deploying.md#the-daily-copy)). By hand, run it when a decision or a newer list should count before the next day.

1. **It reads Postgres,** the codes with their flags in one statement, so that both are of one moment.
2. **It writes each table beside the old one,** as `reference.security_codes_new` and so on. A run that stops here has changed nothing. What it left behind is replaced by the next.
3. **It puts each new one in place of the old in one step.** A reader sees all the old rows or all the new ones, also when there are no new ones.

- **The four are not replaced in one instant.** A run that is stopped between two of them leaves, for example, today's codes with yesterday's members, until the next one. No price can go to a wrong security by it, because the codes are always of one moment, and an ID is never issued again and so means the same security in all four.
- **Two at once are kept apart by a lock in Postgres.** The second stops with `another copy is running, so this one did nothing`.
- **It needs both stores, and not the archive.** `resolve` reads the tables in Postgres alone, and so does the copy. A change that is on file and not yet in the database is [applied by the next `observe`](identity.md#when-a-file-is-written), and until then both answer without it.

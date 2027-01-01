# Silver

Silver says what is true of a security on a day, as well as the provider told us. "Silver" is the word for this layer. Its
database in ClickHouse is `market_data`, and dbt builds it from [bronze](bronze.md) and [the reference tables](spine.md): see [dbt](dbt.md). It has five tables: [`daily_prices`](#market_datadaily_prices), [`securities`](#market_datasecurities), [`news`](#market_datanews), [`earnings_reports`](#market_dataearnings_reports) and [`economic_releases`](#market_dataeconomic_releases).
Why it is like this is in decision [51](decisions/051-silver-is-built-whole-and-checked.md).

**Read it only when its last build has passed.** The checks run when the new table is already in place, so after a build that
failed them the bad rows are there to be read. The build's result says so, and nothing in the table does.
On the server that is the last run of the DAG [`market_data.daily_prices`](deploying.md#the-models-dags), and its signal comes only after a
build that passed.

## `market_data.daily_prices`

One row for each security and day that it has a price while it is a member of a universe that the model builds.

| Column | Type | Is |
| --- | --- | --- |
| `security_id` | `Int64` | [Poros's own number](identity.md) for the security, which never changes hands |
| `date` | `Date` | The day that the prices are about |
| `open`, `high`, `low`, `close` | `Nullable(Decimal(38, 18))` | The prices as the provider sent them |
| `volume` | `Nullable(Decimal(38, 18))` | The volume as sent. The provider adjusts it for later splits, so it can have decimals. It can be zero |
| `adjusted_close` | `Nullable(Decimal(38, 18))` | The provider's own adjusted close as sent. **No check covers it,** and [it can be negative](data-quality.md#adjusted_close-can-be-negative) |
| `arrived_at` | `DateTime64(6, 'UTC')` | When the capture arrived that the row is from. For the history that is long after the day |

**Nothing is ours but the ID and the choice of the row.** No price is adjusted for a split or a dividend, no missing day is
filled in, and nothing is rounded.

### Which rows are in it

- **The members of every universe that the variable `universes` in `dbt_project.yml` names,** on the days they are members.
  Those are `sp-500` and `benchmarks`, whose one member is SPY ([universes](universe.md#benchmarks)).
- **One row for a security and day,** also when the security is in two of them.
- **A row does not say which universe it is from, and not every security here may be traded.** For that, ask
  [`reference.universe_members`](spine.md#the-tables) for the universe by its name.
- **Only where the code was surely the member's** when the capture arrived, [as the spine tells it](spine.md#the-query).
- **Of a day that was captured more than once, the newest capture's row.** That goes by security: when the newest capture
  lacks the member, or arrived while its code was in doubt, the row of the capture before stays.
- **Every build starts from nothing.** When the register takes a code or a member back, its rows are gone with the next build.
- **A missing row does not say why.** The market was closed, the member was not listed yet, its code was in doubt, or the
  provider had none.

### What is checked

A row that breaks one of these fails the build, by the name of the check. Nothing is dropped or changed to pass. What the
checks take for granted about the provider is in [data quality](data-quality.md#what-silver-takes-for-granted).

| Check | Says |
| --- | --- |
| `one_row_for_each_security_and_day` | No security has two rows for a day. Two in one capture both come through, so that this finds them |
| `security_id_is_there` | The ID is there and is not 0 |
| `open_is_there_and_above_zero`, and the same for `high`, `low` and `close` | The price is not missing, zero or negative |
| `high_is_not_below_low`, `…_open`, `…_close` | The high is the highest |
| `low_is_not_above_open`, `…_close` | The low is the lowest |
| `volume_is_not_negative` | A missing volume, zero and decimals pass |

## `market_data.securities`

One row for each admitted security, **as it is today**: what a seat reads to get from a ticker to an ID, and from an ID to a
name. The seat's and the engine's users may read it. Why it is like this is in decision
[64](decisions/064-a-seat-finds-a-security-in-one-model.md).

**It is no record of an earlier day.** No replay may read it as the past: a code, a name and a universe here are those of
today, and may not have been so on the day that is replayed.

```sql
SELECT security_id, code, name, code_in_doubt FROM market_data.securities WHERE code = 'AAA';
SELECT code, name, universes FROM market_data.securities WHERE security_id = 7;
```

| Column | Type | Is |
| --- | --- | --- |
| `security_id` | `Int64` | [Poros's own number](identity.md), which a plan and a [lookup](thinking.md#looking-up-a-company) take |
| `code` | `String` | The code that it holds, also while in doubt. Empty when it holds none, as after a person closed it |
| `code_in_doubt` | `Bool` | A [flag](identity.md#flags) stands on it. A lookup by its ID is refused |
| `listed` | `Bool` | The symbol list of the row has its code |
| `name`, `type`, `exchange` | `String` | As that list has them. Empty when not listed, and while in doubt, because what the list has under the code may then be another company's |
| `universes` | `Array(String)` | The universes that it is a member of today, in New York |
| `list_arrived_at` | `Nullable(DateTime64(6, 'UTC'))` | When the symbol list arrived that the row is built from. Null without one |
| `register_known_at` | `Nullable(DateTime64(6, 'UTC'))` | The newest moment of capture that the register knew |

- **A security that is gone** is `listed = 0`. While its flag is open it is also `code_in_doubt`, and once a person closed its code, `code` is empty.
- **The list is the newest of the day that the register knows, or before,** as [an admission](identity.md#the-command) pairs them. So a newer list is never read beside an older register, and when the day's ID mapping failed, the names are a day old.
- **A code that is twice in a list** gives one row, and one of the two is taken.
- **It is built from the last copy of the register,** so a person's decision counts in it after the next copy and build.

### What is checked

| Check | Says |
| --- | --- |
| `one_row_for_each_security` | No security has two rows |
| `security_id_is_there` | The ID is there and is not 0 |
| `no_code_is_on_two_securities` | No code is on two rows |
| `a_code_in_doubt_has_no_name` | `name`, `type` and `exchange` are empty while in doubt |

## `market_data.news`

One row for each article: what a seat reads to know what was written about a company, or on some days, or about a subject.
The seat's and the engine's users may read it. Why it is like this is in decision
[71](decisions/071-the-news-has-one-row-for-each-article.md).

```sql
-- A company's news
SELECT published_at, title, link, substringUTF8(content, 1, 500)
FROM market_data.news
WHERE has(security_ids, 7) AND published_at >= '2027-01-01'
ORDER BY published_at DESC LIMIT 20;

-- A search for a word or a phrase, in any case
SELECT published_at, title, security_ids
FROM market_data.news
WHERE published_at >= '2027-01-01' AND (title ILIKE '%central bank%' OR content ILIKE '%central bank%')
ORDER BY published_at DESC LIMIT 20;
```

| Column | Type | Is |
| --- | --- | --- |
| `article_id` | `UInt64` | The article |
| `published_at` | `DateTime64(6, 'UTC')` | When the provider says the article was published |
| `first_captured_at` | `DateTime64(6, 'UTC')` | When the first capture that held it arrived. **Nothing of the row was had before** |
| `title`, `content`, `link` | `Nullable(String)` | As sent. `content` is the full text |
| `symbols` | `Array(String)` | The provider's codes that the article names, with their exchange |
| `security_ids` | `Array(Int64)` | [Poros's own numbers](identity.md) for those of them that [could be matched](#which-securities-an-article-gets), each once. It can be empty |
| `tags` | `Array(String)` | Its subjects |
| `sentiment_polarity`, `_neg`, `_neu`, `_pos` | `Nullable(Decimal(38, 18))` | The provider's own, as sent. Null where it gave none |

The table is sorted by `published_at`, so a read of some days does not read the rest. What the reads cost is in
[dbt](dbt.md#market_datanews). In `ILIKE`, `%` and `_` are wildcards, and an apostrophe in SQL is written twice.

### No replay without `first_captured_at`

**Whatever reads the past has to filter on it:** `first_captured_at <= the moment that is replayed`. `published_at` alone says
when an article came out, and not that Poros had it. A seat that reads live needs no filter: what is there is what is known.

- **Most of 2026 was fetched on 1 January 2027,** months after it was published. With the filter, a replay of 2026 sees none
  of it. That is right: Poros did not have it then. What the provider changed in those months cannot be seen either.
- **The other columns are as of the last build, not as of the article.** `security_ids` is made from what the register, the bars
  and the symbol changes say at the build.

### One article once

**Two rows of bronze are one article when they have the same link.** One without a link goes by its moment, title and text.
Every day is captured twice, as today so far and once it is over, so most articles are in bronze twice.

**The first capture that held it wins,** its text, its moment and its tickers. So a row says exactly what was had at
`first_captured_at`, and a replay that filters on it cannot see a later edit. **The cost:** a correction that the provider
makes later is in [bronze](bronze.md#eodhd_rawnews) and not in what a seat reads. So is a ticker that it adds later. Whether
it does either is [not checked](data-quality.md#not-checked-yet).

### Which securities an article gets

Only a code that ends in `.US` can be ours. **The matching is best effort, and no column says how it went.** An article that
names no admitted security, as news about the market as a whole does, has its row with `security_ids` empty. It is not put
on SPY or an index that it does not name.

| A code of an article | Gets |
| --- | --- |
| Published after the register first knew the code | Whoever held the code at that moment, as [the spine](spine.md#the-tables) has it. A gap in the register, as while a code is in doubt, gives nobody. This is the exact way |
| Published before | The first holder that the register knows for the code, and only when that security has a bar under the code on or before the article's day in New York, and no landed [symbol change](bronze.md#eodhd_rawsymbol_changes) names the code. Without any landed change, nobody |

**Every article published before 30 December 2026 was matched the second, weaker way,** because the register began then. That
is nearly all of 2026.

**How many articles get no ID on real news is not known.** Of 2,400 invented articles of a day before the register, 36 in
100 got none: 30 in 100 named nobody by how they were made, and the rest named only a code that a symbol change names. That
comes from the invented data, and is only something to hold the first real load against:

```sql
SELECT countIf(empty(security_ids)) / count() FROM market_data.news;
```

- **It can put an article on the wrong company.** The provider's news mostly keeps the ticker of the day it was published
  ([what was seen](data-quality.md#news-mostly-keeps-the-ticker-of-its-day)). A company that took a ticker over by a rename
  before symbol changes were landed has bars under it from long before, because the provider's bars are under today's
  codes. So an article about the ticker's earlier holder goes to it. Seen: of 28 articles that named the old ticker of a
  change or its new one before the change was effective, 3 named the new one. Some of those may be about the coming change
  itself. The sample is small and of forty days.
- **A renamed company's articles from before its rename do not get its ID.** They are under its old ticker, which the
  symbol change names.
- **A ticker that a new listing took over is safe:** the new company has no bar before it was listed.

### What is checked

| Check | Says |
| --- | --- |
| `no_article_is_twice` | No `article_id` has two rows |
| `no_security_id_is_zero`, `no_security_id_is_twice_in_a_row` | No ID of `security_ids` is 0, or there twice |
| `published_at_is_there`, `first_captured_at_is_there` | Neither moment is empty. A row of bronze without a moment of publication is left out |

## `market_data.earnings_reports`

One row for each of our securities and each period that it reports: what a seat reads to know when a company reports, and
who reports in some days. The seat's and the engine's users may read it. Why it is like this is in decision
[73](decisions/073-one-model-says-when-our-companies-report.md).

```sql
-- One company's report days
SELECT period_end, report_date, before_after_market, estimate, actual
FROM market_data.earnings_reports WHERE security_id = 7 ORDER BY period_end;

-- Who of a universe reports in a span of days. Without `has`, everybody
SELECT report_date, before_after_market, security_id
FROM market_data.earnings_reports
WHERE report_date BETWEEN '2027-02-01' AND '2027-02-07' AND has(universes, 'sp-500')
ORDER BY report_date, security_id;
```

| Column | Type | Is |
| --- | --- | --- |
| `security_id` | `Int64` | [Poros's own number](identity.md) for the security |
| `period_end` | `Date` | The end of the period that is reported |
| `report_date` | `Date` | The day of the report, past or to come |
| `before_after_market` | `LowCardinality(Nullable(String))` | As sent, such as `BeforeMarket`. Often null |
| `currency` | `LowCardinality(Nullable(String))` | As sent |
| `estimate`, `actual` | `Nullable(Decimal(38, 18))` | The provider's numbers as sent. `actual` is null until the calendar has it |
| `universes` | `Array(String)` | The universes that the security is a member of **today**, not on the report day |
| `first_captured_at` | `DateTime64(6, 'UTC')` | When the first capture that held the period arrived |
| `report_day_since` | `DateTime64(6, 'UTC')` | When the first capture arrived of those that have had the present report day without a change. Later than `first_captured_at` when the day has moved |
| `last_captured_at` | `DateTime64(6, 'UTC')` | When the newest capture that held the period arrived |

### What is known now, and no more

**No replay may read this table.** It says what the newest capture of each period says. A replay reads
[`eodhd_raw.earnings_calendar`](bronze.md#eodhd_rawearnings_calendar) by capture: the rows with `arrived_at` at or
before the moment that is replayed, and of those the newest.

### Which rows are in it

- **A row of bronze whose code ends in `.US` and was surely a security's when its capture arrived,**
  [as the spine tells it](spine.md#the-query). A code that is not ours, or was in doubt, has no row here and stays in
  bronze. A security keeps its periods when its code changes, and a code that changes hands gives each holder its own.
- **One without a period's end or a report day is left out.** A value that [could not be typed](bronze.md#a-value-that-cannot-be-typed) counts as none.
- **Each value is the newest capture's,** also when that one has none where an older one had it.
- **A period twice in one capture is one row,** the one with an actual number, and then with the later report day.
- **A period that newer captures no longer hold keeps its row.** The [capture](landing.md#the-earnings-calendar) starts 30
  days back, so every past report drops out of it. A report day to come whose `last_captured_at` is older than the newest
  calendar was withdrawn, or its period's end was changed, and may not be true any more.
- **The provider does not say whether a report day is confirmed or its own guess.**
- **Every build starts from nothing,** from every capture in bronze.

### What is checked

| Check | Says |
| --- | --- |
| `one_row_for_each_security_and_period` | No security has two rows for a period |
| `report_security_id_is_there` | The ID is there and is not 0 |
| `no_report_day_is_before_1970` | There is a report day, after 1 January 1970 |
| `report_first_captured_at_is_there`, `report_day_since_is_there`, `last_captured_at_is_there` | No moment is empty |

## `market_data.economic_releases`

One row for each release of the United States' economic events: what a seat reads to know that a figure such as inflation
or payrolls is due on a day, and what it was. **Every release is there,** weekly export sales and bill auctions too. The
seat's and the engine's users may read it. Why it is like this is in decision
[75](decisions/075-one-model-says-what-is-released-when.md).

```sql
-- What is due in the next 7 days. Filter by `importance` with the values that it has
SELECT release_at, name, comparison, period, importance, estimate, previous, unit, scale
FROM market_data.economic_releases
WHERE release_at >= now() AND release_at < now() + INTERVAL 7 DAY
ORDER BY release_at, name;

-- What a named release was on a day in New York
SELECT release_at, comparison, period, estimate, previous, actual, unit, scale, actual_since
FROM market_data.economic_releases
WHERE name = 'Invented Index' AND toDate(release_at, 'America/New_York') = '2027-01-13';
```

A name is not one release: the same one can come out for a monthly and a yearly `comparison`.

| Column | Type | Is |
| --- | --- | --- |
| `release_id` | `String` | The provider's key of the release |
| `name` | `Nullable(String)` | The release's name, the provider's `type` |
| `category`, `importance` | `LowCardinality(Nullable(String))` | As sent. Their values have [not been looked at](data-quality.md#not-checked-yet) |
| `period`, `comparison` | `Nullable(String)` | As sent, such as `Dec 2026` and `mom` |
| `release_at` | `Nullable(DateTime64(6, 'UTC'))` | When it is due or came out, [on an assumption](#the-time-zone-is-assumed) |
| `estimate`, `previous`, `previous_revised_from`, `actual` | `Nullable(Decimal(38, 18))` | The provider's numbers as sent. `actual` is null until the calendar has it |
| `unit`, `scale` | `LowCardinality(Nullable(String))` | As sent |
| `first_captured_at` | `DateTime64(6, 'UTC')` | When the first capture that held the release arrived |
| `has_actual_since` | `Nullable(DateTime64(6, 'UTC'))` | When the first capture arrived of those that have had an actual without a gap. Null without an actual |
| `actual_since` | `Nullable(DateTime64(6, 'UTC'))` | When the first capture arrived of those that have had **the present** actual. Later than `has_actual_since` when the figure was corrected |
| `last_captured_at` | `DateTime64(6, 'UTC')` | When the newest capture that held the release arrived |

**A figure was known from `actual_since`,** and not from `release_at`: the capture runs once a day, so a figure is here up
to a day after it came out.

### The time zone is assumed

The provider writes a day and a time, and [names no zone](data-quality.md#a-releases-date-names-no-time-zone). **The model
takes it to be UTC,** in one place: `provider_zone` at the top of `dbt/models/economic_releases.sql`.

**To see whether that holds,** take a release from the first real capture whose hour is public, such as the consumer price
index, which comes out at 08:30 in New York:

```sql
SELECT name, release_at, toTimeZone(release_at, 'America/New_York')
FROM market_data.economic_releases WHERE name ILIKE '%consumer price%' OR name ILIKE '%CPI%';
```

08:30 in the last column means that the assumption holds. 13:30 or 12:30 there means that the provider writes New York's
time, and another hour that it writes something else. Then change `provider_zone` and rebuild: bronze has what was written.

### What is known now, and no more

**No replay may read this table.** A replay reads
[`eodhd_raw.economic_events`](bronze.md#eodhd_raweconomic_events) by capture: the rows with `arrived_at` at or before the
moment that is replayed, and of those the newest of each `id`.

### Which rows are in it

- **One for each `id` that any capture held.** A row without an `id` is left out. One without a day and time that could be
  read is kept, with no `release_at`.
- **Each value is the newest capture's,** also when that one has none where an older one had it.
- **An `id` twice in one capture is one row,** the one with the higher `updated_at`.
- **A release that newer captures no longer hold keeps its row.** The [capture](landing.md#economic-events) starts 30 days
  back, so every past release drops out of it.
- **When an `id` changes its name or its day,** the row takes the new ones, and only bronze has the old. **When the provider
  gives a moved or renamed release a new `id`,** there are two rows, and the old one stays with a `last_captured_at` that
  grows old. Which of the two the provider does is [not known](data-quality.md#not-checked-yet).
- **Every build starts from nothing,** from every capture in bronze.

### What is checked

| Check | Says |
| --- | --- |
| `one_row_for_each_release` | No `id` has two rows |
| `release_first_captured_at_is_there`, `release_last_captured_at_is_there` | No such moment is empty |
| `has_actual_since_is_there_with_an_actual`, `actual_since_is_there_with_an_actual` | A row with an actual says since when |

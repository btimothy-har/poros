# Silver

Silver says what is true of a security on a day, as well as the provider told us. "Silver" is the word for this layer. Its
database in ClickHouse is `market_data`, and dbt builds it from [bronze](bronze.md) and [the reference tables](spine.md): see [dbt](dbt.md). It has seven tables: [`daily_prices`](#market_datadaily_prices), [`securities`](#market_datasecurities), [`news`](#market_datanews), [`earnings_reports`](#market_dataearnings_reports), [`economic_releases`](#market_dataeconomic_releases), [`trading_days`](#market_datatrading_days) and [`price_gaps`](#market_dataprice_gaps).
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
| `adjusted_close` | `Nullable(Decimal(38, 18))` | **Ours, as of today:** [a base times what every split and dividend since did](#the-adjusted-close). Compare two days by this one |
| `provider_adjusted_close` | `Nullable(Decimal(38, 18))` | The provider's own adjusted close as sent, so as of `arrived_at`. **No check covers it,** and [it can be negative](data-quality.md#adjusted_close-can-be-negative) |
| `adjusted_from` | `LowCardinality(String)` | The base of `adjusted_close`: `close`, `provider`, or [`provider_in_doubt`](#an-event-in-doubt) |
| `events_since` | `UInt32` | How many splits and dividends `adjusted_close` has on top of its base |
| `recent_events` | `Array(Tuple(ex_day Date, factor Decimal(38, 18), held Bool))` | For a row that starts from the provider's value, the events after its day whose ex-day is in the 14 days up to its fetch, newest first: what each multiplies the prices before it by, and whether `adjusted_close` takes the provider's value to hold it. Empty for every other row |
| `arrived_at` | `DateTime64(6, 'UTC')` | When the capture arrived that the row is from. For the history that is long after the day |

**Nothing is ours but the ID, the choice of the row and the adjusted close with the three columns that explain it.** No other
price is adjusted for a split or a dividend, and no missing day is filled in.

### The adjusted close

Why it is like this is in decision [74](decisions/074-the-adjusted-close-is-our-own.md).

`adjusted_close` is a base times the factor of each split and dividend, an event, that the base does not hold yet. The
table is built whole each day, so a new event changes every row before it at the next build.

| Event | Multiplies every row before its ex-day by |
| --- | --- |
| A split of 2 for 1 | 1/2 |
| A dividend of 1 after a close of 100 | 99/100. The close is that of the last row before the ex-day, also on a day when the security was no member |
| Both on one day | The split's factor, less the dividend over that close: the dividend is taken as paid on a new share |

**The base depends on how soon after its day the row was first fetched:**

| First fetched | `adjusted_from` | The base | Gets every event with an ex-day |
| --- | --- | --- | --- |
| Up to 7 days after its day, in New York | `close` | The row's own `close` | After its day |
| Later, which is the history | `provider` | The provider's adjusted close, as of the fetch | After the day it was fetched, and of the 14 days up to that day those that the value does not hold, [as below](#an-event-in-doubt) |

- **A day that is fetched again keeps its kind of base,** because the first capture that had the security's day decides. The
  numbers are the newest capture's.
- **The dividend is `unadjustedValue`, the cash as it was paid,** because `close` is as traded too. `dividend` beside it is
  [adjusted for later splits](data-quality.md#known-old-payments-were-all-there).
- **An event counts once,** however often its day was captured: the newest capture that has it counts, by security. Two
  different dividends of one day in one capture are added up, and two rows with one amount are taken for one.
- **Whose event it is** goes by the code at the moment its capture arrived, as for a price. One that arrived while the code was
  in doubt is missing until a person closes the flag.
- **All factors are decimals** with 36 places, and the result is rounded to 18.
- **An old row is only as right as the provider's value was on the day of its fetch.** That value was seen [wrong over a spin-off](data-quality.md#the-providers-adjusted-close-can-go-the-wrong-way-over-a-spin-off). Nothing of ours finds or corrects that.
- **It is no record of an earlier day.** It holds what came later, so a replay must not read it. From `close` and the events that had
  arrived by then, a replay can make its own.

### An event in doubt

**The provider's value of an old row need not hold every event from before its fetch.** On the morning of an ex-day it has
applied some dividends and not others, and [one was still missing six days after its ex-day](data-quality.md#the-provider-applies-some-dividends-days-after-their-ex-day). Nothing in the row says so.

So a row of the history is `provider_in_doubt` while there is an event, with its ex-day in the 14 days up to and with the day
the row was fetched, that [`reference.provider_adjustments`](spine.md#provider_adjustments) has no answer for. Until then the
event is guessed to be in the value when the row arrived after 16:00 in New York on the ex-day, and not to be when it arrived
before. With the answers the row is `provider`.

- **Each event is taken by itself.** An older one can be missing while a newer one is held.
- **14 days are as far as the daily run looks back,** and the one that was seen took more than six. An event from longer before the fetch is taken as
  held, without a word. So is every one from more than 14 days before our very first prices arrived.

**Which securities are in doubt, and by how much at most,** which is the whole of each event without an answer:

```sql
SELECT security_id, event.1 AS ex_day, count() AS rows_in_doubt,
    round(100 * abs(1 - toFloat64(any(event.2))), 2) AS percent_at_most
FROM market_data.daily_prices ARRAY JOIN recent_events AS event
WHERE (security_id, event.1) NOT IN (SELECT security_id, ex_day FROM reference.provider_adjustments)
GROUP BY security_id, ex_day ORDER BY security_id, ex_day;
```

### The comparison with the provider's own series

```sh
uv run --project core --env-file .env poros adjusted --since 2026-12-15 --at-most 150   # every event in doubt
uv run --project core --env-file .env poros adjusted --since 2027-01-04                  # 50 securities at most
```

**The first line covers the whole seam between the history and the fresh rows.** The history was fetched on 29 and 30
December 2026, and 15 December is 14 days before the first of these. It costs 1 call unit for each security. No split was captured for 15 December, so one of that day would not be known.

**It was run on the server on 1 January 2027:** 80 securities, so 80 call units, in 20 minutes. It settled 59 events, and after the next build
3 of the 62 securities in doubt were left. [Which and why, and what becomes of them,](data-quality.md#the-comparison-left-three-securities-in-doubt) is in data quality.
**It was run again on 2 January 2027,** under 0.9.1: it settled 60 events, and 2 securities are left in doubt.

It takes each security of this table that had a split or dividend on that day or later, asks the provider for the
security's own series, files the answer in [landing](landing.md#the-price-series-of-one-security), and holds ours against it. **Each
security is a real request, at 1 call unit,** and with more securities than `--at-most` nothing is asked for. Nothing
runs it on a schedule. It needs both stores, the archive and the provider's key.

| It prints | Means |
| --- | --- |
| `security 1: agrees on 5530 days` | On every day that both have |
| `security 2: differs on 12 of 5530 days, from … to …, by 0.9100% at most, on …` | By more than the rounding of the provider's four decimals, and of [its newest dividend](#a-fresh-dividend-rounded-to-3-decimals) |
| `security 3: the event of 2026-12-30 is settled for 5454 days that were fetched soon after: 0 were seen to hold it` | The answer is in `reference.provider_adjustments`. What it prints next of this security counts the answer already. **The table of prices takes it at its next build** |
| `security 3: the event of 2026-12-30 stays in doubt on 5454 days: 2 old days fit neither with it nor without it` | No answer was written, and [the guess](#an-event-in-doubt) stays |
| `… stays in doubt on 5454 days: the provider's own series does not change by it, so a person has to decide` | [As below](#a-series-that-never-takes-an-event-up) |
| `security 4: not compared, HTTP 404` | The request failed, the answer is no series, or the security has no sure code now. The others go on |

- **It ends with an error when one differs or was not compared,** and its last line counts them.
- **The two are compared on one footing.** The series is adjusted up to the provider's moment, and ours up to our newest day, so
  each is first divided by what it has on the last day that both have and that is not in doubt. Without such a day it is not compared. An event after that day makes no difference.
- **An answer says since when the provider's value held the event,** since it can be taken up while the history is
  fetched. Days that fit both ways, as with a tiny dividend on a low price, agree with any moment.
- **An agreement says that we and the provider reckon alike,** and not that either is right. [Both were seen wrong at once](data-quality.md#a-comparison-with-the-provider-cannot-find-an-error-that-both-have).
- **What a price held is read from the series alone,** and not from our own adjusted close, which rests on the guess.
- **When it cannot tell, it writes nothing and says so,** for every event in doubt of the security together. That is so when
  - the series does not change by one of them on its ex-day, or has no price on that day or none before it,
  - one is too small to be told from rounding, or no old day can tell it from another, as two dividends of the same size,
  - an old day is not in the series, or fits with no choice of the events,
  - or the old days do not all fit one moment for each event.

  What it cannot notice is a provider that contradicts itself: an old value that holds an event from more than 14 days before the fetch which its
  own series leaves out, when that one's factor equals or undoes the factor in doubt.

#### A fresh dividend, rounded to 3 decimals

The provider can first adjust by a dividend rounded to 3 decimals, and [comes to the full amount later](data-quality.md#the-provider-can-adjust-by-a-fresh-dividend-rounded-to-3-decimals). Ours
always takes the full amount. So beside the rounding of the four decimals, the command allows for what this rounding can make: 0.0005 over the close before the ex-day.

| Where | Without it |
| --- | --- |
| The step of the series on the ex-day | An event that the series holds would stay in doubt |
| An old price against the series, where either of the two can have the rounded amount and the other the full one | The old day would fit neither with the event nor without it |
| Our adjusted close against the series, for one dividend, over the close of the last day that both have | The security would be reported as differing |

**It cannot hide a missing event.** One is settled only when its whole step is more than twice what is allowed for, and else is "too small to be told
from rounding". Where the adjusted close is about the close, that takes a dividend of more than 0.0018. Two or more dividends that the provider has rounded at
one time can still be reported as a difference.

#### A series that never takes an event up

The provider's list of dividends can have one that its own adjusted series never applies. Then the series is no truth for that
event, and an old price that lacks it looks right beside it. So the command first looks whether the series itself changes by the
event's factor on its ex-day. When it does not, it writes no answer, says so, and reports the days on which ours differs: the fresh
rows before the ex-day, which have the event. **A person then decides** whether the dividend was paid. When it was and the history lacks it, the
answer is a row written by hand, with a `held_since` later than every old row's arrival:

```sql
INSERT INTO reference.provider_adjustments VALUES (7, '2026-12-24', '2027-01-01 00:00:00', now());
```

**The same words need not mean that.** At the first run on the server they came for two securities, and of neither had the series left the event out: [one step was that of the rounded
dividend, which is allowed for since, and one came a session early](data-quality.md#the-comparison-left-three-securities-in-doubt).

When the dividend was not paid, nothing takes our event out yet. The command does not read such answers, so the other events in doubt of that security need theirs by hand too.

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
- **A day without a row is a closed day or a gap,** and [`trading_days`](#market_datatrading_days) tells which. On a session,
  the security was not yet listed or not a member, its code was in doubt, or the provider had none.
  [`price_gaps`](#market_dataprice_gaps) counts a member's.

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
| `adjusted_close_is_there_and_above_zero` | Ours is not missing, zero or negative. So an old row without a provider's value fails |
| `adjusted_close_without_an_event_is_its_base` | With `events_since` at 0, ours is the row's close or the provider's value, by `adjusted_from` |
| `every_split_and_dividend_that_a_price_needs_can_be_used` | No event of a security that a row needs lacks its ratio, its amount or its day, has a zero in it, is in another currency than USD, or is one of two different splits on a day |

**An event that cannot be used makes each row before it 0,** so that no build passes with it. It is printed in the build's
output, as in `security 1 on 2027-01-05: split without a ratio`. Logfire's record has the check's name alone. One that no row
needs, such as one from before the history was fetched, or of a security in no universe, fails nothing.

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

**Of the real news of 2026, about 22 in 100 articles got no ID:** 621,516 of 798,651 have one, [as counted on the server](data-quality.md#a-year-has-about-800000-articles) on 1 January 2027. Whether each is the right one was not looked at. Of 2,400 invented articles of a day before the register, 36 in
100 got none: 30 in 100 named nobody by how they were made, and the rest named only a code that a symbol change names. To
count again:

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
takes it to be UTC,** in one place: `provider_zone` at the top of `dbt/models/economic_releases.sql`. In two real answers of
1 January 2027, releases whose hour is public fitted UTC. They were all in winter.

**To see whether that holds in summer,** take a release whose hour is public, such as the consumer price index, which comes
out at 08:30 in New York, on a day of New York's summer time. In 2027 that begins on 14 March:

```sql
SELECT name, release_at, toTimeZone(release_at, 'America/New_York')
FROM market_data.economic_releases WHERE name ILIKE '%consumer price%' OR name ILIKE '%CPI%';
```

08:30 in the last column means that the assumption holds. 09:30 on a summer day means that the provider stays five hours
ahead of New York all year, and another hour that it writes something else. Then change `provider_zone` and rebuild: bronze has what was written.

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

## `market_data.trading_days`

One row for each calendar day: whether the market traded, and when it closed. The seat's and the engine's users may read
it. It is built from the newest capture of the [exchange details](landing.md#the-exchange-details), which is the calendar
of the US exchanges as EODHD has it. Why it is like this is in decision
[72](decisions/072-the-calendar-is-one-table-of-days.md).

| Column | Type | Is |
| --- | --- | --- |
| `date` | `Date` | The day |
| `is_session` | `Nullable(Bool)` | The market trades: a weekday that is no holiday. **Null when the capture has nothing of the day's year** |
| `holiday` | `String` | The name of the holiday that closes a weekday. Empty otherwise, also on a weekend |
| `early_close` | `Bool` | The session closes before 16:00 |
| `close_known` | `Nullable(Bool)` | `closes_at` is the provider's word. **False: 16:00 is assumed, and the day may have closed early.** Null when it is no session |
| `closes_at` | `Nullable(DateTime('UTC'))` | When the session closes. Null when it is no session |
| `calendar_arrived_at` | `DateTime64(6, 'UTC')` | When the capture arrived that the calendar is from |

**Counting sessions.** The sessions after one day up to and with another, and the third session after a day:

```sql
SELECT countIf(is_session) FROM market_data.trading_days WHERE date > '2027-01-14' AND date <= '2027-01-20';

SELECT date FROM market_data.trading_days WHERE date > '2027-01-14' AND is_session ORDER BY date LIMIT 1 OFFSET 2;
```

Both step over a null `is_session` without a word. A null fails the build, so read the table only after a good one.

### Which days are in it

- **From 3 January 2005,** the first session of 2005, **to 31 December of the last year that the capture has.** A year is
  there with at least 7 holidays on weekdays: the US exchanges close for 8 or more. Years after the last such one are left
  out, and one before it that has fewer is in the table with a null `is_session`.
- **A row of the capture on a weekend changes nothing.** The provider has a second row for the day observed.
- **Every row on a weekday closes the market,** whatever its `Type`. Only `official` was seen.
- **Every build starts from nothing,** from the newest capture alone. A holiday that the provider adds late, such as a day of
  mourning, turns that day at the next build.

### Closes

- **16:00 in New York, or the early close,** which is turned into UTC for that day. So a close in summer is an hour earlier
  in UTC than one in winter. The provider's own UTC hours are fixed, and are not read.
- **A year is known when the capture lists an early close in it.** On 1 January 2027 those were 2026 to 2028. Every year
  before, and every year after, has `close_known` false.
- **An early close is read as a time from 10:00 to 15:59,** as `13:00` or `13:00:00`. Anything else leaves `closes_at` null
  and fails the build. The real ones seen are [hours and minutes](data-quality.md#the-whole-span-comes-in-one-answer).
- **A year that the provider stops listing becomes unknown again,** since only the newest capture is read. The earlier
  captures stay in bronze.

### It is no record of what was announced

The table has the calendar as it stands now, for past and coming days alike. A replay of an earlier moment would know of a
closure that was announced after it. Nothing replays yet.

### What is checked

| Check | Says |
| --- | --- |
| `no_day_is_twice` | No day has two rows |
| `no_year_of_the_calendar_lacks_its_holidays` | No `is_session` is null |
| `calendar_reaches_the_year_of_its_capture` | The table has sessions in the year in which the capture was made, so an answer that was cut short shows |
| `every_early_close_of_a_session_can_be_read` | Each session has its `closes_at` |
| `the_newest_calendar_has_every_day_and_time_typed` | No `Date` or `EarlyClose` of the newest capture is [untyped](bronze.md#a-value-that-cannot-be-typed) |
| `calendar_agrees_with_spy_lately` | Over the last 30 days that were captured, no session lacks a price of SPY, and no day that is no session has one |
| `calendar_agreed_with_spy_before` | The same for all days before. **It warns and does not fail** |

**The cross-check with SPY** is over the days from the first session that bronze has bars of to the last, whether the
calendar or a capture has them. It reads `eodhd_raw.daily_prices`, and not silver, which has SPY only once the universe of
benchmarks is loaded. **Each day that disagrees is printed** in the build's output, as in
`2027-03-02: a session without a price of SPY`. Logfire's record has the check's name alone.

- **Why the last 30 days fail the build:** a fresh disagreement means a price that did not arrive or a closure that the
  calendar lacks, and somebody has to look. A warning reaches nobody.
- **Why the older ones only warn:** nobody can put an old one right, and a build that failed for good on it would hide the
  fresh ones.
- **A failed check does not take the table back:** as for every model, [it is already in place](dbt.md#what-a-reader-sees-during-a-build).
- **On real data it found nothing:** at the first build on the server, on 1 January 2027, [every day from 2005 to 2026 agreed](data-quality.md#the-calendar-agrees-with-spys-prices-on-every-day).


## `market_data.price_gaps`

One row for each security of [`daily_prices`](#market_datadaily_prices) and session on which it has no row, although it should:
a day on which it is a member of a universe, from its first row to its last, and for one that is still a member, to the
newest day with prices. A weekend and a day that [`trading_days`](#market_datatrading_days) says is closed are no gap.

| Column | Type | Is |
| --- | --- | --- |
| `security_id` | `Int64` | The security |
| `date` | `Date` | The day without a row |
| `days_ago` | `UInt32` | How many days it lies before the newest day with prices |
| `is_session` | `Nullable(Bool)` | True for a gap. **Null when the calendar does not say** whether the day was a session: the row is kept, so that such a day is not taken for a closed one |

- **A member that stopped trading** while its universe's list still has it is counted on every session from then on, until
  [the list is corrected](universe.md).
- **A security with no row at all** is not in it.

### What is checked

| Check | Says |
| --- | --- |
| `no_gap_is_twice` | No security and day has two rows |
| `no_security_lacks_a_session_lately` | No row of the last 7 days. The build's output names the day and the security's ID |

An older gap is only counted: nobody may be able to fill it. Its DAG starts once the prices and the calendar are built, so
it does not run on a day on which either failed.

**What a failure of `no_security_lacks_a_session_lately` does, and does not do:**

- The table is built and stays readable, and nothing else waits for it. The prices' build is not failed.
- [The alert for a failed run](observability.md#a-run-failed) fires for each build, so each day while a gap is within the 7
  days. [The alert for no good run](observability.md#no-good-daily-run-in-26-hours) does not count this model.

**What ends it:**

- **For a member that stopped trading:** correcting [its universe's list](universe.md), which is a file and a deploy.
- **For a hole in what the provider sent:** the 7 days passing, or, when the provider has the row by then, somebody fetching
  that day again by hand: `poros capture bars --session <day>` ([deploying](deploying.md) says how a command is run on the
  server). It is a new capture of the whole market. The next `daily` loads it, and the models are built again. Nothing does
  this by itself.

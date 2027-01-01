# Landing

Landing is where every provider response is kept, unchanged. `poros capture` writes it, and a seat's [lookup](#fundamentals) and [`poros adjusted`](#the-price-series-of-one-security) do too. The capture reads a response's content for three things only: whether [the key is in it](#what-counts-as-a-capture), where [an answer of many pages](#a-capture-of-many-pages) ends, and whether [the earnings calendar](#the-earnings-calendar) is one. Everything downstream is rebuilt from it, so its layout is fixed for good.

```sh
uv run --project core --env-file .env poros capture --missing                    # every dataset, every session not here yet
uv run --project core --env-file .env poros capture bars --missing               # the same, for one dataset
uv run --project core --env-file .env poros capture --missing --last 10          # only the last 10 weekdays, and 10 days of news
uv run --project core --env-file .env poros capture bars --missing --before-last 10    # only what is older than those
uv run --project core --env-file .env poros capture bars --session 2027-01-04    # one session, also when it is here already
uv run --project core --env-file .env poros capture symbols --session 2027-01-05 # today in New York: the only day this one takes
```

## Keeping it up to date

`--missing` fetches each weekday from `POROS_CAPTURE_START` (2005-01-03 unless set) up to the day before today in New York that has no capture yet, and then [today's state](#todays-state) of the datasets that have no past. [News](#news) goes by calendar days, and is wanted of today too. Two jobs on the server use it ([deploying](deploying.md#the-dags)): `daily` with `--last 10` for every dataset, and `backfill`, started by hand, with `--before-last 10` for one.

- **Landing is the only memory.** Each run works out what is missing from the folders, so a run that stopped halfway is carried on by the next one.
- **The newest session comes first,** then backwards. Within a session, the datasets go in the order of [the list](#datasets). Today's state comes after all sessions, with today's news before the ID mapping. The past days of news come last.
- **`POROS_CAPTURE_MAX_REQUESTS` caps the requests of one run,** and each page counts as one. A run that reaches it ends without an error, unless it is inside a capture of many pages: that one fails, after its first page when the rest cannot fit. [A day of news](#news) is not begun when it might not fit. Unless it is set, there is no limit. The caps of the two jobs are in [their DAGs](deploying.md#the-dags), and are no setting of the server.
- **A failure ends its part of the run,** and the command fails at its end, with every message. The sessions are one part, each dataset of today's state is a part of its own, and so are today's news and the past days of news. So a failed session stops the other sessions but not today's state, which could not be had tomorrow. What had landed stays.
- **Holidays are asked for too,** since capture has no calendar. The answer is landed like any other, and so is an empty one.
- **A session that has a capture is never fetched again by `--missing`,** whatever the answer held. `--session` does fetch it again, and adds another pair.

Each capture gets a line, and a run that isn't stopped by a failure ends with one like `landed 3, sessions still missing: 0 of bars, 1 of splits, 1 of dividends`. With `--last` or `--before-last` it counts only the sessions that they leave. Days of news count as sessions here.

### Today's state

`symbols`, `symbol-changes`, `earnings-calendar`, `economic-events`, `exchange-details` and `id-mapping` have no past: the provider only says how things are now.

- **Their session is the day in New York on which the run began,** weekends included. A run that passes midnight keeps the day it began with.
- **That day is not a trading day whose data they hold.** `bars` of a session are fetched the day after it or later, and today's state on the day itself. The manifest says when it was known.
- **`--missing` asks for them once a day,** when today has no capture yet. A day that was missed stays missing, and nothing asks for it again.
- **`--before-last` leaves them out,** and so does `backfill`.
- **`--session` takes only today for them,** and adds another capture. Any other day is refused before a request.

### News

`news` has a past for every calendar day, weekends too, and today so far is wanted besides. Why it is like this: decision [54](decisions/054-the-whole-markets-news-is-captured-every-day.md).

- **Its session is the day that was asked for,** as `from` and `to` alike. `--last 10` means the last 10 calendar days before today in New York, and `--before-last 10` all before them.
- **Today so far lands once a day,** when today has no capture yet. `--before-last` leaves it out. `--session` with today's date adds another.
- **A past day is missing until it has a capture that was begun after the day had ended in New York.** So a day has two captures as a rule: one from the morning of the day, and one from the day after. To tell them apart, compare `requested_at` in the manifest with the session. What was known at a moment is in the captures that arrived before it.
- **Which day an article belongs to is the provider's choice,** and the time zone of its days is not documented. [What was seen](data-quality.md#a-days-articles-carry-times-of-one-day-in-utc) suggests UTC and does not prove it. New York's day ends 4 or 5 hours after UTC's, so a day that is over in New York is over in both.
- **The pages are asked for in the order in which articles entered the provider's database,** with `direction=1`, one right after the other. An article that enters meanwhile comes last, so it cannot push another one from page to page. It is on the last page, or missing if it entered after that. This rests on the provider's word for that order. An article that is taken out just then would move the later ones up, and one of them could be missed. Nothing would show that.
- **A page with fewer than 1,000 articles is the last.** There is no total. When the last page is full, an empty one follows it.
- **A day of 10,000 articles or more fails** with `the day has 10000 rows or more, the provider's limit for one day, so it cannot be had whole`. Nothing of it lands. The other days still do, and the command fails at its end. `--missing` asks for it again each time, for 10 requests.
- **A day is only begun while the run has 10 requests left,** the most that it can take. So the cap never cuts a day, and a run with a cap below 10 lands no news and ends without an error.

**The articles are the provider's, and its terms forbid passing them on.** No text, title or link of one goes into this repository, a pull request or a ticket.

### Fundamentals

`fundamentals` is never captured by `poros capture`. One request about one security is made when [a seat looks it up](thinking.md#looking-up-a-company), at any time of day. Why: decision [63](decisions/063-fundamentals-are-looked-up-not-captured.md).

- **Its folders are securities, by Poros's own ID,** and not sessions. The name of the files is the moment of arrival, as everywhere.
- **The answer is landed whole,** whatever part the seat asked for.
- **It is not in `DATASETS`,** which the daily run and the loaders go through. It is a `SecurityDataset` beside them, in the same file.
- **Nothing loads it,** and it has no table in ClickHouse.

```text
fundamentals/
  7/                                               the security's ID
    20270105T150000.123456Z.response.gz
    20270105T150000.123456Z.manifest.json
```

### The price series of one security

`price-series` is never captured by `poros capture` either. [`poros adjusted`](silver.md#the-comparison-with-the-providers-own-series)
asks for it when somebody runs that command: one request for each security, at 1 call unit. It is a `SecurityDataset` like
`fundamentals`, its folders are securities in the same way, and nothing loads it. Every run asks anew, because the answer is as of
its own moment.

## Layout

A capture of one response is two files under `POROS_ARCHIVE_DIR`, side by side:

```text
bars/                                              dataset
  2027-01-04/                                      session that was asked for
    20270105T013000.123456Z.response.gz            the response
    20270105T013000.123456Z.manifest.json          its manifest
```

- The name both files share is the moment the response arrived, in UTC to the microsecond. It has a fixed width, so names sort in order of time.
- `.response.gz` is a response's body in gzip, unchanged. Compression that HTTP itself applied to the transfer has been undone. The body may be empty or not JSON: it is what the provider said.
- Files are never overwritten, changed or deleted. Fetching a session again adds another capture.
- The folder `identity` is no dataset. It has the [register of security IDs](identity.md#the-files).

### A capture of many pages

`id-mapping`, `news` and `economic-events` answer in pages, one request each. All pages of one run are one capture, with one manifest:

```text
id-mapping/
  2027-01-05/                                      the day in New York on which the run began
    20270105T131500.123456Z.0001.response.gz       the first page, as received
    20270105T131500.123456Z.0002.response.gz       the second
    …
    20270105T131500.123456Z.manifest.json          one manifest, which lists the pages
```

- **The shared name is the moment the last page arrived.**
- **Nothing is written before all pages are there.** They wait in memory, so a capture that fails at a middle page leaves no file, and the next run starts at the first page.
- **Poros counts the offsets itself** and never follows an answer's link to the next page. For `id-mapping`, the `meta.total` of the newest page says when to stop. For `news`, [a page that is not full](#news) does, and so for `economic-events`.
- **A page of `news` or `economic-events` fails the capture** when it is no JSON list, or has more rows than were asked for.
- **A page of `id-mapping` fails the capture** when it is no page at all, when it is another page than the one asked for, or when it has not as many rows as its total implies. So a gap cannot count as whole.
- **The pages of `id-mapping` are fetched over about a quarter of an hour,** and the provider could change its data in between. Each page holds its own total. A total that changed does not fail the capture.

## What counts as a capture

**Only a manifest makes a capture.** It is written last, after every response is safely on disk. A `.response.gz` without one was left by a run that stopped: treat it as not there, and leave it. The same goes for names that start with a dot and end in `.tmp`.

Only an answer of HTTP 200 is landed. A refused request or a failed connection leaves nothing, and the command fails.

**An answer that holds the key is never landed.** The capture fails with `the answer holds the key`. EODHD takes its key in the address, so an answer that repeats its own address would hold it.

## Manifest

**Look at `manifest_version` first.** Version 1 is a capture of one response, version 2 one of many pages, and version 3 one response about one security. `id-mapping` and `news` have version 2, `fundamentals` and `price-series` version 3, and every other dataset version 1.

### Version 1, one response

```json
{
  "manifest_version": 1,
  "poros_version": "0.1.0",
  "dataset": "bars",
  "request": {
    "provider": "eodhd",
    "path": "/eod-bulk-last-day/US",
    "params": {
      "date": "2027-01-04",
      "fmt": "json"
    }
  },
  "requested_at": "2027-01-05T01:29:58.654321Z",
  "arrived_at": "2027-01-05T01:30:00.123456Z",
  "content_sha256": "…",
  "content_bytes": 59
}
```

| Field | Meaning |
| --- | --- |
| `manifest_version` | Version of this format, an integer |
| `poros_version` | Version of the `poros` package that wrote the capture |
| `dataset` | The dataset, the same as its folder |
| `request` | The provider, the path below its API's address, and the parameters. Never the key, nor the full address |
| `requested_at` | When the request was made, UTC |
| `arrived_at` | When the whole response had arrived, UTC. The same moment as the file name |
| `content_sha256` | SHA-256 of the uncompressed response, in lower-case hex |
| `content_bytes` | Size of the uncompressed response |

### Version 2, many pages

```json
{
  "manifest_version": 2,
  "poros_version": "0.3.1",
  "dataset": "id-mapping",
  "request": {
    "provider": "eodhd",
    "path": "/id-mapping"
  },
  "requested_at": "2027-01-05T13:00:04.654321Z",
  "arrived_at": "2027-01-05T13:15:00.123456Z",
  "pages": [
    {
      "response": "20270105T131500.123456Z.0001.response.gz",
      "params": {
        "page[limit]": "1000",
        "page[offset]": "0",
        "filter[ex]": "US"
      },
      "requested_at": "2027-01-05T13:00:04.654321Z",
      "arrived_at": "2027-01-05T13:00:11.123456Z",
      "content_sha256": "…",
      "content_bytes": 96000
    }
  ]
}
```

The fields mean what they do in version 1, with these differences:

| Field | Meaning |
| --- | --- |
| `requested_at`, `arrived_at` | When the first page was requested, and when the last had arrived. The second is the moment in the file names |
| `pages` | One entry for each page, in order: its file in the same folder, and its own parameters, times, hash and size |

### Version 3, one security

It is version 1 with one field more, `security_id`, an integer: the security that was asked about, the same as the folder. The `path` has the provider's code that it had then, as in `/fundamentals/AAA.US`.

## Reading it

From Python, use `poros.warehouse.capture`:

```python
from django.conf import settings

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import captures, load

for capture in captures(settings.ARCHIVE_DIR, DATASETS["bars"]):
    content = load(capture)
```

- `captures` lists a dataset's captures in the order they arrived, oldest first, across all sessions. It reads only folder and file names. Each has a `session`, an `arrived_at`, and the paths `response` and `manifest`.
- `load` returns the uncompressed bytes of a capture of one response. It raises `LandingError` when they do not match `content_sha256`.
- `requested_at` returns when a capture's first request was made, from its manifest. For `news` it tells today so far from a whole day.
- `load_pages` returns a list with the bytes of each page, in order, for a capture of many. It checks each page's hash the same way. Such a capture has no file at `response`, and `load` refuses it.
- `security_captures` lists the captures of one security in the same way, as in `security_captures(settings.ARCHIVE_DIR, FUNDAMENTALS, 7)`, and `load` reads one. The last that arrived before a moment is what was known then.

**For bars, splits and dividends, the session is what was asked for, not what the rows are.** Every weekday is asked for, holidays included, and EODHD can answer a day without trading with another day's rows. So a loader has to check the date in each row, and may find the same rows under two sessions.

## Datasets

The list is in `core/poros/warehouse/capture/datasets.py`. Another dataset is one more entry there, and its name can never change once it has landed something.

| Dataset | Request | Holds |
| --- | --- | --- |
| `bars` | EODHD `/eod-bulk-last-day/US` with `date` and `fmt=json` | The whole US market's daily bars for one session |
| `splits` | The same, with `type=splits` | The whole US market's splits for one session |
| `dividends` | The same, with `type=dividends` | The whole US market's dividends for one session, [field by field](#a-dividend) below |
| `symbols` | EODHD `/exchange-symbol-list/US` with `fmt=json` | [Today's state](#todays-state): every US code that is listed now, about 50,000 rows, [field by field](#who-is-who) below |
| `symbol-changes` | EODHD `/symbol-change-history` with `from` 30 days before today, `to` today, and `fmt=json` | The codes that were replaced by another in those days. Captures overlap, so that a change the provider adds late is still caught |
| `earnings-calendar` | EODHD `/calendar/earnings` with `from` 30 days before today, `to` 120 days after it, `fmt=json`, and no `symbols` | [Today's state](#todays-state): the report days of every market's companies in those days, [as below](#the-earnings-calendar) |
| `economic-events` | EODHD `/economic-events` with `country=US`, `from` 30 days before today, `to` 60 days after it, `limit=1000`, `offset` and `fmt=json` | [Today's state](#todays-state): the economic releases of the United States in those days, [as below](#economic-events) |
| `exchange-details` | EODHD `/exchange-details/US` with `from` 2005-01-01, `to` 31 December of the eighth year after today's, and `fmt=json` | [Today's state](#todays-state): the exchange's holidays and early closes as the provider has them today, [as below](#the-exchange-details) |
| `id-mapping` | EODHD `/id-mapping` with `filter[ex]=US`, `page[limit]=1000` and `page[offset]` | Today's state: the identifiers of every US code, live and delisted, about 111,000 rows in 111 pages |
| `news` | EODHD `/news` with `from` and `to` both the day, `limit=1000`, `offset`, `direction=1` and `fmt=json`, and no ticker | The [news](#news) of the whole market for one calendar day, with the full text, [field by field](#an-article) below |
| `fundamentals` | EODHD `/fundamentals/{code}.US` with `fmt=json`, 10 call units | What the provider says today of one company or fund, when [a seat asked](#fundamentals): one JSON object of named sections |
| `price-series` | EODHD `/eod/{code}.US` with `from=2005-01-01` and `fmt=json`, 1 call unit | The daily prices of one security up to now, with the provider's adjusted close of each day as it stands at that moment, when [somebody compares](#the-price-series-of-one-security): a JSON list with `date`, `open`, `high`, `low`, `close`, `adjusted_close` and `volume`. From the provider's page. The command could read the real answers of 1 January 2027 |

A dataset with a past that is added later is missing for every session that landed before it. `--missing` fetches that dataset alone for them, and leaves what is there.

What has been seen in these files, and what has not been checked, is in [data quality](data-quality.md).

### A dividend

The answer is a JSON list with one object for each dividend whose `date` is the session. This is what one real answer held, on 30 December 2026, for a session in December 2026:

| Field | Holds |
| --- | --- |
| `code` | The provider's code |
| `exchange` | `US`. Bars call this field `exchange_short_name` |
| `date` | The session |
| `dividend` | A decimal with five places, as a string |
| `currency` | Such as `USD` |
| `unadjustedValue` | A decimal with ten places, as a string |
| `declarationDate` | A date, or null, as in about four rows of five |
| `recordDate`, `paymentDate` | A date, or null, as in about half of the rows |
| `period` | A word such as `Semiannual`, or null, as in about four rows of five |

**A day without any dividend** lands like any other, as a capture whose response is the empty list, `[]`. That is assumed from how splits answer. No such day has been asked for yet.

### The earnings calendar

One request gives every market's rows. The provider only tells how the calendar stands now, so a report day that was moved cannot be had again as it stood. The 30 days before today bring what was reported and late corrections of it, and the 120 days after it the report days to come. It is [loaded into ClickHouse](bronze.md#eodhd_rawearnings_calendar), and of our companies [a model](silver.md#market_dataearnings_reports) says when each reports.

The answer is one object with `type`, `description`, `from`, `to` and `earnings`, a list of rows. In a row: `code`, `report_date`, `date` (the period's end), `before_after_market`, `currency`, `actual`, `estimate`, `difference` and `percent`. [What was seen](data-quality.md#earnings-calendar) of them.

- **An answer that is no object with a list of rows under `earnings` is not landed.** The capture fails with `the answer is not a list of rows`.
- **An answer that was cut short cannot be told from a whole one.** It gives no total and no pages, and it is [not known](data-quality.md#not-checked-yet) whether the provider cuts a long one.

### Economic events

The releases of figures for the United States, such as prices or payrolls: what is scheduled and what came out. In a row:
`id`, `type` (the release's name), `category`, `importance`, `status`, `country`, `date`, `period`, `comparison`,
`actual`, `estimate`, `previous`, `previous_revised_from`, `change`, `change_percentage`, `unit`, `scale` and
`updated_at`. The numbers are JSON numbers. [What was seen](data-quality.md#economic-events) of them. It is
[loaded into ClickHouse](bronze.md#eodhd_raweconomic_events), and
[a model](silver.md#market_dataeconomic_releases) says what is released when.

**The window is 30 days back and 60 ahead.**

- **Back,** because a figure can be corrected after it came out, and a day whose run failed has to be had later. The
  earnings calendar and the symbol changes go back as far.
- **Ahead,** because the provider's schedule ended about six weeks on when a year was asked for. 60 days leaves room for a
  longer one, and days that have no release yet add no rows.
- **Not longer,** because one answer holds 2,000 rows at most. A month had 636 releases, and the window had
  [1,154 in the first capture on the server](data-quality.md#the-window-of-the-capture-has-more-than-one-page-and-the-second-one-works).

**The answer comes in [pages](#a-capture-of-many-pages) of 1,000,** a plain list without a total, and the provider's page
gives `offset` as 1,000 at most. So a second page is asked for when the first is full, and no third. **When both are full**
the capture fails with `the answer has 2000 rows or more, …` and lands nothing, and the other datasets still do. Then the
window has to be cut.

### The exchange details

One request gives the whole calendar, from 2005 to some years ahead. The provider only tells how it stands now: a closure that is decided late, as a day of mourning, is there from the day the provider adds it. It is [loaded into ClickHouse](bronze.md#eodhd_rawexchange_holidays-and-eodhd_rawexchange_early_closes), and [`market_data.trading_days`](silver.md#market_datatrading_days) is built from it.

- **The request spans 31 years,** which one real request of 1 Jan 2027 [got in one answer](data-quality.md#the-whole-span-comes-in-one-answer). A provider that refuses it fails the capture, which holds back nothing else. One that cuts the answer short cannot be told from a whole one here, and the [model's checks](silver.md#market_datatrading_days) say so.
- **The width is one line** of `datasets.py`: `since` and `years_ahead`.
- **The answer is landed without a look at it,** like the others.

One object, as five real calls showed on 1 January 2027:

| Field | Holds |
| --- | --- |
| `ExchangeHolidays` | An object keyed `"0"`, `"1"`, … of `{Date, Holiday, Type}`, all texts. `Type` was always `official`. It reached back to 2005 and ahead to 2035 at least, with 9 to 12 rows a year, one-off closures among them. Some rows fall on a weekend, beside a second row for the day observed |
| `ExchangeEarlyCloseDays` | The same, with `EarlyClose`, a text of hours and minutes, without seconds. Five rows in all, for 2026 to 2028, and none for an earlier year |
| `TradingHours` | `Open`, `Close`, `WorkingDays`, and `OpenUTC` and `CloseUTC`, which are fixed, and so wrong in summer |
| `Timezone` | `America/New_York` |
| `Code`, `Name`, `Country`, `Currency`, `OperatingMIC`, `isOpen`, `ActiveTickers`, `UpdatedTickers`, `PreviousDayUpdatedTickers` | Not read |

### Who is who

What real answers held on 30 December 2026. The register of security IDs reads `symbols` and `id-mapping` ([identity](identity.md#the-commands)). `symbols` and `symbol-changes` are also [loaded into ClickHouse](bronze.md#eodhd_rawsymbols), and of the changes the [news model](silver.md#which-securities-an-article-gets) makes use.

| Dataset | Form | Fields |
| --- | --- | --- |
| `symbols` | A JSON list | `Code`, `Name`, `Country`, `Exchange`, `Currency`, `Type`, `Isin`. All text, and `Isin` is mostly null |
| `symbol-changes` | A JSON list | `old_symbol`, `new_symbol`, `company_name`, `effective`, `exchange` |
| `id-mapping` | An object with `meta` (`total`, `limit`, `offset`, all numbers), `data` (the rows) and `links` (`next`, null on the last page) | In a row: `symbol`, which ends in `.US`, `isin`, `figi`, `lei`, `cusip`, `cik`. Each is text or null |

### An article

Each page is a JSON list with one object for each article. Seen on 31 December 2026, in two days of December 2026. It is [loaded into ClickHouse](bronze.md#eodhd_rawnews), and a seat reads [a model of it](silver.md#market_datanews).

| Field | Holds |
| --- | --- |
| `date` | When it was published, with `+00:00`. [Often only to the minute](data-quality.md#a-third-of-the-times-are-to-the-minute-or-coarser) |
| `title`, `content`, `link` | Text. `content` is the full article |
| `symbols`, `tags` | Lists: the provider's codes, with their exchange, and its subjects |
| `sentiment` | An object with `neg`, `neu`, `pos` and `polarity`, all numbers |

**There is no ID.** The model takes two with the same link for [one article](silver.md#one-article-once).

## Where it can live

The folder has to be on a file system with hard links, as Linux and macOS disks have. A finished file gets its name through one, which fails when the name is taken.

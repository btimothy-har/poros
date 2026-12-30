# Landing

Landing is where every provider response is kept, unchanged. `poros capture` writes it and reads a response's content for two things only: whether [the key is in it](#what-counts-as-a-capture), and where [an answer of many pages](#a-capture-of-many-pages) ends. Everything downstream is rebuilt from it, so its layout is fixed for good.

```sh
uv run --project core --env-file .env poros capture --missing                    # every dataset, every session not here yet
uv run --project core --env-file .env poros capture bars --missing               # the same, for one dataset
uv run --project core --env-file .env poros capture --missing --last 10          # only the last 10 weekdays
uv run --project core --env-file .env poros capture bars --missing --before-last 10    # only what is older than those
uv run --project core --env-file .env poros capture bars --session 2027-01-04    # one session, also when it is here already
uv run --project core --env-file .env poros capture symbols --session 2027-01-05 # today in New York: the only day this one takes
```

## Keeping it up to date

`--missing` fetches each weekday from `POROS_CAPTURE_START` (2005-01-03 unless set) up to the day before today in New York that has no capture yet, and then [today's state](#todays-state) of the datasets that have no past. Two jobs on the server use it ([deploying](deploying.md#the-dags)): `daily` with `--last 10` for every dataset, and `backfill`, started by hand, with `--before-last 10` for one.

- **Landing is the only memory.** Each run works out what is missing from the folders, so a run that stopped halfway is carried on by the next one.
- **The newest session comes first,** then backwards. Within a session, the datasets go in the order of [the list](#datasets). Today's state comes after all sessions.
- **`POROS_CAPTURE_MAX_REQUESTS` caps the requests of one run,** and each page counts as one. A run that reaches it ends without an error, unless it is inside a capture of many pages: that one fails, after its first page when the rest cannot fit. Unless it is set, there is no limit. The caps of the two jobs are in [their DAGs](deploying.md#the-dags), and are no setting of the server.
- **A failure ends its part of the run,** and the command fails at its end, with every message. The sessions are one part, and each dataset of today's state is a part of its own. So a failed session stops the other sessions but not today's state, which could not be had tomorrow. What had landed stays.
- **Holidays are asked for too,** since capture has no calendar. The answer is landed like any other, and so is an empty one.
- **A session that has a capture is never fetched again by `--missing`,** whatever the answer held. `--session` does fetch it again, and adds another pair.

Each capture gets a line, and a run that isn't stopped by a failure ends with one like `landed 3, sessions still missing: 0 of bars, 1 of splits, 1 of dividends`. With `--last` or `--before-last` it counts only the sessions that they leave.

### Today's state

`symbols`, `symbol-changes` and `id-mapping` have no past: the provider only says how things are now.

- **Their session is the day in New York on which the run began,** weekends included. A run that passes midnight keeps the day it began with.
- **That day is not a trading day whose data they hold.** `bars` of a session are fetched the day after it or later, and today's state on the day itself. The manifest says when it was known.
- **`--missing` asks for them once a day,** when today has no capture yet. A day that was missed stays missing, and nothing asks for it again.
- **`--before-last` leaves them out,** and so does `backfill`.
- **`--session` takes only today for them,** and adds another capture. Any other day is refused before a request.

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

`id-mapping` answers in pages, one request each. All pages of one run are one capture, with one manifest:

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
- **Poros counts the offsets itself** and never follows the answer's link to the next page. The `meta.total` of the newest page says when to stop.
- **A page fails the capture** when it is no page at all, when it is another page than the one asked for, or when it has not as many rows as its total implies. So a gap cannot count as whole.
- **The pages are fetched over about a quarter of an hour,** and the provider could change its data in between. Each page holds its own total. A total that changed does not fail the capture.

## What counts as a capture

**Only a manifest makes a capture.** It is written last, after every response is safely on disk. A `.response.gz` without one was left by a run that stopped: treat it as not there, and leave it. The same goes for names that start with a dot and end in `.tmp`.

Only an answer of HTTP 200 is landed. A refused request or a failed connection leaves nothing, and the command fails.

**An answer that holds the key is never landed.** The capture fails with `the answer holds the key`. EODHD takes its key in the address, so an answer that repeats its own address would hold it.

## Manifest

**Look at `manifest_version` first.** Version 1 is a capture of one response, and version 2 one of many pages. Every dataset but `id-mapping` has version 1.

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
- `load_pages` returns a list with the bytes of each page, in order, for a capture of many. It checks each page's hash the same way. Such a capture has no file at `response`, and `load` refuses it.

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
| `id-mapping` | EODHD `/id-mapping` with `filter[ex]=US`, `page[limit]=1000` and `page[offset]` | Today's state: the identifiers of every US code, live and delisted, about 111,000 rows in 111 pages |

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

### Who is who

What real answers held on 30 December 2026. The register of security IDs reads `symbols` and `id-mapping` ([identity](identity.md#the-commands)). Nothing reads `symbol-changes` yet.

| Dataset | Form | Fields |
| --- | --- | --- |
| `symbols` | A JSON list | `Code`, `Name`, `Country`, `Exchange`, `Currency`, `Type`, `Isin`. All text, and `Isin` is mostly null |
| `symbol-changes` | A JSON list | `old_symbol`, `new_symbol`, `company_name`, `effective`, `exchange` |
| `id-mapping` | An object with `meta` (`total`, `limit`, `offset`, all numbers), `data` (the rows) and `links` (`next`, null on the last page) | In a row: `symbol`, which ends in `.US`, `isin`, `figi`, `lei`, `cusip`, `cik`. Each is text or null |

## Where it can live

The folder has to be on a file system with hard links, as Linux and macOS disks have. A finished file gets its name through one, which fails when the name is taken.

# Landing

Landing is where every provider response is kept, unchanged. `poros capture` writes it and never reads a response's content. Everything downstream is rebuilt from it, so its layout is fixed for good.

```sh
uv run --project core --env-file .env poros capture --missing                    # every dataset, every session not here yet
uv run --project core --env-file .env poros capture bars --missing               # the same, for one dataset
uv run --project core --env-file .env poros capture bars --session 2027-01-04    # one session, also when it is here already
```

## Keeping it up to date

`--missing` is the daily job ([deploying](deploying.md)) and the history fill in one. It fetches each weekday from `POROS_CAPTURE_START` (2005-01-03 unless set, and always in the daily job) up to the day before today in New York that has no capture yet.

- **Landing is the only memory.** Each run works out what is missing from the folders, so a run that stopped halfway is carried on by the next one.
- **The newest session comes first,** then backwards. Within a session, the datasets go in the order of [the list](#datasets).
- **`POROS_CAPTURE_MAX_REQUESTS` caps one run.** A run that reaches it ends without an error. Unless it is set, there is no limit. The daily job's cap is in [its DAG](deploying.md#the-dag), and is no setting of the server.
- **A failure stops the run,** and the command fails. What had landed stays.
- **Holidays are asked for too,** since capture has no calendar. The answer is landed like any other, and so is an empty one.
- **A session that has a capture is never fetched again by `--missing`,** whatever the answer held. `--session` does fetch it again, and adds another pair.

Each capture gets a line, and a run that isn't stopped by a failure ends with one like `landed 3, sessions still missing: 0 of bars, 1 of splits`.

## Layout

One response is two files under `POROS_ARCHIVE_DIR`, side by side:

```text
bars/                                              dataset
  2027-01-04/                                      session that was asked for
    20270105T013000.123456Z.response.gz            the response
    20270105T013000.123456Z.manifest.json          its manifest
```

- The name both files share is the moment the response arrived, in UTC to the microsecond. It has a fixed width, so names sort in order of time.
- `.response.gz` is the response's body in gzip, unchanged. Compression that HTTP itself applied to the transfer has been undone. The body may be empty or not JSON: it is what the provider said.
- Files are never overwritten, changed or deleted. Fetching a session again adds another pair.

## What counts as a capture

**Only a manifest makes a capture.** It is written last, after the response is safely on disk. A `.response.gz` without one was left by a run that stopped: treat it as not there, and leave it. The same goes for names that start with a dot and end in `.tmp`.

Only an answer of HTTP 200 is landed. A refused request or a failed connection leaves nothing, and the command fails.

## Manifest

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
- `load` returns the uncompressed bytes. It raises `LandingError` when they do not match `content_sha256`.

**The session is what was asked for, not what the rows are.** Every weekday is asked for, holidays included, and EODHD can answer a day without trading with another day's rows. So a loader has to check the date in each row, and may find the same rows under two sessions.

## Datasets

The list is in `core/poros/warehouse/capture/datasets.py`. Another dataset is one more entry there, and its name can never change once it has landed something.

| Dataset | Request | Holds |
| --- | --- | --- |
| `bars` | EODHD `/eod-bulk-last-day/US` with `date` and `fmt=json` | The whole US market's daily bars for one session |
| `splits` | The same, with `type=splits` | The whole US market's splits for one session |

## Where it can live

The folder has to be on a file system with hard links, as Linux and macOS disks have. A finished file gets its name through one, which fails when the name is taken.

import math
import time
from argparse import ArgumentParser
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import version
from typing import Any
from zoneinfo import ZoneInfo

import logfire
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import DATASETS, Dataset
from poros.warehouse.capture.landing import Page, captures, land, land_pages
from poros.warehouse.providers import eodhd

_NEW_YORK = ZoneInfo("America/New_York")
_SATURDAY = 5


class Command(BaseCommand):
    help = "Fetch datasets from their provider, and land each response unchanged."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "dataset", nargs="?", choices=DATASETS, help="every dataset, when left out"
        )
        sessions = parser.add_mutually_exclusive_group(required=True)
        sessions.add_argument(
            "--session",
            type=date.fromisoformat,
            help="one day of one dataset, YYYY-MM-DD, also when it has landed before. A dataset"
            " without a past takes only today in New York",
        )
        sessions.add_argument(
            "--missing",
            action="store_true",
            help="every weekday up to yesterday in New York that has not landed, newest first, and"
            " today's state of the datasets without a past",
        )
        weekdays = parser.add_mutually_exclusive_group()
        weekdays.add_argument(
            "--last", type=_count, metavar="N", help="with --missing: only the last N weekdays"
        )
        weekdays.add_argument(
            "--before-last",
            type=_count,
            metavar="N",
            help="with --missing: only what is older than the last N weekdays, nothing of today",
        )
        parser.add_argument(
            "--job", default="by hand", help="the job that this run is, for its records in Logfire"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        name, session = options["dataset"], options["session"]
        last, before_last = options["last"], options["before_last"]
        # Taken once, so that a run that passes midnight keeps its day.
        today = datetime.now(_NEW_YORK).date()
        self._requests_left: float = math.inf
        _configure_logfire()
        with _recorded(
            "capture run", job=options["job"], missing=options["missing"], landed=0
        ) as run:
            if name and DATASETS[name].today_only and (before_last or session not in (None, today)):
                raise CommandError(
                    f"{name} has no past: it can only be asked for {today}, today in New York"
                )
            if options["missing"]:
                datasets = [DATASETS[name]] if name else list(DATASETS.values())
                if before_last:
                    datasets = [dataset for dataset in datasets if not dataset.today_only]
                self._capture_missing(datasets, slice(before_last, last), today, run)
            elif last or before_last:
                raise CommandError("--last and --before-last need --missing")
            elif name:
                self._capture(DATASETS[name], session, run)
            else:
                raise CommandError("--session needs a dataset")

    def _capture_missing(
        self, datasets: list[Dataset], wanted: slice, today: date, run: dict[str, Any]
    ) -> None:
        """Landing is the only memory: what is missing is read from its folders each time.

        `wanted` picks from the weekdays, of which the newest is the first.
        """
        if settings.CAPTURE_MAX_REQUESTS is not None:
            self._requests_left = settings.CAPTURE_MAX_REQUESTS
        yesterday = today - timedelta(days=1)
        age = (yesterday - settings.CAPTURE_START).days
        days = [yesterday - timedelta(days=back) for back in range(age + 1)]
        weekdays = [day for day in days if day.weekday() < _SATURDAY][wanted]
        landed = {
            (dataset.name, capture.session)
            for dataset in datasets
            for capture in captures(settings.ARCHIVE_DIR, dataset)
        }
        with_past = [dataset for dataset in datasets if not dataset.today_only]
        # A failure ends its own part only. A past session can still be had tomorrow, and today's
        # state cannot, so neither may keep the other from landing.
        parts = [
            [(dataset, session) for session in weekdays for dataset in with_past],
            *([(dataset, today)] for dataset in datasets if dataset.today_only),
        ]
        missing = [
            [
                (dataset, session)
                for dataset, session in part
                if (dataset.name, session) not in landed
            ]
            for part in parts
        ]

        due = Counter(dataset.name for part in missing for dataset, _ in part)
        left = run["still_missing"] = {dataset.name: due[dataset.name] for dataset in datasets}
        failures = []
        for part in missing:
            try:
                for dataset, session in part:
                    if self._requests_left < 1:
                        break
                    self._capture(dataset, session, run)
                    left[dataset.name] -= 1
            except CommandError as error:
                failures.append(str(error))
        if failures:
            raise CommandError("; ".join(failures))

        still = ", ".join(f"{count} of {name}" for name, count in left.items())
        self.stdout.write(f"landed {run['landed']}, sessions still missing: {still}")

    def _capture(self, dataset: Dataset, session: date, run: dict[str, Any]) -> None:
        with _recorded(
            "capture", job=run["job"], dataset=dataset.name, session=session.isoformat()
        ) as record:
            if dataset.page_size is None:
                record["bytes"] = self._fetch_and_land(dataset, session)
            else:
                pages = self._fetch_pages(dataset, session, dataset.page_size)
                record["bytes"] = self._land_pages(dataset, session, pages)
                record["pages"] = len(pages)
        run["landed"] += 1

    def _fetch_and_land(self, dataset: Dataset, session: date) -> int:
        """Return the size of the response."""
        name = f"{dataset.name} for {session}"
        page = self._fetch(dataset, dataset.params_for(session), name)
        capture = land(
            settings.ARCHIVE_DIR,
            dataset,
            session,
            params=page.params,
            requested_at=page.requested_at,
            arrived_at=page.arrived_at,
            content=page.content,
        )
        self.stdout.write(f"{name}: {len(page.content)} bytes in {capture.response}")
        return len(page.content)

    def _fetch_pages(self, dataset: Dataset, session: date, size: int) -> list[Page]:
        """Return every page, or fail. They are kept in memory, so a failure leaves no file."""
        pages: list[Page] = []
        offset = total = 0
        while not pages or offset < total:
            name = f"{dataset.name} for {session}, page {len(pages) + 1}"
            page = self._fetch(dataset, dataset.params_for(session, offset), name)
            try:
                total = eodhd.total_rows(page.content, offset=offset, limit=size)
            except eodhd.EodhdError as error:
                raise CommandError(f"{name}: {error}") from error
            pages.append(page)
            offset += size
            to_come = math.ceil((total - offset) / size)
            if to_come > self._requests_left:
                raise CommandError(
                    f"{name}: {to_come} pages are still to come, "
                    f"more than the requests that this run has left ({self._requests_left})"
                )
        return pages

    def _land_pages(self, dataset: Dataset, session: date, pages: list[Page]) -> int:
        """Return the size of all responses together."""
        capture = land_pages(settings.ARCHIVE_DIR, dataset, session, pages)
        size = sum(len(page.content) for page in pages)
        self.stdout.write(
            f"{dataset.name} for {session}: {size} bytes in {len(pages)} pages, "
            f"listed in {capture.manifest}"
        )
        return size

    def _fetch(self, dataset: Dataset, params: dict[str, str], name: str) -> Page:
        """Make one request. `name` is what an error calls it."""
        self._requests_left -= 1
        requested_at = datetime.now(UTC)
        try:
            content = eodhd.fetch(
                dataset.path,
                params,
                base_url=settings.EODHD_BASE_URL,
                api_key=settings.EODHD_API_KEY,
            )
        except eodhd.EodhdError as error:
            raise CommandError(f"{name}: {error}") from error
        return Page(params, requested_at, datetime.now(UTC), content)


def _count(text: str) -> int:
    count = int(text)
    if count < 1:
        raise ValueError(text)
    return count


def _configure_logfire() -> None:
    """Send this process's records when there is a token. No automatic tracing is switched on."""
    logfire.configure(
        send_to_logfire=bool(settings.LOGFIRE_TOKEN),
        token=settings.LOGFIRE_TOKEN or None,
        service_name="poros",
        service_version=version("poros"),
        environment=settings.LOGFIRE_ENVIRONMENT,
        console=False,
        metrics=False,
        inspect_arguments=False,
        # Logfire takes the word "session" for a login's, and would blank out the trading day.
        scrubbing=logfire.ScrubbingOptions(
            callback=lambda match: match.value if match.pattern_match[0] == "session" else None
        ),
    )


@contextmanager
def _recorded(name: str, **fields: Any) -> Iterator[dict[str, Any]]:
    """Send one record when the block ends, however it ends, with the fields it has by then.

    It is not a Logfire span, which would attach an exception with its traceback and its causes.
    """
    started = time.monotonic()
    fields["result"] = "failed"
    try:
        yield fields
        fields["result"] = "ok"
    except CommandError as error:
        fields["error"] = str(error)
        raise
    except BaseException as error:
        # Only the command's own messages are known to be safe to send.
        fields["error"] = type(error).__name__
        raise
    finally:
        fields["seconds"] = round(time.monotonic() - started, 3)
        logfire.log("info" if fields["result"] == "ok" else "error", name, fields)

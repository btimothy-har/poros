import math
from argparse import ArgumentParser
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import DATASETS, Dataset
from poros.warehouse.capture.landing import Page, captures, land, land_pages, requested_at
from poros.warehouse.management.records import configure_logfire, recorded
from poros.warehouse.providers import eodhd

_NEW_YORK = ZoneInfo("America/New_York")
_SATURDAY = 5


class _DayOverLimitError(CommandError):
    """The provider does not give all of one day, or of one answer. What else is due can still be
    had."""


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
            " today's state of the datasets without a past. For news every calendar day, and today",
        )
        days = parser.add_mutually_exclusive_group()
        days.add_argument(
            "--last",
            type=_count,
            metavar="N",
            help="with --missing: only the last N weekdays, or calendar days for news",
        )
        days.add_argument(
            "--before-last",
            type=_count,
            metavar="N",
            help="with --missing: only what is older than --last N takes, nothing of today",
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
        configure_logfire()
        with recorded(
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

        `wanted` picks from the days that a dataset goes by, of which the newest is the first.
        """
        if settings.CAPTURE_MAX_REQUESTS is not None:
            self._requests_left = settings.CAPTURE_MAX_REQUESTS
        yesterday = today - timedelta(days=1)
        age = (yesterday - settings.CAPTURE_START).days
        every_day = [yesterday - timedelta(days=back) for back in range(age + 1)]
        weekdays = [day for day in every_day if day.weekday() < _SATURDAY]
        by_weekday = [d for d in datasets if not (d.today_only or d.every_day)]
        by_day = [dataset for dataset in datasets if dataset.every_day]
        # What is older than the last days has nothing of today.
        of_today = [d for d in datasets if d.today_only or d.every_day] if not wanted.start else []
        # A failure ends its own part only. A past session can still be had tomorrow, and today's
        # state cannot, so neither may keep the other from landing. The past that has many pages
        # comes last, so that it cannot use up the requests that today's state needs.
        parts = [
            [(dataset, session) for session in weekdays[wanted] for dataset in by_weekday],
            *([(dataset, today)] for dataset in of_today),
            *([(dataset, session) for session in every_day[wanted]] for dataset in by_day),
        ]
        landed = {
            dataset.name: _landed(
                dataset, {day for part in parts for asked, day in part if asked is dataset}, today
            )
            for dataset in datasets
        }
        missing = [
            [(dataset, session) for dataset, session in part if session not in landed[dataset.name]]
            for part in parts
        ]

        due = Counter(dataset.name for part in missing for dataset, _ in part)
        left = run["still_missing"] = {dataset.name: due[dataset.name] for dataset in datasets}
        failures = []
        for part in missing:
            for dataset, session in part:
                # Whoever may need more pages than are left is not begun, since a day is all its
                # pages or nothing.
                if self._requests_left < (dataset.most_pages or 1):
                    break
                try:
                    self._capture(dataset, session, run)
                except _DayOverLimitError as error:
                    failures.append(str(error))
                except CommandError as error:
                    failures.append(str(error))
                    break
                else:
                    left[dataset.name] -= 1
        if failures:
            raise CommandError("; ".join(failures))

        still = ", ".join(f"{count} of {name}" for name, count in left.items())
        self.stdout.write(f"landed {run['landed']}, sessions still missing: {still}")

    def _capture(self, dataset: Dataset, session: date, run: dict[str, Any]) -> None:
        with recorded(
            "capture", job=run["job"], dataset=dataset.name, session=session.isoformat()
        ) as record:
            if dataset.page_size is None:
                record["bytes"] = self._fetch_and_land(dataset, session)
            else:
                if dataset.most_pages is None:
                    pages = self._fetch_pages(dataset, session, dataset.page_size)
                else:
                    pages = self._fetch_until_not_full(
                        dataset, session, dataset.page_size, dataset.most_pages
                    )
                record["bytes"] = self._land_pages(dataset, session, pages)
                record["pages"] = len(pages)
        run["landed"] += 1

    def _fetch_and_land(self, dataset: Dataset, session: date) -> int:
        """Return the size of the response."""
        name = f"{dataset.name} for {session}"
        page = self._fetch(dataset, dataset.params_for(session), name)
        if dataset.rows_under is not None:
            try:
                eodhd.check_rows_under(page.content, dataset.rows_under)
            except eodhd.EodhdError as error:
                raise CommandError(f"{name}: {error}") from error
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

    def _fetch_until_not_full(
        self, dataset: Dataset, session: date, size: int, most: int
    ) -> list[Page]:
        """Return every page of an answer without a total, or fail, as `_fetch_pages` does."""
        pages: list[Page] = []
        while len(pages) < most:
            name = f"{dataset.name} for {session}, page {len(pages) + 1}"
            page = self._fetch(dataset, dataset.params_for(session, len(pages) * size), name)
            try:
                rows = eodhd.listed_rows(page.content, limit=size)
            except eodhd.EodhdError as error:
                raise CommandError(f"{name}: {error}") from error
            pages.append(page)
            if rows < size:
                return pages
        # Without a past it is today's whole window that is asked for, and not a day.
        asked, what = ("answer", "one answer") if dataset.today_only else ("day", "one day")
        raise _DayOverLimitError(
            f"{dataset.name} for {session}: the {asked} has {most * size} rows or more, the"
            f" provider's limit for {what}, so it cannot be had whole"
        )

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


def _landed(dataset: Dataset, wanted: set[date], today: date) -> set[date]:
    """Return which of these days have landed.

    A past day of a dataset that also lands today so far counts only when it was asked for after
    that day had ended.
    """
    return {
        capture.session
        for capture in captures(settings.ARCHIVE_DIR, dataset)
        if capture.session in wanted
        and (
            not dataset.every_day
            or capture.session == today
            or requested_at(capture).astimezone(_NEW_YORK).date() > capture.session
        )
    }


def _count(text: str) -> int:
    count = int(text)
    if count < 1:
        raise ValueError(text)
    return count

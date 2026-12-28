from argparse import ArgumentParser
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import DATASETS, Dataset
from poros.warehouse.capture.landing import captures, land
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
            help="one trading day of one dataset, YYYY-MM-DD, also when it has landed before",
        )
        sessions.add_argument(
            "--missing",
            action="store_true",
            help="every weekday up to yesterday in New York that has not landed, newest first",
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        name, session = options["dataset"], options["session"]
        if options["missing"]:
            self._capture_missing([DATASETS[name]] if name else list(DATASETS.values()))
        elif name:
            self._capture(DATASETS[name], session)
        else:
            raise CommandError("--session needs a dataset")

    def _capture_missing(self, datasets: list[Dataset]) -> None:
        """Landing is the only memory: what is missing is read from its folders each time."""
        yesterday = datetime.now(_NEW_YORK).date() - timedelta(days=1)
        age = (yesterday - settings.CAPTURE_START).days
        days = [yesterday - timedelta(days=back) for back in range(age + 1)]
        weekdays = [day for day in days if day.weekday() < _SATURDAY]
        landed = {
            (dataset.name, capture.session)
            for dataset in datasets
            for capture in captures(settings.ARCHIVE_DIR, dataset)
        }
        missing = [
            (dataset, session)
            for session in weekdays
            for dataset in datasets
            if (dataset.name, session) not in landed
        ]

        fetched = missing[: settings.CAPTURE_MAX_REQUESTS]
        for dataset, session in fetched:
            self._capture(dataset, session)

        left = Counter(dataset.name for dataset, _ in missing[len(fetched) :])
        still = ", ".join(f"{left[dataset.name]} of {dataset.name}" for dataset in datasets)
        self.stdout.write(f"landed {len(fetched)}, sessions still missing: {still}")

    def _capture(self, dataset: Dataset, session: date) -> None:
        params = {"date": session.isoformat(), **dataset.params}
        requested_at = datetime.now(UTC)
        try:
            content = eodhd.fetch(
                dataset.path,
                params,
                base_url=settings.EODHD_BASE_URL,
                api_key=settings.EODHD_API_KEY,
            )
        except eodhd.EodhdError as error:
            raise CommandError(f"{dataset.name} for {session}: {error}") from error
        capture = land(
            settings.ARCHIVE_DIR,
            dataset,
            session,
            params=params,
            requested_at=requested_at,
            arrived_at=datetime.now(UTC),
            content=content,
        )
        self.stdout.write(
            f"{dataset.name} for {session}: {len(content)} bytes in {capture.response}"
        )

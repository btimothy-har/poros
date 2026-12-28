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
        _configure_logfire()
        with _recorded("capture run", missing=options["missing"], landed=0) as run:
            if options["missing"]:
                self._capture_missing([DATASETS[name]] if name else list(DATASETS.values()), run)
            elif name:
                self._capture(DATASETS[name], session, run)
            else:
                raise CommandError("--session needs a dataset")

    def _capture_missing(self, datasets: list[Dataset], run: dict[str, Any]) -> None:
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

        due = Counter(dataset.name for dataset, _ in missing)
        left = run["still_missing"] = {dataset.name: due[dataset.name] for dataset in datasets}
        for dataset, session in missing[: settings.CAPTURE_MAX_REQUESTS]:
            self._capture(dataset, session, run)
            left[dataset.name] -= 1

        still = ", ".join(f"{count} of {name}" for name, count in left.items())
        self.stdout.write(f"landed {run['landed']}, sessions still missing: {still}")

    def _capture(self, dataset: Dataset, session: date, run: dict[str, Any]) -> None:
        with _recorded("capture", dataset=dataset.name, session=session.isoformat()) as record:
            record["bytes"] = self._fetch_and_land(dataset, session)
        run["landed"] += 1

    def _fetch_and_land(self, dataset: Dataset, session: date) -> int:
        """Return the size of the response."""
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
        return len(content)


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

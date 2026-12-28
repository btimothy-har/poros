from argparse import ArgumentParser
from datetime import UTC, date, datetime
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import land
from poros.warehouse.providers import eodhd


class Command(BaseCommand):
    help = "Fetch one dataset for one session from its provider, and land the response unchanged."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("dataset", choices=DATASETS)
        parser.add_argument(
            "--session", type=date.fromisoformat, required=True, help="the trading day, YYYY-MM-DD"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        dataset, session = DATASETS[options["dataset"]], options["session"]
        params = {"date": session.isoformat(), **dataset.params}
        requested_at = datetime.now(UTC)
        try:
            content = eodhd.fetch(dataset.path, params, api_key=settings.EODHD_API_KEY)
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

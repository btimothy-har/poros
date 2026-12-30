from argparse import ArgumentParser
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.client import Client
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, captures
from poros.warehouse.raw import bars
from poros.warehouse.raw.tables import create_tables


class Command(BaseCommand):
    help = "Load every landed capture that ClickHouse does not hold yet. Run one load at a time."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("dataset", choices=["bars"])

    def handle(self, *_args: Any, **options: Any) -> None:
        name = options["dataset"]
        landed = captures(settings.ARCHIVE_DIR, DATASETS[name])
        loaded = added = 0
        failed = []
        with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
            create_tables(client)
            held = bars.held(client)
            missing = [
                capture for capture in landed if (capture.session, capture.arrived_at) not in held
            ]
            for capture in missing:
                try:
                    count = _load(client, capture)
                except bars.UnloadableError as error:
                    failed.append(f"{capture.response}: {error}")
                    continue
                loaded += count > 0
                added += count
                self.stdout.write(f"{name} for {capture.session}: {count} rows")
        self.stdout.write(
            f"loaded {loaded} captures of {name} with {added} rows, "
            f"{len(landed) - len(missing)} of {len(landed)} in {settings.ARCHIVE_DIR} were there"
        )
        if failed:
            raise CommandError("\n".join([f"{len(failed)} captures not loaded:", *failed]))


def _load(client: Client, capture: Capture) -> int:
    """Return how many rows it had. They are let go of here, before the next capture is read."""
    rows = bars.read(capture)
    if rows:
        bars.insert(client, rows)
    return len(rows)

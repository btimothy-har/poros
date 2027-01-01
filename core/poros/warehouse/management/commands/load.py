import fcntl
import os
from argparse import ArgumentParser
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import ClickHouseError
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, captures
from poros.warehouse.management.records import clickhouse_failed, configure_logfire, recorded
from poros.warehouse.raw import (
    bars,
    dividends,
    earnings_calendar,
    economic_events,
    exchange_details,
    news,
    splits,
    symbol_changes,
    symbols,
)
from poros.warehouse.raw.loading import Table, UnloadableError
from poros.warehouse.raw.tables import EODHD_RAW, create_tables, move_old_tables

# The tables of each dataset. Most answers go into one.
_TABLES = {
    "bars": (bars.TABLE,),
    "splits": (splits.TABLE,),
    "dividends": (dividends.TABLE,),
    "symbols": (symbols.TABLE,),
    "symbol-changes": (symbol_changes.TABLE,),
    "news": (news.TABLE,),
    "earnings-calendar": (earnings_calendar.TABLE,),
    "economic-events": (economic_events.TABLE,),
    "exchange-details": (exchange_details.HOLIDAYS, exchange_details.EARLY_CLOSES),
}
_NAMED = 10  # captures that an error names. Each one's reason is printed when it is met.


class Command(BaseCommand):
    help = "Load every landed capture that ClickHouse does not hold yet. One load runs at a time."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "datasets", nargs="*", choices=list(_TABLES), help="all of them, when left out"
        )
        parser.add_argument(
            "--check",
            action="store_true",
            help="load nothing, and name the captures with more rows in a table than their file",
        )
        parser.add_argument(
            "--job", default="by hand", help="the job that this run is, for its record in Logfire"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        names = list(dict.fromkeys(options["datasets"])) or list(_TABLES)
        if options["check"]:
            self._check(names)
            return
        configure_logfire()
        with (
            recorded(
                "load run",
                job=options["job"],
                captures=dict.fromkeys(names, 0),
                rows=dict.fromkeys(names, 0),
                untyped=dict.fromkeys(names, 0),
            ) as run,
            _only_load(settings.ARCHIVE_DIR),
        ):
            # One dataset's failure does not keep the others from loading.
            failures = [failure for name in names for failure in self._load_missing(name, run)]
            if failures:
                raise CommandError("; ".join(failures))

    def _check(self, names: list[str]) -> None:
        """Compare each capture's rows in its table with its file. No row changes, but
        tables that still have an old name are renamed first, or there would be nothing to read."""
        more, unchecked = 0, 0
        try:
            with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
                move_old_tables(client)
                for name, table in [(which, t) for which in names for t in _TABLES[which]]:
                    held = table.rows_held(client)
                    landed = {
                        (capture.session, capture.arrived_at): capture
                        for capture in captures(settings.ARCHIVE_DIR, DATASETS[name])
                    }
                    for key, count in sorted(held.items()):
                        session, arrived_at = key
                        which = (
                            f"{name} for {session}, arrived_at {arrived_at:%Y-%m-%d %H:%M:%S.%f}"
                        )
                        try:
                            expected = table.rows_landed(landed[key]) if key in landed else None
                            why = "it is not in the archive"
                        except UnloadableError as error:
                            expected, why = None, str(error)
                        if expected is None:
                            unchecked += 1
                            self.stderr.write(f"{which}: not checked, {why}")
                            continue
                        if count > expected:
                            more += 1
                            self.stderr.write(
                                f"{which}: {count} rows in {EODHD_RAW}.{table.name}, "
                                f"{expected} in its file"
                            )
                    self.stdout.write(f"checked {len(held)} captures of {name}")
        except ClickHouseError as error:
            raise CommandError(
                f"not checked: ClickHouse failed ({type(error).__name__})"
            ) from error
        if more or unchecked:
            raise CommandError(
                f"{more} captures with more rows than their file, {unchecked} not checked"
            )

    def _load_missing(self, name: str, run: dict[str, Any]) -> list[str]:
        """Return what went wrong, in words that are safe to send: no address, and nothing that
        the provider or ClickHouse said."""
        tables = _TABLES[name]
        landed = captures(settings.ARCHIVE_DIR, DATASETS[name])
        failures = []
        refused = []
        try:
            with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
                create_tables(client)
                held = [(table, table.held(client)) for table in tables]
                missing = [
                    (capture, lacking)
                    for capture in landed
                    if (
                        lacking := [
                            table
                            for table, keys in held
                            if (capture.session, capture.arrived_at) not in keys
                        ]
                    )
                ]
                for capture, lacking in missing:
                    try:
                        count, untyped = _load(client, lacking, capture)
                    except UnloadableError as error:
                        # Of many pages there is no file at `response`: the bad page is named,
                        # or the manifest when no one page is at fault.
                        whole = capture.manifest if tables[0].paged else capture.response
                        file = error.file or whole
                        refused.append((capture, file))
                        self.stderr.write(f"{file}: {error}")
                        continue
                    run["captures"][name] += count > 0
                    run["rows"][name] += count
                    run["untyped"][name] += untyped
                    odd = f", {untyped} values not typed" if untyped else ""
                    self.stdout.write(f"{name} for {capture.session}: {count} rows{odd}")
            self.stdout.write(
                f"loaded {run['captures'][name]} captures of {name} with {run['rows'][name]} rows "
                f"and {run['untyped'][name]} values not typed, "
                f"{len(landed) - len(missing)} of {len(landed)} in {settings.ARCHIVE_DIR} "
                "were there"
            )
        except ClickHouseError as error:
            failures.append(f"{name} not loaded: {clickhouse_failed(error)}")
        if refused:
            files = [f"{name}/{capture.session}/{file.name}" for capture, file in refused[:_NAMED]]
            more = [f"and {len(refused) - _NAMED} more"] if len(refused) > _NAMED else []
            failures.append(f"{len(refused)} captures not loaded: {', '.join([*files, *more])}")
        return failures


@contextmanager
def _only_load(archive_dir: Path) -> Iterator[None]:
    """Two loads at once would both add what is missing, so the second one is refused.

    The lock is on the archive's folder itself, which leaves no file there, and the system takes it
    back however the process ends. It holds between containers of one machine that mount the folder.
    """
    if not archive_dir.exists():  # Nothing has landed, so there is nothing to add twice.
        yield
        return
    folder = os.open(archive_dir, os.O_RDONLY)
    try:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise CommandError("another load is running, so this one did nothing") from error
        yield
    finally:
        os.close(folder)


def _load(client: Client, tables: list[Table], capture: Capture) -> tuple[int, int]:
    """Return how many rows it had for these tables, and how many of their values were not typed.
    All are read before any goes in, so that a capture that one table refuses is in none. The rows
    are let go of here, before the next capture is read."""
    read = [(table, table.read(capture)) for table in tables]
    for table, rows in read:
        if rows:
            table.insert(client, rows)
    return sum(len(rows) for _, rows in read), sum(table.untyped_in(rows) for table, rows in read)

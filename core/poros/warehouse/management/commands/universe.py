from argparse import ArgumentParser
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.exceptions import ClickHouseError
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import Error as PostgresError

from poros.warehouse.identity.changes import ChangesError
from poros.warehouse.management.records import clickhouse_failed, configure_logfire, recorded
from poros.warehouse.universe.copying import CopyRunningError, copy
from poros.warehouse.universe.loading import Loaded, OlderFileError, load
from poros.warehouse.universe.member_file import MemberFile, MemberFileError, find, read


class Command(BaseCommand):
    help = "The universes: load a file of members, print its codes, or copy all to ClickHouse."

    def add_arguments(self, parser: ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)
        for action, help_ in (
            ("load", "start the members that a file lists, and end those that it no longer does"),
            ("codes", "print the codes of a file, one a line, for `poros identity admit --file`"),
        ):
            actions.add_parser(action, help=help_).add_argument(
                "file", metavar="FILE", help="a path, or the name of a list that Poros has"
            )
        copy_ = actions.add_parser(
            "copy", help="copy the members, their sectors and all codes to ClickHouse"
        )
        copy_.add_argument(
            "--job", default="by hand", help="the job that this run is, for its record in Logfire"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        if options["action"] == "copy":
            configure_logfire()
            with recorded("copy run", job=options["job"]) as run:
                self._copy(run)
            return
        try:
            file = read(find(options["file"]))
            if options["action"] == "codes":
                for row in file.rows:
                    self.stdout.write(row.code)
                return
            loaded = load(file)
        except (MemberFileError, OlderFileError, ChangesError) as error:
            raise CommandError(str(error)) from error
        self._tell(file, loaded)

    def _copy(self, run: dict[str, Any]) -> None:
        """Its errors are safe to send: no address, and nothing that a store said."""
        try:
            with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
                run["rows"] = copy(client)
        except CopyRunningError as error:
            raise CommandError(str(error)) from error
        except ClickHouseError as error:
            raise CommandError(f"not copied: {clickhouse_failed(error)}") from error
        except PostgresError as error:
            raise CommandError(f"not copied: Postgres failed ({type(error).__name__})") from error
        for table, count in run["rows"].items():
            self.stdout.write(f"{table}: {count} rows")

    def _tell(self, file: MemberFile, loaded: Loaded) -> None:
        for member in loaded.taken_back:
            self.stdout.write(
                f"security {member.security_id}: taken back, was a member from {member.since}"
            )
        for member in loaded.ended:
            self.stdout.write(f"security {member.security_id}: a member until {member.until}")
        for code, member in loaded.started:
            self.stdout.write(
                f"{code}: security {member.security_id} is a member from {member.since}"
            )
        for change in loaded.sector_changes:
            self.stdout.write(
                f"{change.code}: security {change.security_id} is in {change.new} from {file.day}, "
                f"was in {change.old}"
            )
        if loaded.kept:
            self.stdout.write(
                "no longer listed, and members until no code is refused: securities "
                + ", ".join(map(str, loaded.kept))
            )
        self.stdout.write(
            f"{file.universe} of {file.day}: started {len(loaded.started)}, "
            f"ended {len(loaded.ended)}, taken back {len(loaded.taken_back)}, "
            f"already there {loaded.already_there}, sectors written {loaded.sectors_written}, "
            f"refused {len(loaded.refused)}"
        )
        if loaded.refused:
            reasons = [f"{code}: {reason}" for code, reason in loaded.refused.items()]
            raise CommandError("\n".join([f"{len(reasons)} codes refused:", *reasons]))

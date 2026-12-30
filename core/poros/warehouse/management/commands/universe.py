from argparse import ArgumentParser
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.identity.changes import ChangesError
from poros.warehouse.universe.loading import Loaded, OlderFileError, load
from poros.warehouse.universe.member_file import MemberFile, MemberFileError, find, read


class Command(BaseCommand):
    help = "The universes: load a file of members, or print its codes to admit them."

    def add_arguments(self, parser: ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)
        for action, help_ in (
            ("load", "start the members that a file lists, and end those that it no longer does"),
            ("codes", "print the codes of a file, one a line, for `poros identity admit --file`"),
        ):
            actions.add_parser(action, help=help_).add_argument(
                "file", metavar="FILE", help="a path, or the name of a list that Poros has"
            )

    def handle(self, *_args: Any, **options: Any) -> None:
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

from argparse import ArgumentParser, ArgumentTypeError
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Max

from poros.warehouse.capture.landing import Capture
from poros.warehouse.identity import landed, rule
from poros.warehouse.identity.admission import Admission
from poros.warehouse.identity.changes import ChangesError, to_text
from poros.warehouse.identity.landed import UnreadableError
from poros.warehouse.identity.models import Flag, Security
from poros.warehouse.identity.register import RefusedError, known, observe, rebuild
from poros.warehouse.management.records import configure_logfire, recorded


class Command(BaseCommand):
    help = "The register of security IDs: admit securities, observe the ID mapping, list flags."

    def add_arguments(self, parser: ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)

        admit = actions.add_parser(
            "admit", help="give an ID to each code that passes the checks, from the newest mapping"
        )
        admit.add_argument("codes", nargs="*", metavar="CODE", help="as in the bars, like BRK-B")
        admit.add_argument("--file", type=Path, help="a file with more codes, one a line")
        admit.add_argument(
            "--etf",
            action="append",
            default=[],
            metavar="CODE",
            help="a code to admit as an ETF. Can be repeated",
        )
        admit.add_argument(
            "--since",
            type=_moment,
            metavar="MOMENT",
            help="the codes were already these securities' in captures from this moment on, such as"
            " 2027-01-05T13:00:00Z. Needs --reason",
        )
        admit.add_argument("--reason", help="kept in the register with each admission")

        observe_ = actions.add_parser(
            "observe", help="follow and flag securities by each mapping that is not observed yet"
        )
        observe_.add_argument(
            "--job", default="by hand", help="the job that this run is, for its record in Logfire"
        )

        actions.add_parser("flags", help="list the open flags, which a person has to look at")
        actions.add_parser("rebuild", help="fill an empty database from the register's files")

    def handle(self, *_args: Any, **options: Any) -> None:
        match options["action"]:
            case "admit":
                with _told():
                    self._admit(options)
            case "observe":
                configure_logfire()
                with (
                    recorded(
                        "observe run", job=options["job"], observed=0, followed=0, flags_raised=0
                    ) as run,
                    _told(),
                ):
                    self._observe(run)
            case "flags":
                with _told():
                    self._list_flags()
            case "rebuild":
                with _told():
                    self._rebuild()

    def _admit(self, options: dict[str, Any]) -> None:
        etfs, since, reason = options["etf"], options["since"], options["reason"]
        codes = list(dict.fromkeys([*options["codes"], *_codes_in(options["file"]), *etfs]))
        if not codes:
            raise CommandError("name at least one code")
        if since and not (reason and reason.strip()):
            raise CommandError("--since needs a --reason")
        mapping, symbols = _newest_captures()
        moment = to_text(mapping.arrived_at)
        if since and since > mapping.arrived_at:
            raise CommandError(f"--since is after the newest mapping, which arrived at {moment}")

        admission = Admission(
            landed.read_mapping(mapping), landed.read_symbols(symbols), since, reason
        )
        self._tell_empty(admission.mapping, indent="")
        new = there = 0
        refused = []
        for code in codes:
            try:
                admitted = admission.admit(code, as_etf=code in etfs)
            except RefusedError as error:
                refused.append(f"{code}: {error}")
                continue
            if admitted.is_new:
                new += 1
                self.stdout.write(f"{code}: admitted as security {admitted.security_id}")
            else:
                there += 1
                self.stdout.write(f"{code}: is security {admitted.security_id} already")
        self.stdout.write(
            f"admitted {new}, already there {there}, refused {len(refused)}, "
            f"from the mapping that arrived at {moment}"
        )
        if refused:
            raise CommandError("\n".join([f"{len(refused)} codes refused:", *refused]))

    def _observe(self, run: dict[str, Any]) -> None:
        """Give the register what waits. One bad mapping keeps no later one from being observed."""
        waiting = landed.waiting(settings.ARCHIVE_DIR, known())
        run["flags_open"] = _open_flags()
        failures = []
        for capture in waiting:
            moment = to_text(capture.arrived_at)
            try:
                mapping = landed.read_mapping(capture)
                outcomes = observe(mapping.observation)
            except (RefusedError, UnreadableError) as error:
                failures.append(f"the mapping that arrived at {moment}: {error}")
                continue
            run["observed"] += 1
            run["arrived_at"] = moment
            run["followed"] += sum(isinstance(outcome, rule.Followed) for outcome in outcomes)
            run["flags_raised"] += sum(isinstance(outcome, rule.Raised) for outcome in outcomes)
            run["flags_open"] = _open_flags()
            self.stdout.write(f"the mapping that arrived at {moment}:")
            self._tell_empty(mapping, indent="  ")
            for line in map(_sentence, outcomes):
                self.stdout.write(f"  {line}")
            if not outcomes:
                self.stdout.write("  nothing changed")
        self.stdout.write(
            f"observed {run['observed']}, followed {run['followed']}, "
            f"flags raised {run['flags_raised']}, flags open {run['flags_open']}"
        )
        if failures:
            raise CommandError("\n".join([f"{len(failures)} mappings not observed:", *failures]))

    def _tell_empty(self, mapping: landed.IdMapping, *, indent: str) -> None:
        if mapping.empty:
            self.stdout.write(
                f"{indent}read as none, being an empty text: {mapping.empty} FIGIs or CIKs"
            )

    def _list_flags(self) -> None:
        known()  # So that a flag which only the files have is listed too.
        flags = Flag.objects.filter(closed_by=None).order_by("id")
        for flag in flags:
            until = f"until {to_text(flag.until)}" if flag.until else "and still stands"
            self.stdout.write(
                f"flag {flag.id}: security {flag.security_id}, "
                f"code {flag.details['code'] or 'none'}, {flag.reason}, "
                f"since {to_text(flag.since)} {until}\n  {flag}"
            )
        self.stdout.write(f"flags open {len(flags)}")

    def _rebuild(self) -> None:
        last = rebuild()
        highest = Security.objects.aggregate(highest=Max("id"))["highest"]
        self.stdout.write(
            f"rebuilt from {last} files: {Security.objects.count()} securities, "
            f"the highest ID is {highest}"
        )


def _newest_captures() -> tuple[Capture, Capture]:
    """The newest mapping and the symbol list of its day, or why nothing can be admitted now."""
    landed_mappings = landed.mappings(settings.ARCHIVE_DIR)
    if not landed_mappings:
        raise CommandError(f"no ID mapping has landed in {settings.ARCHIVE_DIR}")
    newest = landed_mappings[-1]
    now = known()
    if now.newest and now.observed != newest.arrived_at < now.newest:
        raise CommandError(
            f"the newest mapping arrived at {to_text(newest.arrived_at)}, and the register already "
            f"knows of {to_text(now.newest)}: admit from the next mapping"
        )
    older = [
        capture
        for capture in landed.waiting(settings.ARCHIVE_DIR, now)
        if capture.arrived_at < newest.arrived_at
    ]
    if older:
        raise CommandError(
            f"{len(older)} older mappings are not observed yet, and could not be after an "
            "admission from the newest: run `poros identity observe` first"
        )
    symbols = landed.symbols_of_the_same_day(settings.ARCHIVE_DIR, newest)
    if symbols is None:
        raise CommandError(
            f"no symbol list has landed for {newest.session}, the day of the newest mapping"
        )
    return newest, symbols


def _open_flags() -> int:
    return Flag.objects.filter(closed_by=None).count()


def _sentence(outcome: rule.Outcome) -> str:
    match outcome:
        case rule.Followed(security_id, old_code, new_code):
            return f"security {security_id}: {old_code or 'no code'} is now {new_code}"
        case rule.Raised(security_id, reason, details):
            return f"flagged security {security_id}: {rule.explain(reason, details)}"
        case rule.Ended(flag_id):
            return f"flag {flag_id} no longer stands"


def _moment(text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as error:
        raise ArgumentTypeError(f"{text} is not a moment, like 2027-01-05T13:00:00Z") from error
    if moment.tzinfo is None:
        raise ArgumentTypeError(f"{text} has no time zone, such as the Z for UTC")
    return moment


def _codes_in(file: Path | None) -> list[str]:
    if file is None:
        return []
    try:
        lines = file.read_text().splitlines()
    except (OSError, ValueError) as error:
        raise CommandError(f"{file} cannot be read ({type(error).__name__})") from error
    return [code for line in lines if (code := line.strip())]


@contextmanager
def _told() -> Iterator[None]:
    """Give the register's own errors as the command's, by their message."""
    try:
        yield
    except (RefusedError, ChangesError, UnreadableError) as error:
        raise CommandError(str(error)) from error

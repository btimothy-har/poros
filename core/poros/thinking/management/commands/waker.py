import json
import signal
import sys
import time
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from typing import Any, NoReturn

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.thinking import sandbox, theses
from poros.thinking.models import Claim, Thesis, Turn, Update, Version
from poros.thinking.notes import notes_of
from poros.thinking.seats import DefinitionError, names, newest_version, read
from poros.thinking.theses import probability_text, theses_of, without_verdict
from poros.thinking.turns import Caps, ProgramError, Waker, add_update
from poros.thinking.wakes import MOST_TURNS, newest_prices
from poros.warehouse.management.records import configure_logfire


class Command(BaseCommand):
    help = "The waker: run it, leave a seat an update, or show its turns and what it wrote."

    def add_arguments(self, parser: ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("run", help="give each seat its updates as they come, until stopped")
        tell = actions.add_parser("tell", help="leave a seat an update, and print its number")
        tell.add_argument("seat", metavar="SEAT", help="a seat that has a file")
        tell.add_argument("file", metavar="FILE", help="a text file, or - for the input")
        actions.add_parser("seats", help="print each seat, and why it waits if it does")
        actions.add_parser("versions", help="print each version of a seat").add_argument(
            "seat", metavar="SEAT"
        )
        actions.add_parser("notes", help="print a seat's notes, struck ones too").add_argument(
            "seat", metavar="SEAT"
        )
        actions.add_parser("theses", help="print a seat's theses, replaced ones too").add_argument(
            "seat", metavar="SEAT"
        )
        thesis = actions.add_parser("thesis", help="print a thesis, its claims and their verdicts")
        thesis.add_argument("thesis", metavar="THESIS", type=int, help="the thesis's number")
        actions.add_parser(
            "claims", help="print each claim that is due and has no verdict, and its turns"
        )
        actions.add_parser("show", help="print a turn and its messages").add_argument(
            "turn", metavar="TURN", type=int, help="the turn's number"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        if options["action"] == "run":
            self._run()
        elif options["action"] == "tell":
            self._tell(options["seat"], options["file"])
        elif options["action"] == "seats":
            self._seats()
        elif options["action"] == "versions":
            self._versions(options["seat"])
        elif options["action"] == "notes":
            self._notes(options["seat"])
        elif options["action"] == "theses":
            self._theses(options["seat"])
        elif options["action"] == "thesis":
            self._thesis(options["thesis"])
        elif options["action"] == "claims":
            self._claims()
        else:
            self._show(options["turn"])

    def _run(self) -> None:
        if settings.WAKER != "on":
            self.stdout.write("the waker is off: POROS_WAKER is not `on`")
            return
        caps = Caps(
            turns_a_day=_cap("POROS_WAKER_TURNS_A_DAY"),
            seconds=_cap("POROS_WAKER_TURN_SECONDS"),
            steps=_cap("POROS_WAKER_TURN_STEPS"),
        )
        folder = _folder()
        configure_logfire()
        # Without this a stop would kill the waker, and leave the agent running unwatched.
        signal.signal(signal.SIGTERM, _stop)
        waker = Waker(
            sandbox.configured(caps.seconds),
            caps,
            folder,
            sandbox.secrets(),
            self.stdout.write,
            newest_prices,
        )
        try:
            waker.run(pause=time.sleep)
        except ProgramError as error:
            raise CommandError(str(error)) from error

    def _tell(self, seat: str, source: str) -> None:
        try:
            text = sys.stdin.read() if source == "-" else Path(source).read_text()
            update = add_update(_folder(), seat, text)
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(str(update.id))

    def _seats(self) -> None:
        """Every seat that has a file or an update, one on a line."""
        folder = _folder()
        waiting = Counter(Update.objects.filter(turn=None).values_list("seat", flat=True))
        for seat in sorted({*names(folder), *waiting}):
            try:
                read(folder, seat)
            except DefinitionError as error:
                state = f"waits: {error}"
            else:
                state = "ready"
            newest = newest_version(seat)
            shown = {
                "seat": seat,
                "version": newest.number if newest else None,
                "updates": waiting[seat],
                "state": state,
            }
            self.stdout.write(json.dumps(shown))

    def _versions(self, seat: str) -> None:
        versions = Version.objects.filter(seat=seat).order_by("number")
        if not versions:
            raise CommandError(f"there is no version of a seat {seat}")
        for version in versions:
            shown = {
                "seat": version.seat,
                "version": version.number,
                "recorded_at": version.recorded_at.isoformat(),
                "model": version.model,
                "effort": version.effort,
                "resume": version.resume,
                "wakes_on": version.wakes_on,
                "prompt": version.prompt,
            }
            self.stdout.write(json.dumps(shown, indent=2))

    def _notes(self, seat: str) -> None:
        """One on a line, oldest first."""
        for note in notes_of(seat, struck=True):
            shown = {
                "note": note.id,
                "written_at": note.written_at.isoformat(),
                "written_turn": note.written_turn_id,
                "text": note.text,
                "struck_at": note.struck_at.isoformat() if note.struck_at else None,
                "struck_turn": note.struck_turn_id,
                "reason": note.reason,
            }
            self.stdout.write(json.dumps(shown))

    def _theses(self, seat: str) -> None:
        """One on a line, oldest first, without the texts."""
        for thesis in theses_of(seat, replaced=True):
            self.stdout.write(json.dumps(_head(thesis) | {"claims": len(thesis.claims.all())}))

    def _thesis(self, number: int) -> None:
        thesis = Thesis.objects.filter(id=number).first()
        if thesis is None:
            raise CommandError(f"there is no thesis {number}")
        shown = _head(thesis) | {
            "view": thesis.view,
            "wrong_if": thesis.wrong_if,
            "claims": [_shown(claim) for claim in thesis.claims.select_related("verdict")],
        }
        self.stdout.write(json.dumps(shown, indent=2))

    def _claims(self) -> None:
        """One on a line, the oldest due day first. A claim whose prices are not in waits too."""
        for claim in without_verdict(theses.now()):
            turns = list(Turn.objects.filter(update__claim=claim).order_by("id"))
            if turns and turns[-1].state == Turn.State.RUNNING:
                state = "has a turn now"
            else:
                state = "given up" if len(turns) >= MOST_TURNS else "waits"
            shown = {
                "claim": claim.id,
                "seat": claim.thesis.seat,
                "due": claim.due.isoformat(),
                "turns": [turn.id for turn in turns],
                "state": state,
            }
            self.stdout.write(json.dumps(shown))

    def _show(self, number: int) -> None:
        turn = Turn.objects.filter(id=number).first()
        if turn is None:
            raise CommandError(f"there is no turn {number}")
        shown = {
            "turn": turn.id,
            "seat": turn.version.seat,
            "version": turn.version.number,
            "update": turn.update_id,
            "conversation": str(turn.conversation_id),
            "state": turn.state,
            "reason": turn.reason,
            "started_at": turn.started_at.isoformat(),
            "ended_at": turn.ended_at.isoformat() if turn.ended_at else None,
            "steps": turn.steps,
            "given": turn.given,
        }
        self.stdout.write(json.dumps(shown, indent=2))
        for message in turn.messages.order_by("number"):
            self.stdout.write(f"{message.number} {message.arrived_at.isoformat()} {message.line}")


def _head(thesis: Thesis) -> dict[str, Any]:
    later = getattr(thesis, "replaced_by", None)
    return {
        "thesis": thesis.id,
        "seat": thesis.seat,
        "turn": thesis.turn_id,
        "security": thesis.security_id,
        "written_at": thesis.written_at.isoformat(),
        "replaces": thesis.replaces_id,
        "replaced_by": later.id if later else None,
    }


def _shown(claim: Claim) -> dict[str, Any]:
    verdict = getattr(claim, "verdict", None)
    return {
        "claim": claim.id,
        "statement": claim.statement,
        "due": claim.due.isoformat(),
        "probability": probability_text(claim.probability),
        "verdict": verdict
        and {
            "outcome": verdict.outcome,
            "evidence": verdict.evidence,
            "seat": verdict.seat,
            "turn": verdict.turn_id,
            "ruled_at": verdict.ruled_at.isoformat(),
        },
    }


def _folder() -> Path:
    folder = Path(settings.SEATS_DIR)
    if not settings.SEATS_DIR or not folder.is_dir():
        raise CommandError("the waker does not work without POROS_SEATS_DIR, a folder")
    return folder


def _cap(name: str) -> int:
    value = settings.WAKER_CAPS[name]
    if not value.isdecimal() or int(value) == 0:
        raise CommandError(f"the waker does not run without {name}, a whole number above 0")
    return int(value)


def _stop(*_signal: object) -> NoReturn:
    sys.exit(0)

import json
import signal
import sys
import time
from argparse import ArgumentParser
from pathlib import Path
from typing import Any, NoReturn

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.thinking import sandbox
from poros.thinking.models import Turn
from poros.thinking.turns import Caps, ProgramError, Waker, add_update
from poros.warehouse.management.records import configure_logfire


class Command(BaseCommand):
    help = "The waker: run it, leave it an update, or show what the agent did with one."

    def add_arguments(self, parser: ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("run", help="give the agent each update as it comes, until stopped")
        actions.add_parser("tell", help="leave an update, and print its number").add_argument(
            "file", metavar="FILE", help="a text file, or - for the input"
        )
        actions.add_parser("show", help="print a turn and its messages").add_argument(
            "turn", metavar="TURN", type=int, help="the turn's number"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        if options["action"] == "run":
            self._run()
        elif options["action"] == "tell":
            self._tell(options["file"])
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
        if not settings.WAKER_MODEL:
            raise CommandError("the waker does not run without POROS_WAKER_MODEL")
        configure_logfire()
        # Without this a stop would kill the waker, and leave the agent running unwatched.
        signal.signal(signal.SIGTERM, _stop)
        waker = Waker(
            sandbox.configured(caps.seconds),
            caps,
            settings.WAKER_MODEL,
            sandbox.secrets(),
            self.stdout.write,
        )
        try:
            waker.run(pause=time.sleep)
        except ProgramError as error:
            raise CommandError(str(error)) from error

    def _tell(self, source: str) -> None:
        try:
            text = sys.stdin.read() if source == "-" else Path(source).read_text()
            update = add_update(text)
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(str(update.id))

    def _show(self, number: int) -> None:
        turn = Turn.objects.filter(id=number).first()
        if turn is None:
            raise CommandError(f"there is no turn {number}")
        shown = {
            "turn": turn.id,
            "update": turn.update_id,
            "conversation": str(turn.conversation_id),
            "state": turn.state,
            "reason": turn.reason,
            "started_at": turn.started_at.isoformat(),
            "ended_at": turn.ended_at.isoformat() if turn.ended_at else None,
            "steps": turn.steps,
        }
        self.stdout.write(json.dumps(shown, indent=2))
        for message in turn.messages.order_by("number"):
            self.stdout.write(f"{message.number} {message.arrived_at.isoformat()} {message.line}")


def _cap(name: str) -> int:
    value = settings.WAKER_CAPS[name]
    if not value.isdecimal() or int(value) == 0:
        raise CommandError(f"the waker does not run without {name}, a whole number above 0")
    return int(value)


def _stop(*_signal: object) -> NoReturn:
    sys.exit(0)

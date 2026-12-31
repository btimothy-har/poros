"""The waker: it gives the agent one update at a time, and keeps what comes back.

It knows the agent's program only as a `Program`, which starts it somewhere and hands over what it
writes.
"""

import json
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event, Timer
from typing import Any, Protocol

from django.core.management.base import CommandError
from django.db import connection, transaction

from poros.thinking.models import Conversation, Message, Turn, Update
from poros.warehouse.management.records import recorded

# How long a turn has to end by itself after it was asked to, in seconds.
GRACE = 10
# How often the waker looks for an update while there is none, in seconds.
PAUSE = 2
# Any number that no other lock in this database has.
_LOCK = 48_048_048
# An update is one argument of the program, for which Linux allows 128 KiB.
LONGEST_UPDATE = 100_000


class ProgramError(Exception):
    """The program could not be started or followed. The message is safe to keep and to send."""


class Running(Protocol):
    def lines(self) -> Iterator[str]:
        """Each line as it comes, until the program has ended."""

    def ask_to_end(self) -> None:
        """Interrupt it, as Ctrl-C does."""

    def remove(self) -> None:
        """End it at once, and leave nothing of it. It may be gone already."""

    def exit_code(self) -> int:
        """Wait for its end."""


class Program(Protocol):
    def start(self, arguments: list[str]) -> Running: ...

    def clear(self) -> None:
        """Remove one that an interrupted waker left running."""


@dataclass(frozen=True)
class Caps:
    turns_a_day: int
    seconds: int
    steps: int


def add_update(text: str) -> Update:
    if not text.strip():
        raise ValueError("an update needs a text")
    if len(text.encode()) > LONGEST_UPDATE:
        raise ValueError(f"an update has {LONGEST_UPDATE:,} bytes at most")
    if "\0" in text:
        raise ValueError("an update has no zero byte")
    return Update.objects.create(text=text)


class Waker:
    def __init__(
        self,
        program: Program,
        caps: Caps,
        model: str,
        secrets: list[str],
        say: Callable[[str], None],
    ) -> None:
        self.program = program
        self.caps = caps
        self.model = model
        # The longest first, so that one that holds another goes as a whole.
        self.secrets = sorted(filter(None, secrets), key=len, reverse=True)
        self.say = say

    def run(self, pause: Callable[[float], object]) -> None:
        """Take updates until something ends the process."""
        with _alone():
            self._close_what_was_left()
            capped = False
            while True:
                if self._turns_today() >= self.caps.turns_a_day:
                    if not capped:
                        self.say("the day's turns are used up, so updates wait until midnight UTC")
                    capped = True
                elif update := self._next_update():
                    capped = False
                    self._take(update)
                    continue
                pause(PAUSE)

    def _close_what_was_left(self) -> None:
        self.program.clear()
        for turn in Turn.objects.filter(state=Turn.State.RUNNING):
            with self._reported(turn):
                self._finish(turn, "the waker ended before the turn did", None)

    def _turns_today(self) -> int:
        midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        return Turn.objects.filter(started_at__gte=midnight).count()

    def _next_update(self) -> Update | None:
        return Update.objects.filter(turn=None).order_by("id").first()

    def _take(self, update: Update) -> None:
        with transaction.atomic():
            conversation, begun = _conversation()
            turn = Turn.objects.create(update=update, conversation=conversation)
        self.say(f"turn {turn.id} began, for update {update.id}")
        with self._reported(turn):
            try:
                reason, steps = self._follow(turn, begun=begun)
            except ProgramError as error:
                reason, steps = str(error), None
            except BaseException:
                self._finish(turn, "the waker ended before the turn did", None)
                raise
            self._finish(turn, reason, steps)

    @contextmanager
    def _reported(self, turn: Turn) -> Iterator[None]:
        """Send one record of the turn, as of any run, and say how it ended."""
        try:
            with recorded("turn run", job="waker", turn=turn.id) as fields:
                try:
                    yield
                finally:
                    fields["steps"] = turn.steps
                if turn.reason is not None:
                    raise CommandError(turn.reason)  # noqa: TRY301 - what makes the record a failed one
        except CommandError as error:
            self.say(f"turn {turn.id} failed: {error}")
        else:
            self.say(f"turn {turn.id} ended")

    def _follow(self, turn: Turn, *, begun: bool) -> tuple[str | None, int | None]:
        """Run the program for the turn. Gives why it failed, if it did, and its steps."""
        running = self.program.start(self._arguments(turn, begun=begun))
        late = Event()

        def ask() -> None:
            late.set()
            running.ask_to_end()

        timers = [
            Timer(self.caps.seconds, ask),
            Timer(self.caps.seconds + GRACE, running.remove),
        ]
        try:
            for timer in timers:
                timer.daemon = True
                timer.start()
            result = self._keep(turn, running.lines())
            code = running.exit_code()
        finally:
            for timer in timers:
                timer.cancel()
            running.remove()
        steps = result.get("num_turns")
        # An interrupted program can end with 0, so what the waker itself did comes first.
        if late.is_set():
            reason: str | None = f"it ran past its limit of {self.caps.seconds} seconds"
        else:
            reason = _failure(result, code)
        return reason, steps if type(steps) is int and steps >= 0 else None

    def _arguments(self, turn: Turn, *, begun: bool) -> list[str]:
        # The first line also keeps an update that starts with a dash from being read as an option.
        update = turn.update
        text = f"Update {update.id}, {update.added_at:%Y-%m-%d %H:%M} UTC\n\n{update.text}"
        return [
            *("-p", text),
            *("--resume" if begun else "--session-id", str(turn.conversation_id)),
            *("--model", self.model),
            *("--output-format", "stream-json", "--verbose"),
            *("--max-turns", str(self.caps.steps)),
        ]

    def _keep(self, turn: Turn, lines: Iterator[str]) -> dict[str, Any]:
        """Store each line before the next is asked for. Gives the last result among them."""
        result: dict[str, Any] = {}
        number = 0
        for line in lines:
            kept = self._without_secrets(line).replace("\0", "")
            if not kept.strip():
                continue
            number += 1
            message = _parsed(kept)
            kind = str(message.get("type") or "text")
            Message.objects.create(turn=turn, number=number, kind=kind, line=kept)
            if kind == "result":
                result = message
        return result

    def _without_secrets(self, line: str) -> str:
        for secret in self.secrets:
            line = line.replace(secret, "[removed]")
        return line

    def _finish(self, turn: Turn, reason: str | None, steps: int | None) -> None:
        turn.state = Turn.State.ENDED if reason is None else Turn.State.FAILED
        turn.reason, turn.steps, turn.ended_at = reason, steps, datetime.now(UTC)
        turn.save()


def _conversation() -> tuple[Conversation, bool]:
    """The one that goes on, or a new one, and whether the program knows it already.

    One whose first turn failed is given up: nobody can tell whether the program knows its ID.
    """
    last = Conversation.objects.order_by("-begun_at").first()
    if last:
        first_turn = last.turns.order_by("id").first()
        if first_turn and first_turn.state == Turn.State.ENDED:
            return last, True
    return Conversation.objects.create(id=uuid.uuid4()), False


def _parsed(line: str) -> dict[str, Any]:
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        return {}
    return message if isinstance(message, dict) else {}


def _failure(result: dict[str, Any], code: int) -> str | None:
    """The program can say in its last line that it failed and still end with 0."""
    subtype = str(result.get("subtype", "success"))
    if result.get("is_error") or subtype != "success":
        # The reason goes to Logfire, so of the program's own words only a plain name does.
        known = re.fullmatch(r"error_[a-z_]{1,40}", subtype)
        return "the program said that it failed" + (f" ({subtype})" if known else "")
    if code != 0:
        return f"the program ended with code {code}"
    return None if result else "the program ended without a result"


@contextmanager
def _alone() -> Iterator[None]:
    """Two wakers could give one conversation two turns at once, which loses messages."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [_LOCK])
        [taken] = cursor.fetchone()
        if not taken:
            raise CommandError("another waker is running")
        try:
            yield
        finally:
            # Postgres lets go by itself when the connection has ended.
            if connection.is_usable():
                cursor.execute("SELECT pg_advisory_unlock(%s)", [_LOCK])

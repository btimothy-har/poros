"""The waker: it gives each seat its updates, one turn at a time over all seats, and keeps what
comes back.

It knows the agent's program only as a `Program`, which starts it somewhere and hands over what it
writes.
"""

import json
import re
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from threading import Event, Timer
from typing import Any, Protocol

from django.core.management.base import CommandError
from django.db import connection, transaction

from poros.thinking.models import Conversation, Message, Turn, Update, Version
from poros.thinking.notes import told
from poros.thinking.seats import (
    CLAIM,
    DAY,
    Definition,
    DefinitionError,
    names,
    read,
    version_of,
)
from poros.thinking.wakes import Prices, PricesError, for_claim, for_day
from poros.warehouse.management.records import recorded

# How long a turn has to end by itself after it was asked to, in seconds.
GRACE = 10
# How often the waker looks for an update while there is none, in seconds.
PAUSE = 2
# How long what was read of the prices is taken for true, in seconds.
PRICES_FOR = 60
# Any number that no other lock in this database has.
_LOCK = 48_048_048
# The most bytes of one update.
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
    def start(self, version: Version, api_pass: str, arguments: list[str], text: str) -> Running:
        """Start it with the seat's own files, its prompt as instructions, the turn's pass, and the
        text on its input."""

    def clear(self) -> None:
        """Remove one that an interrupted waker left running."""


@dataclass(frozen=True)
class Caps:
    turns_a_day: int
    seconds: int
    steps: int


def add_update(folder: Path, seat: str, text: str) -> Update:
    if seat not in names(folder):
        raise ValueError(f"there is no file {seat}.yaml, so no seat of that name")
    if not text.strip():
        raise ValueError("an update needs a text")
    if len(text.encode()) > LONGEST_UPDATE:
        raise ValueError(f"an update has {LONGEST_UPDATE:,} bytes at most")
    if "\0" in text:
        raise ValueError("an update has no zero byte")
    return Update.objects.create(seat=seat, text=text)


def turn_of(api_pass: str) -> Turn | None:
    """The turn whose pass it is, while that turn runs."""
    running = Turn.objects.filter(state=Turn.State.RUNNING, pass_hash=_hash(api_pass))
    return running.select_related("version").first()


def _hash(api_pass: str) -> str:
    return sha256(api_pass.encode()).hexdigest()


class Waker:
    def __init__(
        self,
        program: Program,
        caps: Caps,
        seats: Path,
        secrets: list[str],
        say: Callable[[str], None],
        prices: Callable[[], Prices | None],
    ) -> None:
        self.program = program
        self.caps = caps
        self.seats = seats
        self.secrets = secrets
        self.say = say
        # The seats whose file cannot be used, and why, so that each is said once.
        self.waiting: dict[str, str] = {}
        self.read_prices = prices
        # What was read last, when, and why it could not be.
        self.prices: Prices | None = None
        self.prices_read: float | None = None
        self.blind: str | None = None

    def run(self, pause: Callable[[float], object]) -> None:
        """Take updates until something ends the process."""
        with _alone():
            self._close_what_was_left()
            capped = False
            while True:
                left = (
                    self.caps.turns_a_day - Turn.objects.filter(started_at__gte=_midnight()).count()
                )
                if left <= 0:
                    if not capped:
                        self.say("the day's turns are used up, so updates wait until midnight UTC")
                    capped = True
                elif found := self._next_update() or self._next_wake(left):
                    capped = False
                    self._take(*found)
                    continue
                pause(PAUSE)

    def _close_what_was_left(self) -> None:
        self.program.clear()
        for turn in Turn.objects.filter(state=Turn.State.RUNNING):
            with self._reported(turn):
                self._finish(turn, "the waker ended before the turn did", None)

    def _next_update(self) -> tuple[Update, Definition] | None:
        """The oldest one that waits and whose seat can be used. Those of a seat that waits hold up
        nobody else."""
        oldest = Update.objects.filter(turn=None).order_by("seat", "id").distinct("seat")
        for update in sorted(oldest, key=lambda update: update.id):
            if definition := self._definition(update.seat):
                return update, definition
        return None

    def _next_wake(self, left: int) -> tuple[Update, Definition] | None:
        """What wakes a seat by its own file: the day first, then the claim that is due longest."""
        seats = {seat: found for seat in names(self.seats) if (found := self._definition(seat))}
        prices = self._newest_prices()
        if prices is None:
            return None
        by_day = [seat for seat, definition in seats.items() if DAY in definition.wakes_on]
        for seat in by_day:
            if update := for_day(seat, prices):
                return update, seats[seat]
        # The cap starts again in New York's evening. Claims that wait would use the new turns up
        # before the morning, so one is kept for each seat that is still to have its day.
        had = Update.objects.filter(
            seat__in=by_day, claim=None, woken_on__isnull=False, turn__started_at__gte=_midnight()
        )
        if left <= len(by_day) - had.values("seat").distinct().count():
            return None
        by_claim = [seat for seat, definition in seats.items() if CLAIM in definition.wakes_on]
        update = for_claim(by_claim, prices)
        return (update, seats[update.seat]) if update else None

    def _definition(self, seat: str) -> Definition | None:
        """What its file says, or nothing while it cannot be used, which is said once."""
        try:
            definition = read(self.seats, seat)
        except DefinitionError as error:
            if self.waiting.get(seat) != str(error):
                self.say(f"seat {seat} waits: {error}")
            self.waiting[seat] = str(error)
            return None
        if self.waiting.pop(seat, None):
            self.say(f"seat {seat} goes on")
        return definition

    def _newest_prices(self) -> Prices | None:
        now = time.monotonic()
        if self.prices_read is not None and now - self.prices_read < PRICES_FOR:
            return self.prices
        self.prices_read, self.prices = now, None
        try:
            self.prices = self.read_prices()
        except PricesError as error:
            if self.blind != str(error):
                self.say(f"no seat is woken by its file: {error}")
            self.blind = str(error)
        else:
            if self.blind:
                self.say("the prices can be read again")
            self.blind = None
        return self.prices

    def _take(self, update: Update, definition: Definition) -> None:
        api_pass = token_hex(32)
        with transaction.atomic():
            # One that wakes a seat is not stored yet.
            update.save()
            version = version_of(update.seat, definition)
            conversation, begun = _conversation(version)
            text = _text(update, version, begun=begun)
            turn = Turn.objects.create(
                update=update,
                conversation=conversation,
                version=version,
                pass_hash=_hash(api_pass),
                given=_without(self.secrets, text),
            )
        self.say(
            f"turn {turn.id} began, for update {update.id}, seat {version.seat}, "
            f"version {version.number}"
        )
        with self._reported(turn):
            try:
                reason, steps = self._follow(turn, api_pass, text, begun=begun)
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
            seat, number = turn.version.seat, turn.version.number
            with recorded(
                "turn run", job="waker", turn=turn.id, seat=seat, seat_version=number
            ) as fields:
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

    def _follow(
        self, turn: Turn, api_pass: str, text: str, *, begun: bool
    ) -> tuple[str | None, int | None]:
        """Run the program for the turn. Gives why it failed, if it did, and its steps."""
        arguments = self._arguments(turn, begun=begun)
        running = self.program.start(turn.version, api_pass, arguments, text)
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
            result = self._keep(turn, running.lines(), [api_pass, *self.secrets])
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
        return [
            # The text is not among them: one argument may not hold what notes and an update can.
            "-p",
            *("--resume" if begun else "--session-id", str(turn.conversation_id)),
            *("--model", turn.version.model),
            *("--effort", turn.version.effort),
            *("--output-format", "stream-json", "--verbose"),
            *("--max-turns", str(self.caps.steps)),
        ]

    def _keep(self, turn: Turn, lines: Iterator[str], secrets: list[str]) -> dict[str, Any]:
        """Store each line before the next is asked for. Gives the last result among them."""
        result: dict[str, Any] = {}
        number = 0
        for line in lines:
            kept = _without(secrets, line).replace("\0", "")
            if not kept.strip():
                continue
            number += 1
            message = _parsed(kept)
            kind = str(message.get("type") or "text")
            Message.objects.create(turn=turn, number=number, kind=kind, line=kept)
            if _without_tools(message):
                # The caller removes the program, before it spends a turn that can hand nothing in.
                raise ProgramError("the program did not reach the server of its tools")
            if kind == "result":
                result = message
        return result

    def _finish(self, turn: Turn, reason: str | None, steps: int | None) -> None:
        turn.state = Turn.State.ENDED if reason is None else Turn.State.FAILED
        turn.reason, turn.steps, turn.ended_at = reason, steps, datetime.now(UTC)
        turn.save()


def _midnight() -> datetime:
    """When the day of the cap began, which is UTC's."""
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def _text(update: Update, version: Version, *, begun: bool) -> str:
    """What the program is given for the update. The stored update is not changed."""
    notes = told(version.seat, begun=begun)
    return f"{notes}\n\nUpdate {update.id}, {update.added_at:%Y-%m-%d %H:%M} UTC\n\n{update.text}"


def _without(secrets: list[str], line: str) -> str:
    # The longest first, so that one that holds another goes as a whole.
    for secret in sorted(filter(None, secrets), key=len, reverse=True):
        line = line.replace(secret, "[removed]")
    return line


def _conversation(version: Version) -> tuple[Conversation, bool]:
    """The version's own that goes on, or a new one, and whether the program knows it already.

    One whose first turn failed is given up: nobody can tell whether the program knows its ID.
    """
    own = Conversation.objects.filter(turns__version=version)
    last = own.order_by("-begun_at").first() if version.resume else None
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


def _without_tools(message: dict[str, Any]) -> bool:
    """The program's first line names its servers. One still `pending` can come yet, and one that
    has `failed` stays away for the whole turn."""
    if message.get("type") != "system" or message.get("subtype") != "init":
        return False
    servers = message.get("mcp_servers")
    return isinstance(servers, list) and any(
        isinstance(server, dict) and server.get("status") == "failed" for server in servers
    )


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

"""A seat's notes: short texts that it wrote, for its later turns.

A note belongs to the seat, and to no version or conversation of it. It is never changed. It can be
struck, with a reason, and then stays on record. The migration has a trigger that holds both.
"""

from datetime import UTC, datetime

from django.db import transaction
from django.db.models import QuerySet
from ninja import Schema
from pydantic import ConfigDict, Field

from poros.thinking.models import Note, Turn
from poros.thinking.texts import fault_of, longest

# The most characters of a note, and of the reason that one is struck with.
LONGEST_NOTE = 1_000
# The most notes of a seat that stand at a time.
MOST_NOTES = 50


class NoteError(Exception):
    """A note cannot be written or struck. The message says why, and what to do."""


class NewNote(Schema):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(
        description="What a later turn of yours needs and would not find again.",
        json_schema_extra=longest(LONGEST_NOTE),
    )


class Strike(Schema):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(
        description="Why it no longer holds.", json_schema_extra=longest(LONGEST_NOTE)
    )


class Kept(Schema):
    """A note as its seat gets it."""

    id: int
    text: str
    written_at: datetime
    written_turn_id: int
    struck_at: datetime | None
    struck_turn_id: int | None
    reason: str | None


def notes_of(seat: str, *, struck: bool) -> QuerySet[Note]:
    """The seat's standing notes, and with `struck` the struck ones among them, oldest first."""
    notes = Note.objects.filter(seat=seat).order_by("id")
    return notes if struck else notes.filter(struck_at=None)


@transaction.atomic
def write(turn: Turn, text: str) -> Note:
    _check(text, "a note")
    seat = _alone_with_the_seat(turn)
    if notes_of(seat, struck=False).count() >= MOST_NOTES:
        raise NoteError(f"{MOST_NOTES} notes stand, which is the most: strike one first")
    return Note.objects.create(seat=seat, text=text, written_turn=turn)


@transaction.atomic
def strike(turn: Turn, number: int, reason: str) -> Note:
    _check(reason, "a reason")
    seat = _alone_with_the_seat(turn)
    note = notes_of(seat, struck=False).filter(id=number).first()
    if note is None:
        raise NoteError(f"you have no standing note {number}")
    note.struck_at, note.struck_turn, note.reason = datetime.now(UTC), turn, reason
    note.save(update_fields=["struck_at", "struck_turn", "reason"])
    return note


def told(seat: str, *, begun: bool) -> str:
    """What the seat is told of its notes before an update: all that stand when a conversation
    begins, and one line when it goes on."""
    standing = notes_of(seat, struck=False)
    if begun:
        return f"Standing notes: {standing.count()}. GET $POROS_API_URL/seats/notes lists them."
    listed = [f"Note {n.id}, {n.written_at:%Y-%m-%d %H:%M} UTC\n{n.text}" for n in standing]
    return "\n\n".join(["## Your standing notes", *(listed or ["None."])])


def _check(text: str, what: str) -> None:
    if fault := fault_of(text, what, LONGEST_NOTE):
        raise NoteError(fault)


def _alone_with_the_seat(turn: Turn) -> str:
    """Hold the turn's row, so that two requests of one turn cannot both take the last place. A seat
    has one turn at a time, so nobody else writes its notes."""
    Turn.objects.select_for_update().get(id=turn.id)
    return turn.version.seat

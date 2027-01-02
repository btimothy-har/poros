"""A seat's notes: through the tools, in a turn, and what the database holds to."""

import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import Client

from poros.thinking.models import Note, Turn
from poros.thinking.notes import LONGEST_NOTE, MOST_NOTES
from tests.conftest import InTurn, use


def texts(agent: Client, **given: object) -> list[str]:
    return [note["text"] for note in use(agent, "list_notes", **given)[1]]


def test_a_later_turn_of_the_seat_gets_its_note_and_another_seat_does_not(
    in_turn: InTurn,
) -> None:
    written: list[int] = []
    in_turn(
        "steady",
        lambda agent: written.append(use(agent, "write_note", text="An invented note")[1]["id"]),
    )

    def other(agent: Client) -> None:
        assert texts(agent, struck=True) == []
        struck = use(agent, "strike_note", note=written[0], reason="Invented")
        assert struck == (False, f"you have no standing note {written[0]}")

    in_turn("fresh", other)
    listed: list[list[str]] = []
    in_turn("steady", lambda agent: listed.append(texts(agent)))
    assert listed == [["An invented note"]]


def test_a_struck_note_leaves_the_list_and_stays_on_record(in_turn: InTurn) -> None:
    def two(agent: Client) -> None:
        use(agent, "write_note", text="The first")
        use(agent, "write_note", text="The second")

    wrote = in_turn("steady", two)
    first = Note.objects.earliest("id").id

    def strikes(agent: Client) -> None:
        assert use(agent, "strike_note", note=first, reason="An invented reason")[0]
        assert not use(agent, "strike_note", note=first, reason="Again")[0]
        assert texts(agent) == ["The second"]
        gone, _ = use(agent, "list_notes", struck=True)[1]
        turn = Turn.objects.latest("id").id
        assert (gone["text"], gone["reason"]) == ("The first", "An invented reason")
        assert (gone["written_turn_id"], gone["struck_turn_id"]) == (wrote, turn)

    struck = in_turn("steady", strikes)
    shown = StringIO()
    call_command("waker", "notes", "steady", stdout=shown)
    lines = [json.loads(line) for line in shown.getvalue().splitlines()]
    assert [(n["text"], n["reason"], n["struck_turn"]) for n in lines] == [
        ("The first", "An invented reason", struck),
        ("The second", None, None),
    ]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE thinking_note SET text = 'x'",
        "UPDATE thinking_note SET reason = 'x'",
        "UPDATE thinking_note SET struck_at = NULL, struck_turn_id = NULL, reason = NULL",
        "DELETE FROM thinking_note",
        "TRUNCATE thinking_note",
    ],
)
def test_the_database_refuses_to_change_or_delete_a_note(in_turn: InTurn, statement: str) -> None:
    def write_and_strike(agent: Client) -> None:
        _, note = use(agent, "write_note", text="Invented")
        use(agent, "strike_note", note=note["id"], reason="Invented")

    in_turn("steady", write_and_strike)
    with connection.cursor() as cursor:
        # Else the test's own open transaction stands in the way of TRUNCATE.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        with (
            pytest.raises(IntegrityError, match="a note is never changed"),
            transaction.atomic(),
        ):
            cursor.execute(statement)


def test_a_note_too_long_or_one_too_many_is_refused_and_not_stored(in_turn: InTurn) -> None:
    def act(agent: Client) -> None:
        assert use(agent, "write_note", text="x" * (LONGEST_NOTE + 1)) == (
            False,
            "a note has 1,000 characters at most, and this one has 1,001: write a shorter one",
        )
        assert not Note.objects.exists()
        for _ in range(MOST_NOTES):
            assert use(agent, "write_note", text="x" * LONGEST_NOTE)[0]
        full = "50 notes stand, which is the most: strike one first"
        assert use(agent, "write_note", text="One more") == (False, full)
        assert Note.objects.count() == MOST_NOTES
        oldest = Note.objects.earliest("id").id
        use(agent, "strike_note", note=oldest, reason="Invented")
        assert use(agent, "write_note", text="One more")[0]

    in_turn("steady", act)

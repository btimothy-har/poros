"""A seat's notes: through the API, with the pass of a turn, and what the database holds to."""

import json
from collections.abc import Callable
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import Client

from poros.thinking.models import Note, Turn
from poros.thinking.notes import LONGEST_NOTE, MOST_NOTES
from poros.thinking.turns import Caps, Waker, add_update
from tests.test_seats_api import Agent, NoUpdateError

type Act = Callable[[Client], None]
type InTurn = Callable[[str, Act], int]


@pytest.fixture
def in_turn(db: None, tmp_path: Path) -> InTurn:  # noqa: ARG001
    """Give the seat a turn, in which it calls the API with the turn's pass. Gives its number."""

    def run(seat: str, act: Act) -> int:
        def pause(_seconds: float) -> None:
            raise NoUpdateError

        definition = "model: invented\neffort: low\nresume: true\nprompt: Invented\n"
        (tmp_path / f"{seat}.yaml").write_text(definition)
        add_update(tmp_path, seat, "Invented")
        agent = Agent(lambda api_pass: act(Client(headers={"Authorization": f"Bearer {api_pass}"})))
        with pytest.raises(NoUpdateError):
            Waker(agent, Caps(9, 30, 9), tmp_path, [], lambda _said: None).run(pause)
        turn = Turn.objects.latest("id")
        assert turn.reason is None
        return turn.id

    return run


def write(agent: Client, text: str) -> tuple[int, Any]:
    answer = agent.post("/seats/notes", {"text": text}, content_type="application/json")
    return answer.status_code, answer.json()


def strike(agent: Client, note: int, reason: str) -> tuple[int, Any]:
    address = f"/seats/notes/{note}/strike"
    answer = agent.post(address, {"reason": reason}, content_type="application/json")
    return answer.status_code, answer.json()


def texts(agent: Client, query: str = "") -> list[str]:
    return [note["text"] for note in agent.get(f"/seats/notes{query}").json()]


def test_a_later_turn_of_the_seat_gets_its_note_and_another_seat_does_not(
    in_turn: InTurn,
) -> None:
    written: list[int] = []
    in_turn("steady", lambda agent: written.append(write(agent, "An invented note")[1]["id"]))

    def other(agent: Client) -> None:
        assert texts(agent, "?struck=true") == []
        refusal = {"detail": f"you have no standing note {written[0]}"}
        assert strike(agent, written[0], "Invented") == (422, refusal)

    in_turn("fresh", other)
    listed: list[list[str]] = []
    in_turn("steady", lambda agent: listed.append(texts(agent)))
    assert listed == [["An invented note"]]


def test_a_struck_note_leaves_the_list_and_stays_on_record(in_turn: InTurn) -> None:
    def two(agent: Client) -> None:
        write(agent, "The first")
        write(agent, "The second")

    wrote = in_turn("steady", two)
    first = Note.objects.earliest("id").id

    def strikes(agent: Client) -> None:
        assert strike(agent, first, "An invented reason")[0] == 200
        assert strike(agent, first, "Again")[0] == 422
        assert texts(agent) == ["The second"]
        gone, _ = agent.get("/seats/notes?struck=true").json()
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
        strike(agent, write(agent, "Invented")[1]["id"], "Invented")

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
        status, said = write(agent, "x" * (LONGEST_NOTE + 1))
        assert (status, said["detail"]) == (
            422,
            "a note has 1,000 characters at most, and this one has 1,001: write a shorter one",
        )
        assert not Note.objects.exists()
        for _ in range(MOST_NOTES):
            assert write(agent, "x" * LONGEST_NOTE)[0] == 201
        full = {"detail": "50 notes stand, which is the most: strike one first"}
        assert write(agent, "One more") == (422, full)
        assert Note.objects.count() == MOST_NOTES
        strike(agent, Note.objects.earliest("id").id, "Invented")
        assert write(agent, "One more")[0] == 201

    in_turn("steady", act)

"""The seats' tools: what the agent is given, and what comes of a call. The agent's program is the
stand-in, in turns of the waker, against the API as it is served. `sandbox/tests/reach.sh` has the
way there, through the gate."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import Any
from wsgiref.simple_server import WSGIServer, make_server

import pytest
from clickhouse_connect.driver.client import Client as ClickHouse
from django.core.handlers.wsgi import WSGIHandler
from django.core.signals import request_finished, request_started
from django.test import Client

from poros.thinking.models import Note, Turn
from poros.thinking.notes import LONGEST_NOTE
from poros.thinking.pages.messages import parts_of
from poros.thinking.query import MOST_CHARACTERS
from poros.thinking.turns import Caps, Waker, add_update
from tests.conftest import InTurn, NoUpdateError
from tests.test_engine import Quiet
from tests.test_waker import FRESH, STEADY, Process, Processes, define

SANDBOX = Path(__file__).parents[2] / "sandbox"
NOTES, QUERY = "mcp__poros__notes", "mcp__poros__query"

type Turns = Callable[..., Turn]


class Served(Process):
    """Answers the program's requests while it waits for its lines, from this very thread, so that
    the API sees the test's own transaction."""

    server: WSGIServer

    def lines(self) -> Iterator[str]:
        lines: Queue[str] = Queue()

        def read() -> None:
            for line in super(Served, self).lines():
                lines.put(line)

        reading = Thread(target=read)
        reading.start()
        while reading.is_alive() or not lines.empty():
            self.server.handle_request()
            try:
                yield lines.get_nowait()
            except Empty:
                continue


@pytest.fixture
def turn(db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Turns]:  # noqa: ARG001
    """Give a seat a turn in which the stand-in carries out the lines. It gets the image's own file
    of servers, but for the address and the name of the variable with the pass."""
    # Django closes its connection around a request, and with it would go the test's transaction.
    for signal in (request_started, request_finished):
        monkeypatch.setattr(signal, "send", lambda **_options: [])
    monkeypatch.setattr("tests.test_waker.Process", Served)
    with make_server("127.0.0.1", 0, WSGIHandler(), handler_class=Quiet) as server:
        server.timeout = 0.02
        Served.server = server
        given = (SANDBOX / "managed-mcp.json").read_text()
        here = f"http://127.0.0.1:{server.server_port}"
        given = given.replace("http://api:8000", here).replace("POROS_API_TOKEN", "PASS")
        (tmp_path / "managed-mcp.json").write_text(given)
        monkeypatch.setenv("STAND_IN_MANAGED", str(tmp_path))
        seats = tmp_path / "seats"
        seats.mkdir()
        define(seats, "steady", STEADY)
        define(seats, "fresh", FRESH)

        def pause(_seconds: float) -> None:
            raise NoUpdateError

        def run(*lines: str, seat: str = "steady") -> Turn:
            add_update(seats, seat, "\n".join(lines))
            program = Processes(tmp_path / "own")
            with pytest.raises(NoUpdateError):
                Waker(program, Caps(9, 30, 9), seats, [], lambda _said: None, lambda: None).run(
                    pause
                )
            turn = Turn.objects.latest("id")
            assert turn.reason is None
            return turn

        yield run


def call(tool: str, **arguments: object) -> str:
    return f"call: {tool} {json.dumps(arguments)}"


def results(turn: Turn) -> list[tuple[str, bool]]:
    """What the agent got back from each call, and whether as an error."""
    lines = turn.messages.filter(kind="user").order_by("number").values_list("line", flat=True)
    blocks = [json.loads(line)["message"]["content"][0] for line in lines]
    return [(block["content"][0]["text"], block.get("is_error", False)) for block in blocks]


def test_a_turn_begins_with_the_two_tools_and_what_each_field_is_for(turn: Turns) -> None:
    for _ in range(2):  # The second resumes the conversation.
        begun = json.loads(turn("Invented").messages.get(number=1).line)
        assert begun["mcp_servers"] == [{"name": "poros", "status": "connected"}]
        assert list(begun["described"]) == [NOTES, QUERY]
        for tool in begun["described"].values():
            assert tool["description"]
            assert tool["inputSchema"]["type"] == "object"
            for field in tool["inputSchema"]["properties"].values():
                assert field["type"] and field["description"]


def test_a_note_by_the_tool_has_its_seat_and_turn_and_no_other_seat_gets_it(turn: Turns) -> None:
    wrote = turn(call(NOTES, action="write", text="An invented note"))
    other = turn(call(NOTES, action="list", struck=True), seat="fresh")
    later = turn(call(NOTES, action="list"))
    note = Note.objects.get()
    assert (note.seat, note.text, note.written_turn) == ("steady", "An invented note", wrote)
    [(written, _)], [(listed, _)] = results(wrote), results(later)
    assert json.loads(listed) == [json.loads(written)]
    assert json.loads(written)["id"] == note.id
    assert results(other) == [("[]", False)]


@pytest.mark.parametrize(
    ("tool", "arguments", "said"),
    [
        pytest.param(NOTES, {}, "action: Field required", id="a missing field"),
        pytest.param(
            NOTES,
            {"action": "strike"},
            "action: Input should be 'write' or 'list'",
            id="an unknown action",
        ),
        pytest.param(
            NOTES,
            {"action": "write", "text": 5},
            "text: Input should be a valid string",
            id="a wrong type",
        ),
        pytest.param(
            NOTES,
            {"action": "write", "text": "a", "seat": "fresh"},
            "seat: Extra inputs are not permitted",
            id="an unknown field",
        ),
        pytest.param(
            NOTES,
            {"action": "list", "text": "a"},
            "text: Only `write` takes it",
            id="a field of the other action",
        ),
        pytest.param(QUERY, {}, "sql: Field required", id="a query without a statement"),
    ],
)
def test_a_wrong_input_is_refused_with_its_field_before_our_code_runs(
    turn: Turns,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    arguments: dict[str, object],
    said: str,
) -> None:
    ran: list[object] = []
    for name in ("write", "notes_of", "ask"):
        monkeypatch.setattr(f"poros.thinking.tools.{name}", lambda *_, **__: ran.append(1))
    assert results(turn(call(tool, **arguments))) == [(said, True)]
    assert ran == []


def test_a_refusal_by_our_code_reaches_the_agent_as_an_error_with_its_reason(turn: Turns) -> None:
    long = call(NOTES, action="write", text="x" * (LONGEST_NOTE + 1))
    [(said, failed)] = results(turn(long))
    assert said.startswith("a note has 1,000 characters at most, and this one has 1,001")
    assert failed
    assert not Note.objects.exists()


def test_a_query_gives_exact_rows_and_a_long_answer_is_cut_and_says_so(
    turn: Turns,
    clickhouse: ClickHouse,  # noqa: ARG001
) -> None:
    exact = (
        "SELECT toDecimal128('88888888888888888888.123456789012345678', 18) AS open, 'AAA' AS code"
    )
    asked = turn(
        call(QUERY, sql=exact),
        call(QUERY, sql="SELECT number AS n FROM numbers(1000000)"),
        call(QUERY, sql="SELECT 1 AS n FORMAT JSONEachRow"),
    )
    short, (long, failed), named = results(asked)
    assert short == ("open\tcode\n88888888888888888888.123456789012345678\tAAA", False)
    assert named == ('{"n":1}', False)
    first, _, rows = long.partition("\n\n")
    assert first.startswith("CUT: this is only the start of the answer")
    assert not failed
    assert len(rows) <= MOST_CHARACTERS
    # Whole rows, from the first on.
    numbers = rows.split("\n")[1:]
    assert numbers == [str(number) for number in range(len(numbers))]


def test_a_query_that_would_write_or_that_fails_is_an_error_with_the_reason(
    turn: Turns, clickhouse: ClickHouse
) -> None:
    clickhouse.command("CREATE TABLE kept (a Int8) ORDER BY a")
    table = f"{clickhouse.database}.kept"
    asked = turn(
        call(QUERY, sql=f"INSERT INTO {table} VALUES (1)"),
        call(QUERY, sql=f"DROP TABLE {table}"),
        call(QUERY, sql="SELECT nothing FROM nowhere"),
        call(QUERY, sql="SELECT 1; SELECT 2"),
    )
    found = results(asked)
    assert all(failed for _, failed in found)
    for (said, _), name in zip(
        found, ("READONLY", "READONLY", "UNKNOWN_TABLE", "SYNTAX_ERROR"), strict=True
    ):
        assert said.startswith("ClickHouse refused: ")
        assert name in said
    assert clickhouse.query(f"SELECT count() FROM {table}").result_rows == [(0,)]


def test_the_pages_show_a_call_and_its_result_without_their_wrapping(turn: Turns) -> None:
    sql = "SELECT 1 AS one,\n  'AAA' AS code"
    asked = turn(call(QUERY, sql=sql), call(NOTES, action="write", text=" "))
    lines = asked.messages.order_by("number").values_list("line", flat=True)
    shown = [(part.label, part.text.whole, part.error) for line in lines for part in parts_of(line)]
    assert shown[1:5] == [
        (f"tool call: {QUERY}", f"sql: {sql}", False),
        ("tool result", "one\tcode\n1\tAAA", False),
        (f"tool call: {NOTES}", "action: write\ntext:  ", False),
        ("tool result: an error", "a note needs a text", True),
    ]


def test_only_a_running_turn_is_answered_and_only_one_message_at_a_time(in_turn: InTurn) -> None:
    def ask(agent: Client, body: object, **headers: str) -> tuple[int, Any]:
        answer = agent.post("/seats/mcp", body, content_type="application/json", headers=headers)
        return answer.status_code, answer.json() if answer.content else None

    listing = {"jsonrpc": "2.0", "id": 7, "method": "tools/list"}

    def act(agent: Client) -> None:
        assert ask(agent, listing)[0] == 200
        assert agent.get("/seats/mcp").status_code == 405
        # A client that asks for the newer revision first falls back on a 400.
        assert ask(agent, listing, **{"MCP-Protocol-Version": "2026-07-28"})[0] == 400
        assert ask(agent, [listing])[0] == 400
        assert ask(agent, listing, Origin="http://example.invalid")[0] == 403
        _, unknown = ask(agent, listing | {"method": "tools/call", "params": {"name": "strike"}})
        assert unknown["error"] == {"code": -32602, "message": "Unknown tool: strike"}

    in_turn("steady", act)
    assert ask(Client(headers={"Authorization": "Bearer another"}), listing)[0] == 401


def test_the_sandbox_has_that_one_server_and_the_name_of_the_pass_alone() -> None:
    [server] = json.loads((SANDBOX / "managed-mcp.json").read_text())["mcpServers"].values()
    settings = json.loads((SANDBOX / "managed-settings.json").read_text())
    assert settings["allowManagedMcpServersOnly"] is True
    assert settings["allowedMcpServers"] == [{"serverUrl": server["url"]}]
    assert server["headers"] == {"Authorization": "Bearer ${POROS_API_TOKEN}"}

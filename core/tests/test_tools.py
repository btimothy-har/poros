"""The seats' tools: what the agent is given, and what comes of a call. The agent's program is the
stand-in, in turns of the waker, against the API as it is served. `sandbox/tests/reach.sh` has the
way there, through the gate."""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import Any
from wsgiref.simple_server import WSGIServer, make_server

import httpx
import pytest
import yaml
from clickhouse_connect.driver.client import Client as ClickHouse
from django.core.handlers.wsgi import WSGIHandler
from django.core.signals import request_finished, request_started
from django.test import Client
from pytest_django.fixtures import Settings

from poros.thinking import mcp, theses
from poros.thinking.models import Claim, Lookup, Note, Thesis, Turn, Verdict
from poros.thinking.notes import LONGEST_NOTE
from poros.thinking.pages.messages import parts_of
from poros.thinking.query import MOST_CHARACTERS
from poros.thinking.tools import TOOLS
from poros.thinking.turns import Caps, Waker, add_update
from poros.warehouse.identity.register import admit
from tests.conftest import InTurn, NoUpdateError, Provider
from tests.test_engine import Quiet
from tests.test_waker import FRESH, STEADY, Process, Processes, define

SANDBOX = Path(__file__).parents[2] / "sandbox"
# A morning in New York, and one after the claim's due day.
WRITTEN, LATER = datetime(2027, 1, 4, 15, tzinfo=UTC), datetime(2027, 1, 6, 15, tzinfo=UTC)
ADMITTED = datetime(2026, 12, 1, tzinfo=UTC)
CLAIM = {"statement": "An invented claim", "due": "2027-01-05", "probability": "0.65"}
THESIS = {
    "security": 1,
    "price_assumes": "An invented assumption",
    "view": "An invented view",
    "wrong_if": "Invented",
    "horizon": "2027-06-30",
    "claims": [CLAIM],
}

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


@pytest.fixture
def company(db: None, archive: Path) -> None:  # noqa: ARG001
    """Security 1, whose code is AAA."""
    assert admit("AAA", figi="INVENTED-AAA", cik=None, at=ADMITTED) == 1


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Set the clock of the theses."""
    return lambda moment: monkeypatch.setattr(theses, "now", lambda: moment)


def call(tool: str, **arguments: object) -> str:
    return f"call: mcp__poros__{tool} {json.dumps(arguments)}"


def results(turn: Turn) -> list[tuple[str, bool]]:
    """What the agent got back from each call, and whether as an error."""
    lines = turn.messages.filter(kind="user").order_by("number").values_list("line", flat=True)
    blocks = [json.loads(line)["message"]["content"][0] for line in lines]
    return [(block["content"][0]["text"], block.get("is_error", False)) for block in blocks]


def given(turn: Turn) -> list[Any]:
    """The same of calls that went well, read."""
    found = results(turn)
    assert not any(failed for _, failed in found), found
    return [json.loads(text) for text, _ in found]


def test_a_turn_begins_with_every_tool_and_what_each_field_is_for(turn: Turns) -> None:
    for _ in range(2):  # The second resumes the conversation.
        begun = json.loads(turn("Invented").messages.get(number=1).line)
        assert begun["mcp_servers"] == [{"name": "poros", "status": "connected"}]
        names = [name.removeprefix("mcp__poros__") for name in begun["described"]]
        assert names == [
            *("query", "tables", "fundamentals"),
            *("list_theses", "hand_in_thesis"),
            *("list_notes", "write_note", "strike_note"),
            *("read_claim", "rule_on_claim"),
        ]
        for tool in begun["described"].values():
            schema = tool["inputSchema"]
            assert tool["description"]
            assert schema["type"] == "object"
            for part in (schema, *schema.get("$defs", {}).values()):
                for field in part.get("properties", {}).values():
                    assert field.get("type") or field["anyOf"]
                    assert field["description"]


def test_nothing_that_a_seat_reads_of_its_tools_or_tables_has_the_engines_name() -> None:
    models = [
        yaml.safe_load(file.read_text()).get("models", [])
        for file in (Path(__file__).parents[2] / "dbt" / "models").glob("*.yml")
    ]
    told = [(name, str(mcp.described(name))) for name in TOOLS]
    told += [(str(one["name"]), str(one)) for found in models for one in found]
    assert len(told) > len(TOOLS)
    assert [name for name, text in told if "poros" in text.lower()] == []


def test_notes_by_the_tools_have_their_seat_and_turn_and_no_other_seat_gets_them(
    turn: Turns,
) -> None:
    wrote = turn(call("write_note", text="The first"), call("write_note", text="The second"))
    first, second = Note.objects.order_by("id")
    assert [note["id"] for note in given(wrote)] == [first.id, second.id]
    assert (first.seat, first.text, first.written_turn) == ("steady", "The first", wrote)
    strike = call("strike_note", note=first.id, reason="Invented")
    other = turn(call("list_notes", struck=True), strike, seat="fresh")
    assert results(other) == [("[]", False), (f"you have no standing note {first.id}", True)]
    later = turn(strike, call("list_notes"), call("list_notes", struck=True))
    struck, standing, every = given(later)
    first.refresh_from_db()
    assert (first.struck_turn, first.reason) == (later, "Invented")
    assert standing == [given(wrote)[1]]
    assert every == [struck, *standing]


@pytest.mark.usefixtures("company")
def test_a_thesis_and_a_verdict_by_the_tools_are_on_record_as_their_seats(
    turn: Turns, at: Callable[[datetime], None]
) -> None:
    at(WRITTEN)
    wrote = turn(call("hand_in_thesis", **THESIS))
    thesis, claim = Thesis.objects.get(), Claim.objects.get()
    [handed_in] = given(wrote)
    assert (thesis.seat, thesis.turn, thesis.view) == ("steady", wrote, "An invented view")
    assert (thesis.price_assumes, str(thesis.horizon)) == ("An invented assumption", "2027-06-30")
    assert (handed_in["id"], handed_in["security"]) == (thesis.id, 1)
    assert handed_in["claims"] == [{"id": claim.id, **CLAIM, "verdict": None}]
    at(LATER)
    ruling = call("rule_on_claim", claim=claim.id, outcome="did_not", evidence="Invented evidence")
    [(said, failed)] = results(turn(ruling))
    assert (said, failed) == (
        f"claim {claim.id} is your seat's own, and only another seat rules on it",
        True,
    )
    judging = turn(
        call("list_theses", replaced=True), call("read_claim", claim=claim.id), ruling, seat="fresh"
    )
    none, read, ruled = given(judging)
    assert none == []
    assert sorted(read) == ["due", "id", "security", "statement", "verdict", "written_on"]
    verdict = Verdict.objects.get()
    assert (verdict.seat, verdict.turn, verdict.outcome) == ("fresh", judging, "did_not")
    replacing = call(
        "hand_in_thesis",
        **THESIS | {"replaces": thesis.id, "claims": [CLAIM | {"due": "2027-02-01"}]},
    )
    newer, current, every = given(
        turn(replacing, call("list_theses"), call("list_theses", replaced=True))
    )
    assert current == [newer]
    assert [one["id"] for one in every] == [thesis.id, newer["id"]]
    assert every[0]["claims"][0]["verdict"] == ruled


@pytest.mark.usefixtures("company")
def test_a_lookup_by_the_tool_gives_the_part_and_is_on_record_with_its_turn(
    turn: Turns,
    provider: Provider,
    settings: Settings,
) -> None:
    settings.LOOKUP_UNITS_A_DAY = "10"
    answer = b'{"Reports": {"2026-06-30": {"total": 1.50}, "2026-09-30": {"total": 2.50}}}'
    provider(lambda _request: httpx.Response(200, content=answer))
    asked = turn(
        call("fundamentals", security=1),
        call("fundamentals", security=1, part=["Reports"], newest=1),
        call("fundamentals", security=1, part=["Nowhere"]),
        call("fundamentals", security=2),
    )
    (listed, _), (part, _), nowhere, unknown = results(asked)
    assert [one["name"] for one in json.loads(listed)["parts"]] == ["Reports"]
    assert json.loads(part)["content"] == {"2026-09-30": {"total": "2.50"}}
    assert nowhere[1] and "(by the answer of 2" in nowhere[0]
    assert unknown == ("security 2 is not admitted", True)
    assert [lookup.turn for lookup in Lookup.objects.all()] == [asked] * 4


@pytest.mark.parametrize(
    ("tool", "arguments", "said"),
    [
        pytest.param("write_note", {}, "text: Field required", id="a missing field"),
        pytest.param(
            "write_note", {"text": 5}, "text: Input should be a valid string", id="a wrong type"
        ),
        pytest.param(
            "write_note",
            {"text": "a", "seat": "fresh"},
            "seat: Extra inputs are not permitted",
            id="an unknown field",
        ),
        pytest.param(
            "hand_in_thesis",
            THESIS | {"claims": [CLAIM, CLAIM | {"probability": 0.5}]},
            "claims.1.probability: Input should be a valid string",
            id="a field of a claim",
        ),
        pytest.param(
            "fundamentals",
            {"security": 1, "newest": 0},
            "newest: Input should be greater than 0",
            id="a number out of range",
        ),
        pytest.param("query", {}, "sql: Field required", id="a query without a statement"),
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
    for name in ("write", "hand_in", "look_up", "ask"):
        monkeypatch.setattr(f"poros.thinking.tools.{name}", lambda *_, **__: ran.append(1))
    assert results(turn(call(tool, **arguments))) == [(said, True)]
    assert ran == []


@pytest.mark.usefixtures("company")
@pytest.mark.parametrize(
    ("tool", "arguments", "said"),
    [
        pytest.param(
            "write_note",
            {"text": "x" * (LONGEST_NOTE + 1)},
            "a note has 1,000 characters at most, and this one has 1,001: write a shorter one",
            id="a note that is too long",
        ),
        pytest.param(
            "hand_in_thesis",
            THESIS | {"claims": [CLAIM, CLAIM | {"due": "2027-01-04"}]},
            "the due day of claim 2 is 2027-01-04, which is not later than today, 2027-01-04 in "
            "New York",
            id="a claim that is due today",
        ),
        pytest.param(
            "hand_in_thesis",
            THESIS | {"claims": [CLAIM | {"probability": "1.0"}]},
            "the probability of claim 1 is not a decimal above 0 and below 1 with 4 digits after "
            "the point at most, as 0.65 is one",
            id="a probability of 1",
        ),
    ],
)
def test_a_refusal_by_our_code_is_an_error_with_its_reason_and_stores_nothing(
    turn: Turns,
    at: Callable[[datetime], None],
    tool: str,
    arguments: dict[str, object],
    said: str,
) -> None:
    at(WRITTEN)
    assert results(turn(call(tool, **arguments))) == [(said, True)]
    for kind in (Note, Thesis, Claim):
        assert not kind._default_manager.exists()


def test_a_query_gives_exact_rows_and_a_long_answer_is_cut_and_says_so(
    turn: Turns,
    clickhouse: ClickHouse,  # noqa: ARG001
) -> None:
    exact = (
        "SELECT toDecimal128('88888888888888888888.123456789012345678', 18) AS open, 'AAA' AS code"
    )
    asked = turn(
        call("query", sql=exact),
        call("query", sql="SELECT number AS n FROM numbers(1000000)"),
        call("query", sql="SELECT 1 AS n FORMAT JSONEachRow"),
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
        call("query", sql=f"INSERT INTO {table} VALUES (1)"),
        call("query", sql=f"DROP TABLE {table}"),
        call("query", sql="SELECT nothing FROM nowhere"),
        call("query", sql="SELECT 1; SELECT 2"),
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
    asked = turn(call("query", sql=sql), call("write_note", text=" "))
    lines = asked.messages.order_by("number").values_list("line", flat=True)
    shown = [(part.label, part.text.whole, part.error) for line in lines for part in parts_of(line)]
    assert shown[1:5] == [
        ("tool call: mcp__poros__query", f"sql: {sql}", False),
        ("tool result", "one\tcode\n1\tAAA", False),
        ("tool call: mcp__poros__write_note", "text:  ", False),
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
        _, unknown = ask(agent, listing | {"method": "tools/call", "params": {"name": "plan"}})
        assert unknown["error"] == {"code": -32602, "message": "Unknown tool: plan"}

    in_turn("steady", act)
    assert ask(Client(headers={"Authorization": "Bearer another"}), listing)[0] == 401


def test_the_sandbox_has_that_one_server_and_the_name_of_the_pass_alone() -> None:
    [server] = json.loads((SANDBOX / "managed-mcp.json").read_text())["mcpServers"].values()
    settings = json.loads((SANDBOX / "managed-settings.json").read_text())
    assert settings["allowManagedMcpServersOnly"] is True
    assert settings["allowedMcpServers"] == [{"serverUrl": server["url"]}]
    assert server["headers"] == {"Authorization": "Bearer ${POROS_API_TOKEN}"}

"""The waker with its queue, its turns and its messages. The agent's program is the stand-in in
`sandbox/stand_in`, run as a plain process. `sandbox/tests/reach.sh` runs it in its container."""

import json
import os
import re
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from io import StringIO
from pathlib import Path

import psycopg
import pytest
import yaml
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from pytest_django.fixtures import Settings

from poros.thinking import notes, sandbox, turns
from poros.thinking.models import Conversation, Message, Note, Turn, Update, Version
from poros.thinking.seats import Definition, version_of
from poros.thinking.turns import Caps, ProgramError, Waker, add_update
from poros.warehouse.management.records import configure_logfire
from poros.warehouse.universe.models import Universe
from tests.conftest import Alert, Logfire

STAND_IN = Path(__file__).parents[2] / "sandbox" / "stand_in" / "claude"
SECRET = "an-invented-login"
# Two invented seats. The first goes on with one conversation, and the other begins one every turn.
STEADY = {
    "model": "model-a",
    "effort": "low",
    "resume": True,
    "prompt": "You are steady.\nInvented.",
}
FRESH = {
    "model": "model-b",
    "effort": "max",
    "resume": False,
    "prompt": "You are fresh.\nInvented.",
}
ENDED, FAILED = Turn.State.ENDED, Turn.State.FAILED

type Run = Callable[..., list[str]]


class NoUpdateError(Exception):
    """Ends the waker's loop when it would wait."""


class Process:
    """The stand-in as a process, with all that it starts."""

    def __init__(self, own: Path, api_pass: str, arguments: list[str]) -> None:
        self.asked = False
        text = (own / "instructions" / sandbox.TEXT).open("rb")
        self.process = subprocess.Popen(
            [sys.executable, STAND_IN, *arguments, "--add-dir", str(own / "instructions")],
            cwd=own / "permanent",
            env={
                **os.environ,
                "CLAUDE_CONFIG_DIR": str(own / "transcripts"),
                "LOGIN": SECRET,
                "PASS": api_pass,
            },
            stdin=text,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        text.close()

    def lines(self) -> Iterator[str]:
        assert self.process.stdout
        yield from self.process.stdout

    def ask_to_end(self) -> None:
        self.asked = True
        self.process.send_signal(signal.SIGINT)

    def remove(self) -> None:
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)

    def exit_code(self) -> int:
        return self.process.wait()


class Processes:
    """Starts the stand-in in its seat's own folders, and keeps what it started."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.started: list[Process] = []
        self.passes: list[str] = []
        self.cleared = 0

    def start(self, version: Version, api_pass: str, arguments: list[str], text: str) -> Process:
        own = sandbox.prepare(self.folder, version, text)
        self.passes.append(api_pass)
        self.started.append(Process(own, api_pass, arguments))
        return self.started[-1]

    def clear(self) -> None:
        self.cleared += 1


@pytest.fixture
def program(tmp_path: Path) -> Processes:
    return Processes(tmp_path / "own")


@pytest.fixture
def seats(tmp_path: Path) -> Path:
    """The folder with the two seats' files."""
    folder = tmp_path / "seats"
    folder.mkdir()
    define(folder, "steady", STEADY)
    define(folder, "fresh", FRESH)
    return folder


def define(folder: Path, seat: str, definition: dict[str, object]) -> None:
    (folder / f"{seat}.yaml").write_text(yaml.safe_dump(definition))


@pytest.fixture
def run(db: None, program: Processes, seats: Path) -> Run:  # noqa: ARG001
    """Leave updates, run the waker until it has no more to do, and give what it said. An update is
    for the steady seat, or a pair of a seat and a text."""

    def run_waker(
        *updates: str | tuple[str, str], a_day: int = 100, seconds: int = 30, steps: int = 9
    ) -> list[str]:
        for update in updates:
            add_update(seats, *(("steady", update) if isinstance(update, str) else update))
        said: list[str] = []

        def pause(_seconds: float) -> None:
            raise NoUpdateError

        with pytest.raises(NoUpdateError):
            caps = Caps(a_day, seconds, steps)
            Waker(program, caps, seats, [SECRET], said.append, lambda: None).run(pause)
        return said

    return run_waker


def outcomes() -> list[tuple[str, str | None]]:
    return list(Turn.objects.order_by("id").values_list("state", "reason"))


def ran() -> list[tuple[str, int, str]]:
    """Each turn's seat, version and update, in the order of the turns."""
    values = Turn.objects.order_by("id").values_list(
        "version__seat", "version__number", "update__text"
    )
    return list(values)


def begun(turn: Turn) -> dict[str, object]:
    """The program's first line, in which the stand-in shows what it got."""
    line: dict[str, object] = json.loads(turn.messages.get(number=1).line)
    return line


def open_turn(text: str, conversation: Conversation) -> Turn:
    version = version_of("steady", Definition("model-a", "low", resume=True, prompt="Invented"))
    update = Update.objects.create(seat="steady", text=text)
    return Turn.objects.create(
        update=update, conversation=conversation, version=version, pass_hash=text
    )


def last_answer(turn: Turn) -> str:
    result = turn.messages.filter(kind="result").get()
    answer: str = json.loads(result.line)["result"]
    return answer


def test_two_updates_are_two_turns_of_one_conversation_and_the_second_remembers_the_first(
    run: Run,
) -> None:
    run("The first", "The second")
    first, second = Turn.objects.order_by("id")
    assert first.conversation == second.conversation
    assert last_answer(first) == "I was told before: nothing"
    assert "The first" in last_answer(second)
    assert [first.update.text, second.update.text] == ["The first", "The second"]
    for turn in (first, second):
        kept = turn.messages.order_by("id").values_list("number", "kind")
        assert list(kept) == [(1, "system"), (2, "assistant"), (3, "result")]
        assert (turn.state, turn.steps) == (ENDED, 1)
        assert turn.ended_at is not None
        assert turn.ended_at > turn.started_at


def test_updates_of_two_seats_get_their_turns_in_the_order_they_came(run: Run) -> None:
    run(("fresh", "1"), ("steady", "2"), ("steady", "3"), ("fresh", "4"))
    assert ran() == [("fresh", 1, "1"), ("steady", 1, "2"), ("steady", 1, "3"), ("fresh", 1, "4")]
    one, two, three, four = Turn.objects.order_by("id")
    for earlier, later in ((one, two), (two, three), (three, four)):
        assert earlier.ended_at is not None
        assert earlier.ended_at <= later.started_at
    assert two.conversation == three.conversation
    assert len({one.conversation_id, two.conversation_id, four.conversation_id}) == 3
    assert "2" in last_answer(three)
    assert last_answer(four) == "I was told before: nothing"


def test_the_program_gets_the_model_the_effort_and_the_prompt_of_its_seat(
    run: Run, program: Processes
) -> None:
    run(("steady", "1"), ("fresh", "2"))
    # Of these the program reads only CLAUDE.md by itself.
    instructions = program.folder / "steady" / "instructions"
    assert sorted(file.name for file in instructions.iterdir()) == ["CLAUDE.md", "update.txt"]
    got = [begun(turn) for turn in Turn.objects.order_by("id")]
    assert [(line["model"], line["effort"], line["instructions"]) for line in got] == [
        ("model-a", "low", "You are steady.\nInvented."),
        ("model-b", "max", "You are fresh.\nInvented."),
    ]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"model": "model-c"}, id="model"),
        pytest.param({"effort": "high"}, id="effort"),
        pytest.param({"resume": False}, id="resume"),
        pytest.param({"prompt": "You are another."}, id="prompt"),
        pytest.param({"wakes_on": ["day"]}, id="wakes_on"),
        pytest.param({"universe": "invented"}, id="universe"),
    ],
)
def test_a_changed_value_gives_a_new_version_and_conversation_and_leaves_the_other_seat_alone(
    run: Run, seats: Path, change: dict[str, object]
) -> None:
    day = date(2027, 1, 4)
    Universe.objects.create(name="invented", first_day=day, last_day=day)
    run(("steady", "1"), ("fresh", "2"))
    define(seats, "steady", STEADY | change)
    run(("steady", "3"), ("fresh", "4"))
    assert ran() == [("steady", 1, "1"), ("fresh", 1, "2"), ("steady", 2, "3"), ("fresh", 1, "4")]
    first, _, third, _ = Turn.objects.order_by("id")
    assert first.conversation != third.conversation
    versions = Version.objects.filter(seat="steady").order_by("number")
    kept = list(versions.values("model", "effort", "resume", "prompt", "wakes_on", "universe"))
    by_hand: dict[str, object] = {"wakes_on": [], "universe": None}
    assert kept == [STEADY | by_hand, STEADY | by_hand | change]


def test_a_changed_comment_gives_no_new_version(run: Run, seats: Path) -> None:
    run("1")
    file = seats / "steady.yaml"
    file.write_text("# Invented\n" + file.read_text())
    run("2")
    assert ran() == [("steady", 1, "1"), ("steady", 1, "2")]


@pytest.mark.parametrize(
    "statement", ["UPDATE thinking_version SET model = 'x'", "DELETE FROM thinking_version"]
)
def test_the_database_refuses_to_change_or_delete_a_version(run: Run, statement: str) -> None:
    run("1")
    with (
        pytest.raises(IntegrityError, match="a change of a seat is another version"),
        connection.cursor() as cursor,
    ):
        cursor.execute(statement)


GOOD = yaml.safe_dump(STEADY)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        pytest.param(None, "there is no file steady.yaml", id="missing"),
        pytest.param("model: [", "the file is not YAML, at line 1", id="not YAML"),
        pytest.param("", "the file is not a list of keys with their values", id="empty"),
        pytest.param("a text", "the file is not a list of keys with their values", id="a text"),
        pytest.param("model: a\nresume: true\nprompt: b", "effort missing", id="a value missing"),
        pytest.param(
            "Invented words: x\n" + GOOD,
            "line 1 has a key that is none of model, effort, resume, prompt, wakes_on, universe",
            id="an unknown key",
        ),
        pytest.param("model: x\n" + GOOD, "model is there twice", id="a key twice"),
        pytest.param(
            GOOD.replace("low", "lower"),
            "effort is none of low, medium, high, xhigh, max",
            id="an unknown effort",
        ),
        pytest.param(
            GOOD.replace("resume: true", "resume: 1"),
            "resume is neither true nor false",
            id="a resume that is a number",
        ),
        pytest.param(
            GOOD + "wakes_on: [day, invented]",
            "wakes_on has a word that is none of day, claim",
            id="an unknown wake-up",
        ),
        pytest.param(
            GOOD + "universe: unheard-of",
            "universe names none that is loaded",
            id="a universe that there is not",
        ),
        pytest.param(GOOD + "universe: 5", "universe is not a text, or is empty", id="no name"),
        pytest.param(GOOD + "wakes_on: day", "wakes_on is not a list", id="no list of wake-ups"),
        pytest.param(
            GOOD.replace("model-a", '"\\0"'),
            "model is not a text, or is empty",
            id="a zero byte",
        ),
        pytest.param(
            GOOD.replace("resume: true", "resume: !!bool maybe"),
            "the file is not YAML that can be read",
            id="a value that does not fit its tag",
        ),
    ],
)
def test_a_seat_whose_file_cannot_be_used_waits_while_the_other_goes_on_until_it_is_repaired(
    run: Run, seats: Path, settings: Settings, content: str | None, reason: str
) -> None:
    settings.SEATS_DIR = str(seats)
    add_update(seats, "steady", "1")
    file = seats / "steady.yaml"
    if content is None:
        file.unlink()
    else:
        file.write_text(content)
    said = run(("fresh", "2"), ("fresh", "3"))
    assert ran() == [("fresh", 1, "2"), ("fresh", 1, "3")]
    assert said.count(f"seat steady waits: {reason}") == 1
    shown = StringIO()
    call_command("waker", "seats", stdout=shown)
    assert [json.loads(line) for line in shown.getvalue().splitlines()] == [
        {"seat": "fresh", "version": 1, "updates": 0, "state": "ready"},
        {"seat": "steady", "version": None, "updates": 1, "state": f"waits: {reason}"},
    ]
    define(seats, "steady", STEADY)
    run()
    assert ran()[-1] == ("steady", 1, "1")


def test_a_message_is_stored_while_the_program_still_runs(
    run: Run, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    go_on = tmp_path / "go-on"
    stored_meanwhile: list[str] = []

    class Watched(Process):
        def lines(self) -> Iterator[str]:
            for line in super().lines():
                yield line
                # The program waits for the file now, so only its first messages can be there.
                if "tool_use" in line and not go_on.exists():
                    stored_meanwhile.extend(
                        Message.objects.order_by("id").values_list("kind", flat=True)
                    )
                    assert self.process.poll() is None
                    go_on.touch()

    monkeypatch.setattr("tests.test_waker.Process", Watched)
    run(f"run: until [ -e {go_on} ]; do sleep 0.01; done")
    assert stored_meanwhile == ["system", "assistant"]
    assert outcomes() == [(ENDED, None)]


@pytest.mark.parametrize(
    ("update", "caps", "reason", "steps"),
    [
        pytest.param("crash", {}, "the program ended with code 3", None, id="a crash"),
        pytest.param(
            "say that it failed",
            {},
            "the program said that it failed",
            0,
            id="an error with code 0",
        ),
        pytest.param(
            "run: true\nrun: true",
            {"steps": 1},
            "the program said that it failed (error_max_turns)",
            1,
            id="too many steps",
        ),
        pytest.param(
            "run: sleep 60",
            {"seconds": 1},
            "it ran past its limit of 1 seconds",
            1,
            id="too long",
        ),
    ],
)
def test_a_turn_that_fails_is_recorded_and_reported_and_the_next_update_gets_its_turn(
    run: Run,
    sent: Logfire,
    settings: Settings,
    alert: Alert,
    update: str,
    caps: dict[str, int],
    reason: str,
    steps: int | None,
) -> None:
    settings.LOGFIRE_TOKEN, settings.LOGFIRE_ENVIRONMENT = "invented", "prod"
    configure_logfire()
    run(update, "Another", **caps)
    assert outcomes() == [(FAILED, reason), (ENDED, None)]
    failed = Turn.objects.earliest("id")
    assert failed.steps == steps
    assert failed.ended_at is not None
    [record, good] = sent.records()
    assert (record["seat"], record["seat_version"]) == ("steady", 1)
    assert (record["name"], record["job"], record["turn"]) == ("turn run", "waker", failed.id)
    assert (record["result"], record["error"]) == ("failed", reason)
    assert record["seconds"] >= caps.get("seconds", 0)
    assert good["result"] == "ok"
    assert [row[2:] for row in alert("A run failed", 0)] == [("turn run", "waker", None, reason)]


def test_a_turn_that_does_not_reach_its_tools_fails_at_once(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing listens there.
    nowhere = {"mcpServers": {"poros": {"url": "http://127.0.0.1:1", "headers": {}}}}
    (tmp_path / "managed-mcp.json").write_text(json.dumps(nowhere))
    monkeypatch.setenv("STAND_IN_MANAGED", str(tmp_path))
    run("run: sleep 60")
    assert outcomes() == [(FAILED, "the program did not reach the server of its tools")]
    assert Message.objects.get().kind == "system"


def test_a_turn_that_does_not_end_when_asked_is_removed(
    run: Run, program: Processes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(turns, "GRACE", 1)
    run("ignore the interrupt\nrun: sleep 60", seconds=1)
    [started] = program.started
    assert started.asked
    assert started.process.wait(5) == -signal.SIGKILL
    assert outcomes() == [(FAILED, "it ran past its limit of 1 seconds")]


def test_after_a_failed_first_turn_a_new_conversation_begins_and_after_a_later_one_it_goes_on(
    run: Run,
) -> None:
    run("crash", "The second", "crash", "The fourth")
    given_up, second, third, fourth = Turn.objects.order_by("id")
    assert given_up.conversation != second.conversation
    assert second.conversation == third.conversation == fourth.conversation
    assert "The second" in last_answer(fourth)


def test_a_program_that_cannot_be_started_fails_the_turn(
    run: Run, program: Processes, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_arguments: object) -> Process:
        raise ProgramError("Invented")

    monkeypatch.setattr(program, "start", refuse)
    run("The first")
    assert outcomes() == [(FAILED, "Invented")]


def test_the_database_refuses_a_second_turn_while_one_runs(db: None) -> None:  # noqa: ARG001
    conversation = Conversation.objects.create(id="00000000-0000-4000-8000-000000000001")
    open_turn("The first", conversation)
    with pytest.raises(IntegrityError, match="one_at_a_time"), transaction.atomic():
        open_turn("The second", conversation)


def test_a_second_waker_does_not_start(run: Run) -> None:
    server = connection.get_connection_params()
    names = ("host", "port", "user", "password", "dbname")
    with psycopg.connect(**{name: server[name] for name in names}) as another:
        another.execute("SELECT pg_advisory_lock(%s)", [turns._LOCK])
        with pytest.raises(CommandError, match="another waker is running"):
            run("The first")
    assert not Turn.objects.exists()


def test_a_waker_that_starts_again_closes_the_turn_that_was_left_open(
    run: Run, program: Processes
) -> None:
    conversation = Conversation.objects.create(id="00000000-0000-4000-8000-000000000001")
    open_turn("The first", conversation)
    run("The second")
    assert outcomes() == [(FAILED, "the waker ended before the turn did"), (ENDED, None)]
    assert program.cleared == 1


def test_a_waker_that_is_stopped_ends_the_turn_with_it(
    run: Run, program: Processes, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stopped(_process: Process) -> Iterator[str]:
        sys.exit(0)

    monkeypatch.setattr(Process, "lines", stopped)
    with pytest.raises(SystemExit):
        run("run: sleep 60")
    assert outcomes() == [(FAILED, "the waker ended before the turn did")]
    assert program.started[0].process.wait(5) == -signal.SIGKILL


def test_updates_past_the_days_cap_wait_for_the_next_day(run: Run) -> None:
    said = run("The first", "The second", "The third", a_day=2)
    assert outcomes() == [(ENDED, None)] * 2
    assert "the day's turns are used up, so updates wait until midnight UTC" in said
    Turn.objects.update(started_at=datetime.now(UTC) - timedelta(days=1))
    run(a_day=2)
    assert Turn.objects.latest("id").update.text == "The third"


def test_a_secret_that_the_program_prints_is_not_stored_and_of_the_pass_only_a_hash(
    run: Run, program: Processes
) -> None:
    run('run: echo "it is $LOGIN and $PASS"')
    kept = "\n".join(Message.objects.values_list("line", flat=True))
    assert "it is [removed] and [removed]" in kept
    assert SECRET not in kept
    [api_pass] = program.passes
    assert api_pass not in kept
    assert Turn.objects.get().pass_hash == sha256(api_pass.encode()).hexdigest()


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(" \n", id="nothing"),
        pytest.param("x" * 100_001, id="more than an argument holds"),
        pytest.param("a\0b", id="a zero byte"),
    ],
)
def test_an_update_that_cannot_be_given_is_refused(
    db: None,  # noqa: ARG001
    seats: Path,
    text: str,
) -> None:
    with pytest.raises(ValueError, match="an update"):
        add_update(seats, "steady", text)
    assert not Update.objects.exists()


@pytest.mark.parametrize("seat", ["unknown", "../seats/steady"])
def test_an_update_for_a_name_without_a_file_is_refused(
    db: None,  # noqa: ARG001
    settings: Settings,
    seats: Path,
    tmp_path: Path,
    seat: str,
) -> None:
    settings.SEATS_DIR = str(seats)
    (tmp_path / "update.txt").write_text("Invented")
    with pytest.raises(CommandError, match="there is no file"):
        call_command("waker", "tell", seat, str(tmp_path / "update.txt"))
    assert not Update.objects.exists()


CAPS = {
    "POROS_WAKER_TURNS_A_DAY": "5",
    "POROS_WAKER_TURN_SECONDS": "5",
    "POROS_WAKER_TURN_STEPS": "5",
}


def test_without_its_setting_the_waker_says_that_it_is_off_and_takes_nothing(
    db: None,  # noqa: ARG001
    settings: Settings,
    seats: Path,
) -> None:
    settings.WAKER, settings.WAKER_CAPS = "", CAPS
    add_update(seats, "steady", "The first")
    said = StringIO()
    call_command("waker", "run", stdout=said)
    assert said.getvalue() == "the waker is off: POROS_WAKER is not `on`\n"
    assert not Turn.objects.exists()


@pytest.mark.parametrize(
    ("missing", "value"),
    [*((name, "") for name in CAPS), ("POROS_WAKER_TURN_SECONDS", "0")],
)
def test_with_the_setting_and_without_a_cap_the_waker_does_not_start_and_names_it(
    settings: Settings, missing: str, value: str
) -> None:
    settings.WAKER, settings.WAKER_CAPS = "on", CAPS | {missing: value}
    with pytest.raises(CommandError, match=missing):
        call_command("waker", "run")


@pytest.mark.parametrize(
    ("at_the_gate", "missing"),
    [
        pytest.param(False, "CLAUDE_CODE_OAUTH_TOKEN", id="without it"),
        pytest.param(True, None, id="with it at the gate"),
    ],
)
def test_the_waker_needs_the_login_only_while_the_gate_does_not_hold_it(
    settings: Settings,
    at_the_gate: bool,  # noqa: FBT001
    missing: str | None,
) -> None:
    settings.ROOT = "invented"
    settings.SANDBOX_LOGIN, settings.GATE_HOLDS_LOGIN = "", at_the_gate
    if missing:
        with pytest.raises(CommandError, match=f"does not run without {missing}$"):
            sandbox.configured(5)
    else:
        sandbox.configured(5)


@pytest.mark.parametrize("folder", ["", "/dev/null"])
def test_with_the_setting_and_without_the_seats_folder_the_waker_does_not_start_and_names_it(
    settings: Settings, folder: str
) -> None:
    settings.WAKER, settings.WAKER_CAPS, settings.SEATS_DIR = "on", CAPS, folder
    with pytest.raises(CommandError, match="does not work without POROS_SEATS_DIR"):
        call_command("waker", "run")


def test_an_update_goes_from_the_command_to_a_turn_that_the_command_shows(
    db: None,  # noqa: ARG001
    settings: Settings,
    program: Processes,
    seats: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def pause(_seconds: float) -> None:
        raise NoUpdateError

    settings.WAKER, settings.WAKER_CAPS, settings.SEATS_DIR = "on", CAPS, str(seats)
    monkeypatch.setattr(sandbox, "configured", lambda _seconds: program)
    monkeypatch.setattr("time.sleep", pause)
    monkeypatch.setattr(signal, "signal", lambda *_handler: None)
    (tmp_path / "update.txt").write_text("The first")
    call_command("waker", "tell", "steady", str(tmp_path / "update.txt"), stdout=StringIO())
    with pytest.raises(NoUpdateError):
        call_command("waker", "run", stdout=StringIO())
    shown = StringIO()
    call_command("waker", "show", str(Turn.objects.get().id), stdout=shown)
    assert '"state": "ended"' in shown.getvalue()
    assert '"seat": "steady",\n  "version": 1,' in shown.getvalue()
    assert "I was told before: nothing" in shown.getvalue()
    versions = StringIO()
    call_command("waker", "versions", "steady", stdout=versions)
    listed = json.loads(versions.getvalue())
    del listed["recorded_at"]
    assert listed == {"seat": "steady", "version": 1, **STEADY, "wakes_on": [], "universe": None}


def received(turn: Turn) -> str:
    """The text that the program got on its input, without the line of the update's number."""
    text = str(begun(turn)["received"])
    assert text == turn.given
    return re.sub(r"Update [0-9]+, .* UTC", "Update", text)


def noted(note: Note) -> str:
    return f"Note {note.id}, {note.written_at:%Y-%m-%d %H:%M} UTC\n{note.text}"


def test_a_conversation_begins_with_the_standing_notes_and_goes_on_with_their_number(
    run: Run, seats: Path
) -> None:
    run(("steady", "1"), ("fresh", "2"))
    steady, fresh = Turn.objects.order_by("id")
    none = "## Your standing notes\n\nNone.\n\nUpdate\n\n"
    assert [received(steady), received(fresh)] == [none + "1", none + "2"]
    kept = notes.write(steady, "An invented note")
    notes.strike(steady, notes.write(steady, "A struck one").id, "Invented")
    own = notes.write(fresh, "Of the fresh seat")

    run(("steady", "3"), ("fresh", "4"), ("fresh", "5"))
    define(seats, "steady", STEADY | {"prompt": "You are another."})
    run(("steady", "6"))

    third, fourth, fifth, sixth = Turn.objects.order_by("id")[2:]
    line = "Standing notes: 1. The tool list_notes lists them."
    assert received(third) == f"{line}\n\nUpdate\n\n3"
    listed = "## Your standing notes\n\n{}\n\nUpdate\n\n{}"
    assert received(fourth) == listed.format(noted(own), "4")
    assert received(fifth) == listed.format(noted(own), "5")
    assert (sixth.version.number, received(sixth)) == (2, listed.format(noted(kept), "6"))
    assert [turn.update.text for turn in (third, fourth, fifth, sixth)] == ["3", "4", "5", "6"]

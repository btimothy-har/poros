"""The waker with its queue, its turns and its messages. The agent's program is the stand-in in
`sandbox/stand_in`, run as a plain process. `sandbox/tests/reach.sh` runs it in its container."""

import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import psycopg
import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from pytest_django.fixtures import Settings

from poros.thinking import sandbox, turns
from poros.thinking.models import Conversation, Message, Turn, Update
from poros.thinking.turns import Caps, ProgramError, Waker, add_update
from poros.warehouse.management.records import configure_logfire
from tests.conftest import Alert, Logfire

STAND_IN = Path(__file__).parents[2] / "sandbox" / "stand_in" / "claude"
SECRET = "an-invented-login"
MODEL = "an-invented-model"
ENDED, FAILED = Turn.State.ENDED, Turn.State.FAILED

type Run = Callable[..., list[str]]


class NoUpdateError(Exception):
    """Ends the waker's loop when it would wait."""


class Process:
    """The stand-in as a process, with all that it starts."""

    def __init__(self, arguments: list[str], folder: Path) -> None:
        self.asked = False
        self.process = subprocess.Popen(
            [sys.executable, STAND_IN, *arguments],
            cwd=folder,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(folder), "LOGIN": SECRET},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )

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
    """Starts the stand-in, and keeps what it started."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.started: list[Process] = []
        self.cleared = 0

    def start(self, arguments: list[str]) -> Process:
        self.started.append(Process(arguments, self.folder))
        return self.started[-1]

    def clear(self) -> None:
        self.cleared += 1


@pytest.fixture
def program(tmp_path: Path) -> Processes:
    return Processes(tmp_path)


@pytest.fixture
def run(db: None, program: Processes) -> Run:  # noqa: ARG001
    """Leave updates, run the waker until it has no more to do, and give what it said."""

    def run_waker(*updates: str, a_day: int = 100, seconds: int = 30, steps: int = 9) -> list[str]:
        for text in updates:
            add_update(text)
        said: list[str] = []

        def pause(_seconds: float) -> None:
            raise NoUpdateError

        with pytest.raises(NoUpdateError):
            caps = Caps(a_day, seconds, steps)
            Waker(program, caps, MODEL, [SECRET], said.append).run(pause)
        return said

    return run_waker


def outcomes() -> list[tuple[str, str | None]]:
    return list(Turn.objects.order_by("id").values_list("state", "reason"))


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
        assert json.loads(turn.messages.get(number=1).line)["model"] == MODEL
        assert (turn.state, turn.steps) == (ENDED, 1)
        assert turn.ended_at is not None
        assert turn.ended_at > turn.started_at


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
    assert (record["name"], record["job"], record["turn"]) == ("turn run", "waker", failed.id)
    assert (record["result"], record["error"]) == ("failed", reason)
    assert record["seconds"] >= caps.get("seconds", 0)
    assert good["result"] == "ok"
    assert [row[2:] for row in alert("A run failed", 0)] == [("turn run", "waker", None, reason)]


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
    def refuse(_arguments: list[str]) -> Process:
        raise ProgramError("Invented")

    monkeypatch.setattr(program, "start", refuse)
    run("The first")
    assert outcomes() == [(FAILED, "Invented")]


def test_the_database_refuses_a_second_turn_while_one_runs(db: None) -> None:  # noqa: ARG001
    conversation = Conversation.objects.create(id="00000000-0000-4000-8000-000000000001")
    Turn.objects.create(update=add_update("The first"), conversation=conversation)
    with pytest.raises(IntegrityError, match="one_at_a_time"), transaction.atomic():
        Turn.objects.create(update=add_update("The second"), conversation=conversation)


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
    Turn.objects.create(update=add_update("The first"), conversation=conversation)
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


def test_a_secret_that_the_program_prints_is_not_stored(run: Run) -> None:
    run('run: echo "it is $LOGIN"')
    kept = "\n".join(Message.objects.values_list("line", flat=True))
    assert "it is [removed]" in kept
    assert SECRET not in kept


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(" \n", id="nothing"),
        pytest.param("x" * 100_001, id="more than an argument holds"),
        pytest.param("a\0b", id="a zero byte"),
    ],
)
def test_an_update_that_cannot_be_given_is_refused(db: None, text: str) -> None:  # noqa: ARG001
    with pytest.raises(ValueError, match="an update"):
        add_update(text)
    assert not Update.objects.exists()


CAPS = {
    "POROS_WAKER_TURNS_A_DAY": "5",
    "POROS_WAKER_TURN_SECONDS": "5",
    "POROS_WAKER_TURN_STEPS": "5",
}


def test_without_its_setting_the_waker_says_that_it_is_off_and_takes_nothing(
    db: None,  # noqa: ARG001
    settings: Settings,
) -> None:
    settings.WAKER, settings.WAKER_CAPS = "", CAPS
    add_update("The first")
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
    settings.SANDBOX_API_TOKEN = settings.INSTRUCTIONS_DIR = settings.ROOT = "invented"
    settings.SANDBOX_LOGIN, settings.GATE_HOLDS_LOGIN = "", at_the_gate
    if missing:
        with pytest.raises(CommandError, match=f"does not run without {missing}$"):
            sandbox.configured(5)
    else:
        sandbox.configured(5)


def test_with_the_setting_and_without_a_model_the_waker_does_not_start_and_names_it(
    settings: Settings,
) -> None:
    settings.WAKER, settings.WAKER_CAPS, settings.WAKER_MODEL = "on", CAPS, ""
    with pytest.raises(CommandError, match="does not run without POROS_WAKER_MODEL"):
        call_command("waker", "run")


def test_an_update_goes_from_the_command_to_a_turn_that_the_command_shows(
    db: None,  # noqa: ARG001
    settings: Settings,
    program: Processes,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def pause(_seconds: float) -> None:
        raise NoUpdateError

    settings.WAKER, settings.WAKER_CAPS, settings.WAKER_MODEL = "on", CAPS, MODEL
    monkeypatch.setattr(sandbox, "configured", lambda _seconds: program)
    monkeypatch.setattr("time.sleep", pause)
    monkeypatch.setattr(signal, "signal", lambda *_handler: None)
    (tmp_path / "update.txt").write_text("The first")
    call_command("waker", "tell", str(tmp_path / "update.txt"), stdout=StringIO())
    with pytest.raises(NoUpdateError):
        call_command("waker", "run", stdout=StringIO())
    shown = StringIO()
    call_command("waker", "show", str(Turn.objects.get().id), stdout=shown)
    assert '"state": "ended"' in shown.getvalue()
    assert "I was told before: nothing" in shown.getvalue()

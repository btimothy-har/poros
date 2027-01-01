"""Runs the agent's program in a container of its own, for one turn, through podman's socket.

What the container may do is all in `_container` here, in `sandbox/Containerfile`, and in the gate's
rules, `sandbox/gate/squid.conf`. `sandbox/tests/reach.sh` tries each from inside.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from django.conf import settings
from django.core.management.base import CommandError

from poros.thinking.models import Version
from poros.thinking.turns import GRACE, Program, ProgramError

NAME = "poros-sandbox"
NETWORK = "poros-sandbox"
GATE = "http://gate:3128"
# Where the gate adds the login by itself. Only there while it holds it.
GATE_TO_THE_MODEL = "http://gate:8080"
# Stands where the program looks for a login, while the gate has the real one.
NO_LOGIN = "held-by-the-gate"
# The turn's text, beside the instructions. The program reads it as its input, which podman gives no
# container that is made this way, so a shell opens it and gives way to the program.
TEXT = "update.txt"
READING_IT = ["sh", "-c", f'exec claude "$@" < /instructions/{TEXT}', "claude"]


# The bytes before each frame of podman's log.
_HEAD = 8


@dataclass(frozen=True)
class Sandbox:
    """What the container is made of, on the machine that podman runs on."""

    socket: str
    image: str
    # The seats' folders as podman's machine has them, and as the waker does.
    root: str
    folders: Path
    login: str
    gate_holds_login: bool
    # A turn's limit.
    seconds: int

    def start(
        self, version: Version, api_pass: str, arguments: list[str], text: str
    ) -> "Container":
        prepare(self.folders, version, text)
        container = Container(self.socket)
        # The name is fixed, so that a second one cannot start beside it.
        container.remove()
        try:
            container.create(self._container(version.seat, api_pass, arguments))
        except ProgramError:
            container.remove()
            raise
        return container

    def clear(self) -> None:
        Container(self.socket).remove()

    def _container(self, seat: str, api_pass: str, arguments: list[str]) -> dict[str, Any]:
        own = f"{self.root}/thinking/seats/{seat}"

        def bind(source: str, destination: str, access: str) -> dict[str, Any]:
            options = [access, "rbind", "nosuid", "nodev"]
            return {
                "type": "bind",
                "source": source,
                "destination": destination,
                "options": options,
            }

        return {
            "name": NAME,
            "image": self.image,
            "image_pull_policy": "never",
            "entrypoint": READING_IT,
            # The container is the boundary, so the program asks nobody before it uses a tool.
            "command": [
                *arguments,
                *("--permission-mode", "bypassPermissions"),
                *("--add-dir", "/instructions"),
            ],
            "env": self._environment(api_pass),
            "userns": {"nsmode": "keep-id", "value": "uid=1000,gid=1000"},
            "netns": {"nsmode": "bridge"},
            # This network has no way out. The gate is the only other one on it.
            "networks": {NETWORK: {}},
            "cap_drop": ["ALL"],
            "no_new_privileges": True,
            "read_only_filesystem": True,
            # Podman would add writable folders of its own.
            "read_write_tmpfs": False,
            "mounts": [
                bind(f"{own}/permanent", "/permanent", "rw"),
                bind(f"{own}/transcripts", "/transcripts", "rw"),
                bind(f"{own}/instructions", "/instructions", "ro"),
                {"type": "tmpfs", "destination": "/tmp", "options": ["rw", "nosuid", "nodev"]},  # noqa: S108
                # Podman's own, which would take files too.
                {"type": "tmpfs", "destination": "/dev/mqueue", "options": ["ro"]},
            ],
            # Not the machine's journal, which would keep every message for good.
            "log_configuration": {"driver": "k8s-file"},
            "resource_limits": {"memory": {"limit": 4 * 1024**3}, "pids": {"limit": 512}},
            # Podman's own end for it, should the waker be killed in the middle of a turn.
            "timeout": self.seconds + 2 * GRACE,
        }

    def _environment(self, api_pass: str) -> dict[str, str]:
        """All that the container gets beside what its image sets. Its test holds the whole list."""
        environment = {
            **dict.fromkeys(("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"), GATE),
            "POROS_API_URL": "http://api:8000",
            "POROS_API_TOKEN": api_pass,
            "POROS_CLICKHOUSE_URL": "http://clickhouse:8123",
            "CLAUDE_CODE_OAUTH_TOKEN": self.login,
        }
        if self.gate_holds_login:
            environment |= {
                "CLAUDE_CODE_OAUTH_TOKEN": NO_LOGIN,
                "ANTHROPIC_BASE_URL": GATE_TO_THE_MODEL,
                "NO_PROXY": "gate",
                "no_proxy": "gate",
            }
        return environment


def prepare(folders: Path, version: Version, text: str) -> Path:
    """Make the folders of the version's seat, with its prompt where the program reads instructions,
    and beside it the turn's text.

    The sandbox gets the three folders and not the one that they are in, and can write in the first
    two alone. So nothing of an agent's is ever in the way of what is written here.
    """
    own = folders / version.seat
    try:
        for name in ("permanent", "transcripts", "instructions"):
            (own / name).mkdir(parents=True, exist_ok=True)
        (own / "instructions" / "CLAUDE.md").write_text(version.prompt, encoding="utf-8")
        (own / "instructions" / TEXT).write_text(text, encoding="utf-8")
    except OSError as error:
        raise ProgramError(
            f"the seat's folders could not be made ({type(error).__name__})"
        ) from None
    return own


class Container:
    """The one container of the turn, by its fixed name."""

    def __init__(self, socket: str) -> None:
        transport = httpx.HTTPTransport(uds=socket)
        self._podman = httpx.Client(
            transport=transport, base_url="http://podman/v4.0.0/libpod/containers", timeout=60
        )
        self._removed = False

    def create(self, container: dict[str, Any]) -> None:
        # The first time, podman may copy the whole image for the container's user.
        self._ask("make the container", "POST", "/create", json=container, timeout=600)
        self._ask("start the container", "POST", f"/{NAME}/start")
        # What was removed before was another one, left behind.
        self._removed = False

    def lines(self) -> Iterator[str]:
        # What each of the program's two outputs has written of a line that has not ended yet.
        begun = {1: b"", 2: b""}
        try:
            for output, content in self._written():
                *whole, begun[output] = (begun[output] + content).split(b"\n")
                for line in whole:
                    yield line.decode(errors="replace")
        except httpx.HTTPError as error:
            # The waker's own removal cuts it off.
            if not self._removed:
                raise ProgramError(f"podman was lost ({type(error).__name__})") from None
        for rest in begun.values():
            if rest:
                yield rest.decode(errors="replace")

    def _written(self) -> Iterator[tuple[int, bytes]]:
        """What the program writes, as it comes, and from which output.

        Podman stops following when the program ends, and leaves out what had not been read by then,
        the result first of all. So all of it is read again then, and what is new of it is given.
        """
        given = {1: 0, 2: 0}
        for output, content in self._log(follow=True):
            given[output] += len(content)
            yield output, content
        self.exit_code()
        if self._removed:
            return
        for output, content in self._log(follow=False):
            new = content[given[output] :]
            given[output] -= len(content) - len(new)
            if new:
                yield output, new

    def _log(self, *, follow: bool) -> Iterator[tuple[int, bytes]]:
        """Podman sends it in frames, each with 8 bytes before it: its output and its length."""
        options = {"follow": str(follow).lower(), "stdout": "true", "stderr": "true"}
        timeout = httpx.Timeout(60, read=None if follow else 60)
        unread = b""
        with self._podman.stream("GET", f"/{NAME}/logs", params=options, timeout=timeout) as answer:
            if not answer.is_success:
                if self._removed:
                    return
                raise ProgramError(f"podman gave no output (HTTP {answer.status_code})")
            for piece in answer.iter_raw():
                unread += piece
                while len(unread) >= _HEAD:
                    end = _HEAD + int.from_bytes(unread[4:_HEAD])
                    if len(unread) < end:
                        break
                    yield unread[0], unread[_HEAD:end]
                    unread = unread[end:]

    def ask_to_end(self) -> None:
        self._ask("interrupt the container", "POST", f"/{NAME}/kill", params={"signal": "SIGINT"})

    def remove(self) -> None:
        self._removed = True
        options = {"force": "true", "ignore": "true", "timeout": "0", "v": "true"}
        self._ask("remove the container", "DELETE", f"/{NAME}", params=options, fine=(404,))

    def exit_code(self) -> int:
        answer = self._ask(
            "wait for the container", "POST", f"/{NAME}/wait", timeout=None, fine=(404,)
        )
        # Gone, because the waker removed it. As for any program that is killed.
        return int(answer.text) if answer.is_success else 137

    def _ask(
        self, what: str, method: str, path: str, *, fine: tuple[int, ...] = (), **options: Any
    ) -> httpx.Response:
        """Podman's words are left out, because the request had the tokens in it."""
        try:
            answer = self._podman.request(method, path, **options)
        except httpx.HTTPError as error:
            raise ProgramError(f"podman did not {what} ({type(error).__name__})") from None
        if not answer.is_success and answer.status_code not in fine:
            raise ProgramError(f"podman did not {what} (HTTP {answer.status_code})")
        return answer


def configured(seconds: int) -> Program:
    needed = {
        # Not needed here while the gate has it.
        "CLAUDE_CODE_OAUTH_TOKEN": settings.SANDBOX_LOGIN or settings.GATE_HOLDS_LOGIN,
        "POROS_ROOT": settings.ROOT,
    }
    if missing := [name for name, value in needed.items() if not value]:
        raise CommandError(f"the waker does not run without {', '.join(missing)}")
    return Sandbox(
        socket=settings.PODMAN_SOCKET,
        image=settings.SANDBOX_IMAGE,
        root=settings.ROOT,
        folders=Path(settings.SEAT_FOLDERS),
        login=settings.SANDBOX_LOGIN,
        gate_holds_login=settings.GATE_HOLDS_LOGIN,
        seconds=seconds,
    )


def secrets() -> list[str]:
    """What the waker takes out of every line, beside the turn's pass. The agent can print both."""
    return [settings.SANDBOX_LOGIN]

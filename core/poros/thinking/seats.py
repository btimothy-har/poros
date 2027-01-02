"""A seat is a YAML file, named for the seat, in the repository's `seats/` or another folder. Each
change of what it says is recorded as the seat's next version.

What a reason says here can reach a log, so it never quotes a file, which holds the seat's prompt.
"""

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from poros.thinking.models import Version
from poros.warehouse.universe.models import Universe

# The levels that the agent's program knows.
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# What can wake a seat: the day's prices, and a claim that it may rule on.
DAY, CLAIM = "day", "claim"
WAKES = (DAY, CLAIM)
_NEEDED = ("model", "effort", "resume", "prompt")
_KEYS = (*_NEEDED, "wakes_on", "universe")
# It becomes a folder's name.
_NAME = re.compile(r"[a-z][a-z0-9-]{0,49}")


class DefinitionError(Exception):
    """A seat's file cannot be used. The message says why, and is safe to log."""


@dataclass(frozen=True)
class Definition:
    model: str
    effort: str
    resume: bool
    prompt: str
    wakes_on: list[str] = field(default_factory=list)
    # Whose members its theses are on. Without one, on any company.
    universe: str | None = None


def names(folder: Path) -> list[str]:
    """The seats that have a file, whether it can be used or not."""
    return sorted(file.stem for file in folder.glob("*.yaml"))


def read(folder: Path, seat: str) -> Definition:
    if not _NAME.fullmatch(seat):
        raise DefinitionError(
            "a seat's name has small letters, digits and dashes, 50 at most, and a letter first"
        )
    try:
        content = (folder / f"{seat}.yaml").read_bytes()
    except FileNotFoundError:
        raise DefinitionError(f"there is no file {seat}.yaml") from None
    except OSError as error:
        raise DefinitionError(f"the file cannot be read ({type(error).__name__})") from None
    values = _mapping(content)
    _check(values)
    return Definition(**values)


def _mapping(content: bytes) -> dict[str, Any]:
    """The file's values, when it has each needed key, none twice and no unknown one."""
    try:
        # The nodes still have a key that comes twice, and the line of each.
        node = yaml.compose(content, yaml.SafeLoader)
        values = yaml.safe_load(content)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f", at line {mark.line + 1}" if mark else ""
        raise DefinitionError(f"the file is not YAML{where}") from None
    except Exception:  # A value that does not fit its tag makes PyYAML raise whatever it met.
        raise DefinitionError("the file is not YAML that can be read") from None
    if not isinstance(node, yaml.MappingNode) or not isinstance(values, dict):
        raise DefinitionError("the file is not a list of keys with their values")
    found = []
    for key, _ in node.value:
        # By its line and not its name, which can be a line of the prompt that lost its indent.
        if key.value not in _KEYS:
            line = key.start_mark.line + 1
            raise DefinitionError(f"line {line} has a key that is none of {', '.join(_KEYS)}")
        if key.value in found:
            raise DefinitionError(f"{key.value} is there twice")
        found.append(key.value)
    if missing := [name for name in _NEEDED if name not in values]:
        raise DefinitionError(f"{' and '.join(missing)} missing")
    return values


def _check(values: dict[str, Any]) -> None:
    for name in ("model", "prompt"):
        if not _storable(values[name]):
            raise DefinitionError(f"{name} is not a text, or is empty")
    if values["effort"] not in EFFORTS:
        raise DefinitionError(f"effort is none of {', '.join(EFFORTS)}")
    if not isinstance(values["resume"], bool):
        raise DefinitionError("resume is neither true nor false")
    wakes = values.get("wakes_on", [])
    if not isinstance(wakes, list):
        raise DefinitionError("wakes_on is not a list")
    if any(word not in WAKES for word in wakes):
        raise DefinitionError(f"wakes_on has a word that is none of {', '.join(WAKES)}")
    if len(set(wakes)) < len(wakes):
        raise DefinitionError("wakes_on has a word twice")
    if "universe" in values:
        name = values["universe"]
        if not _storable(name):
            raise DefinitionError("universe is not a text, or is empty")
        if not Universe.objects.filter(name=name).exists():
            raise DefinitionError("universe names none that is loaded")


def _storable(value: object) -> bool:
    """YAML can write a zero byte and half a character, and Postgres takes neither."""
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        return False
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True


def version_of(seat: str, definition: Definition) -> Version:
    """The seat's newest version, or the next one when the definition differs from it."""
    values = asdict(definition)
    newest = newest_version(seat)
    if newest and all(getattr(newest, name) == value for name, value in values.items()):
        return newest
    number = newest.number + 1 if newest else 1
    return Version.objects.create(seat=seat, number=number, **values)


def newest_version(seat: str) -> Version | None:
    return Version.objects.filter(seat=seat).order_by("-number").first()

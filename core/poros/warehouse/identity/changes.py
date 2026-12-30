"""The register's files in the archive: one for each change, numbered, never changed or deleted.

Plain Python, without Django. `references/identity.md` describes the files, whose format is fixed
for good, because a rebuild reads every one that was ever written.
"""

import hashlib
import json
import os
import uuid
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

FORMAT = 1

_FOLDER = "identity"
_ENDING = ".change.json"
_TIME = "%Y-%m-%dT%H:%M:%S.%fZ"

type Effect = Mapping[str, Any]


class ChangesError(Exception):
    """The files are not a whole and unaltered register, or not this database's."""


@dataclass(frozen=True)
class Change:
    number: int
    sha256: str
    previous_sha256: str | None
    kind: str
    at: datetime | None
    reason: str | None
    effects: Sequence[Effect]


def to_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(_TIME)


def to_moment(text: str) -> datetime:
    return datetime.strptime(text, _TIME).replace(tzinfo=UTC)


def encode(
    previous: tuple[int, str] | None,
    *,
    kind: str,
    at: datetime | None,
    reason: str | None,
    effects: Sequence[Effect],
) -> bytes:
    """Return the content of the file that follows `previous`, its number and hash."""
    number, sha256 = previous or (0, None)
    content = {
        "format": FORMAT,
        "number": number + 1,
        "previous_sha256": sha256,
        "poros_version": version("poros"),
        "written_at": to_text(datetime.now(UTC)),
        "kind": kind,
        "at": at and to_text(at),
        "reason": reason,
        "effects": effects,
    }
    return (json.dumps(content, indent=2) + "\n").encode()


def decode(content: bytes) -> Change:
    fields = json.loads(content)
    if fields["format"] != FORMAT:
        raise ValueError(f"format {fields['format']} is not known")
    return Change(
        number=fields["number"],
        sha256=hashlib.sha256(content).hexdigest(),
        previous_sha256=fields["previous_sha256"],
        kind=fields["kind"],
        at=fields["at"] and to_moment(fields["at"]),
        reason=fields["reason"],
        effects=fields["effects"],
    )


def after(archive_dir: Path, last: tuple[int, str] | None) -> Iterator[Change]:
    """Yield, in order, the changes that follow `last`, the number and hash of one already known.

    Raises ChangesError when `last` is not in the files, or when they are not an unbroken chain.
    """
    folder = archive_dir / _FOLDER
    names = {path.name for path in folder.glob(f"*{_ENDING}")}
    if missing := {_name(number) for number in range(1, len(names) + 1)} - names:
        raise ChangesError(f"{folder} lacks {min(missing)}, or has a file that is no change")
    known, sha256 = last or (0, None)
    if known > len(names):
        raise ChangesError(f"{folder} lacks {_name(known)}, which the database knows")
    if known and hashlib.sha256((folder / _name(known)).read_bytes()).hexdigest() != sha256:
        raise ChangesError(f"{folder / _name(known)} is not the file that the database knows")
    for number in range(known + 1, len(names) + 1):
        path = folder / _name(number)
        try:
            change = decode(path.read_bytes())
        except (ValueError, KeyError, TypeError) as error:
            raise ChangesError(f"{path} cannot be read ({error!r})") from error
        if (change.number, change.previous_sha256) != (number, sha256):
            raise ChangesError(f"{path} does not follow the file before it")
        yield change
        sha256 = change.sha256


def write(archive_dir: Path, number: int, content: bytes) -> None:
    """Make a change's file appear complete or not at all. A number that is taken is an error."""
    folder = archive_dir / _FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / _name(number)
    # A name of its own for each try, so that one left by a power cut is in nobody's way.
    temporary = folder / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        # Unlike a rename, a link fails when the name is taken.
        os.link(temporary, path)
    except FileExistsError as error:
        raise ChangesError(f"{path} is already there, from another writer") from error
    finally:
        temporary.unlink(missing_ok=True)
    # The new names have to survive a power cut too.
    for parent in (folder, archive_dir):
        descriptor = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _name(number: int) -> str:
    return f"{number:09d}{_ENDING}"

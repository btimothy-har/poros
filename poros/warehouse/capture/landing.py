"""Landing: every provider response, unchanged, as one compressed file with one manifest beside it.

The layout can never change, because what is landed is never rewritten. `references/landing.md`
describes it for whoever reads it.
"""

import gzip
import hashlib
import json
import os
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path

from poros.warehouse.capture.datasets import Dataset

MANIFEST_VERSION = 1

_RESPONSE = ".response.gz"
_MANIFEST = ".manifest.json"
_NAME_TIME = "%Y%m%dT%H%M%S.%fZ"
_MANIFEST_TIME = "%Y-%m-%dT%H:%M:%S.%fZ"


class LandingError(Exception):
    """A landed response is not what its manifest says."""


@dataclass(frozen=True)
class Capture:
    """One landed response, as its path alone describes it."""

    session: date
    arrived_at: datetime
    response: Path
    manifest: Path


def land(
    archive_dir: Path,
    dataset: Dataset,
    session: date,
    *,
    params: Mapping[str, str],
    requested_at: datetime,
    arrived_at: datetime,
    content: bytes,
) -> Capture:
    """Write a response and then its manifest, which is what makes it count as landed."""
    folder = archive_dir / dataset.name / session.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    name = arrived_at.strftime(_NAME_TIME)
    capture = Capture(
        session, arrived_at, folder / f"{name}{_RESPONSE}", folder / f"{name}{_MANIFEST}"
    )
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "poros_version": version("poros"),
        "dataset": dataset.name,
        "request": {"provider": dataset.provider, "path": dataset.path, "params": dict(params)},
        "requested_at": requested_at.strftime(_MANIFEST_TIME),
        "arrived_at": arrived_at.strftime(_MANIFEST_TIME),
        "content_sha256": hashlib.sha256(content).hexdigest(),
        "content_bytes": len(content),
    }
    _write_new(capture.response, gzip.compress(content))
    _write_new(capture.manifest, (json.dumps(manifest, indent=2) + "\n").encode())
    return capture


def captures(archive_dir: Path, dataset: Dataset) -> list[Capture]:
    """List a dataset's captures by the time they arrived, oldest first, without opening a file."""
    found = []
    for manifest in (archive_dir / dataset.name).glob(f"*/*{_MANIFEST}"):
        name = manifest.name.removesuffix(_MANIFEST)
        found.append(
            Capture(
                session=date.fromisoformat(manifest.parent.name),
                arrived_at=datetime.strptime(name, _NAME_TIME).replace(tzinfo=UTC),
                response=manifest.with_name(f"{name}{_RESPONSE}"),
                manifest=manifest,
            )
        )
    return sorted(found, key=lambda capture: (capture.arrived_at, capture.session))


def load(capture: Capture) -> bytes:
    """Return the response's bytes, after checking them against the manifest's hash."""
    expected = json.loads(capture.manifest.read_bytes())["content_sha256"]
    try:
        content = gzip.decompress(capture.response.read_bytes())
    except (gzip.BadGzipFile, EOFError, zlib.error) as error:
        raise LandingError(f"{capture.response} is damaged") from error
    if hashlib.sha256(content).hexdigest() != expected:
        raise LandingError(f"{capture.response} does not match its manifest's hash")
    return content


def _write_new(path: Path, data: bytes) -> None:
    """Make a file appear complete or not at all, and never in place of another."""
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        # Unlike a rename, a link fails when the name is taken.
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    # The new names have to survive a power cut too: the file's, its session's and its dataset's.
    for folder in path.parents[:3]:
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

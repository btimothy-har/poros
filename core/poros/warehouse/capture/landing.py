"""Landing: every provider response, unchanged, in a compressed file with a manifest beside it.

The layout can never change, because what is landed is never rewritten. `references/landing.md`
describes it for whoever reads it.
"""

import gzip
import hashlib
import json
import os
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path

from poros.warehouse.capture.datasets import Dataset, SecurityDataset

MANIFEST_VERSION = 1
PAGED_MANIFEST_VERSION = 2
SECURITY_MANIFEST_VERSION = 3

_RESPONSE = ".response.gz"
_MANIFEST = ".manifest.json"
_NAME_TIME = "%Y%m%dT%H%M%S.%fZ"
_MANIFEST_TIME = "%Y-%m-%dT%H:%M:%S.%fZ"


class LandingError(Exception):
    """A landed response is not what its manifest says."""


@dataclass(frozen=True)
class Capture:
    """One landed capture, as its path alone describes it.

    One of many pages has no file at `response`: its manifest names one for each page.
    """

    session: date
    arrived_at: datetime
    response: Path
    manifest: Path


@dataclass(frozen=True)
class SecurityCapture:
    """One landed answer about one security, as its path alone describes it."""

    security_id: int
    arrived_at: datetime
    response: Path
    manifest: Path


@dataclass(frozen=True)
class Page:
    """One response of the many that make up a capture."""

    params: Mapping[str, str]
    requested_at: datetime
    arrived_at: datetime
    content: bytes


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
    capture = _new_capture(archive_dir, dataset, session, arrived_at)
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "poros_version": version("poros"),
        "dataset": dataset.name,
        "request": {"provider": dataset.provider, "path": dataset.path, "params": dict(params)},
        "requested_at": requested_at.strftime(_MANIFEST_TIME),
        "arrived_at": arrived_at.strftime(_MANIFEST_TIME),
        **_fingerprint(content),
    }
    _write_new(capture.response, gzip.compress(content))
    _write_manifest(capture, manifest)
    return capture


def land_security(
    archive_dir: Path,
    dataset: SecurityDataset,
    security_id: int,
    *,
    code: str,
    requested_at: datetime,
    arrived_at: datetime,
    content: bytes,
) -> SecurityCapture:
    """Write an answer about one security as `land` does, in the security's own folder."""
    folder = archive_dir / dataset.name / str(security_id)
    capture = SecurityCapture(security_id, arrived_at, *_new_files(folder, arrived_at))
    manifest = {
        "manifest_version": SECURITY_MANIFEST_VERSION,
        "poros_version": version("poros"),
        "dataset": dataset.name,
        "security_id": security_id,
        "request": {
            "provider": dataset.provider,
            "path": dataset.path_for(code),
            "params": dict(dataset.params),
        },
        "requested_at": requested_at.strftime(_MANIFEST_TIME),
        "arrived_at": arrived_at.strftime(_MANIFEST_TIME),
        **_fingerprint(content),
    }
    _write_new(capture.response, gzip.compress(content))
    _write_manifest(capture, manifest)
    return capture


def land_pages(
    archive_dir: Path, dataset: Dataset, session: date, pages: Sequence[Page]
) -> Capture:
    """Write all pages of a capture, and then the one manifest that makes them count as landed."""
    arrived_at = pages[-1].arrived_at
    capture = _new_capture(archive_dir, dataset, session, arrived_at)
    name = capture.response.name.removesuffix(_RESPONSE)
    listed = []
    for number, page in enumerate(pages, start=1):
        response = capture.response.with_name(f"{name}.{number:04}{_RESPONSE}")
        _write_new(response, gzip.compress(page.content))
        listed.append(
            {
                "response": response.name,
                "params": dict(page.params),
                "requested_at": page.requested_at.strftime(_MANIFEST_TIME),
                "arrived_at": page.arrived_at.strftime(_MANIFEST_TIME),
                **_fingerprint(page.content),
            }
        )
    manifest = {
        "manifest_version": PAGED_MANIFEST_VERSION,
        "poros_version": version("poros"),
        "dataset": dataset.name,
        "request": {"provider": dataset.provider, "path": dataset.path},
        "requested_at": pages[0].requested_at.strftime(_MANIFEST_TIME),
        "arrived_at": arrived_at.strftime(_MANIFEST_TIME),
        "pages": listed,
    }
    _write_manifest(capture, manifest)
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


def security_captures(
    archive_dir: Path, dataset: SecurityDataset, security_id: int
) -> list[SecurityCapture]:
    """List the captures of one security as `captures` does, oldest first."""
    found = []
    for manifest in (archive_dir / dataset.name / str(security_id)).glob(f"*{_MANIFEST}"):
        name = manifest.name.removesuffix(_MANIFEST)
        arrived_at = datetime.strptime(name, _NAME_TIME).replace(tzinfo=UTC)
        response = manifest.with_name(f"{name}{_RESPONSE}")
        found.append(SecurityCapture(security_id, arrived_at, response, manifest))
    return sorted(found, key=lambda capture: capture.arrived_at)


def requested_path(capture: SecurityCapture) -> str:
    """Return the path that was asked for, which has the provider's code of that moment."""
    path: str = json.loads(capture.manifest.read_bytes())["request"]["path"]
    return path


def requested_at(capture: Capture) -> datetime:
    """Return when the capture's first request was made, which its manifest alone says."""
    manifest = json.loads(capture.manifest.read_bytes())
    return datetime.strptime(manifest["requested_at"], _MANIFEST_TIME).replace(tzinfo=UTC)


def load(capture: Capture | SecurityCapture) -> bytes:
    """Return the response's bytes, after checking them against the manifest's hash."""
    manifest = json.loads(capture.manifest.read_bytes())
    if "pages" in manifest:
        raise LandingError(f"{capture.manifest} is of many pages, which load_pages reads")
    return _load_checked(capture.response, manifest["content_sha256"])


def page_files(capture: Capture) -> list[Path]:
    """Return the file of each page of a capture of many, in order, as its manifest names them."""
    manifest = json.loads(capture.manifest.read_bytes())
    return [capture.manifest.with_name(page["response"]) for page in manifest["pages"]]


def load_pages(capture: Capture) -> list[bytes]:
    """Return the bytes of each page in order, after checking them against their hashes."""
    manifest = json.loads(capture.manifest.read_bytes())
    if "pages" not in manifest:
        raise LandingError(f"{capture.manifest} is of one response, which load reads")
    return [
        _load_checked(capture.manifest.with_name(page["response"]), page["content_sha256"])
        for page in manifest["pages"]
    ]


def _new_capture(
    archive_dir: Path, dataset: Dataset, session: date, arrived_at: datetime
) -> Capture:
    """Make the folder of a capture, and name its files."""
    folder = archive_dir / dataset.name / session.isoformat()
    return Capture(session, arrived_at, *_new_files(folder, arrived_at))


def _new_files(folder: Path, arrived_at: datetime) -> tuple[Path, Path]:
    """Make the folder, and name the response and the manifest."""
    folder.mkdir(parents=True, exist_ok=True)
    name = arrived_at.strftime(_NAME_TIME)
    return folder / f"{name}{_RESPONSE}", folder / f"{name}{_MANIFEST}"


def _fingerprint(content: bytes) -> dict[str, str | int]:
    return {
        "content_sha256": hashlib.sha256(content).hexdigest(),
        "content_bytes": len(content),
    }


def _write_manifest(capture: Capture | SecurityCapture, manifest: Mapping[str, object]) -> None:
    _write_new(capture.manifest, (json.dumps(manifest, indent=2) + "\n").encode())


def _load_checked(response: Path, expected: str) -> bytes:
    try:
        content = gzip.decompress(response.read_bytes())
    except (gzip.BadGzipFile, EOFError, zlib.error) as error:
        raise LandingError(f"{response} is damaged") from error
    if hashlib.sha256(content).hexdigest() != expected:
        raise LandingError(f"{response} does not match its manifest's hash")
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
    # The new names have to survive a power cut too: the file's, its folder's and its dataset's.
    for folder in path.parents[:3]:
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

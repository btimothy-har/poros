import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "folder", [pytest.param(ROOT, id="the root"), pytest.param(ROOT / "core", id="core, as make")]
)
def test_the_default_archive_is_at_the_repositorys_root(folder: Path) -> None:
    # Only the place is read. A capture into it would mix invented rows with real ones.
    run = subprocess.run(
        [sys.executable, "-c", "from poros.project import settings; print(settings.ARCHIVE_DIR)"],
        cwd=folder,
        env={name: value for name, value in os.environ.items() if name != "POROS_ARCHIVE_DIR"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert run.stdout.strip() == str(ROOT / "var" / "archive")

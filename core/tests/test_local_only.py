import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("variable", "url"),
    [
        ("POROS_DATABASE_URL", "postgresql://poros:hunter2@db.invalid:5432/poros"),
        ("POROS_CLICKHOUSE_URL", "http://poros:hunter2@db.invalid:8123/poros"),
    ],
)
def test_a_store_that_is_not_local_stops_the_run_before_any_test(variable: str, url: str) -> None:
    # Collecting only: were the refusal broken, no test would run against the address.
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "tests/test_stores.py"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, variable: url},
        capture_output=True,
        text=True,
        check=False,
    )
    output = run.stdout + run.stderr
    assert (run.returncode, f"{variable} is not local (db.invalid)" in output) == (3, True), output
    assert "hunter2" not in output

"""Build one model with its checks, and send one record of it to Logfire: what a model's DAG starts
in dbt's image, as `reported_build.py <model> <the DAG's name>`.

The record is of the same kind as those of Poros's own commands, which this image does not have. So
the set-up below repeats that of `core/poros/warehouse/management/records.py`, and a change to one
is a change to both. `references/observability.md` lists what is sent.
"""

import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import logfire

NAMED = 10  # of what went wrong. The others are counted.
GOOD = ("success", "pass")


def configure_logfire() -> None:
    """Send this process's records when there is a token. No automatic tracing is switched on."""
    token = os.environ.get("LOGFIRE_TOKEN")
    logfire.configure(
        send_to_logfire=bool(token),
        token=token or None,
        service_name="poros",
        environment=os.environ.get("LOGFIRE_ENVIRONMENT") or "dev",
        console=False,
        metrics=False,
        inspect_arguments=False,
        # Logfire takes the word "session" for a login's, and a test can be named for the column.
        scrubbing=logfire.ScrubbingOptions(
            callback=lambda match: match.value if match.pattern_match[0] == "session" else None
        ),
    )


def dbt_build(model: str) -> tuple[int, list[dict[str, Any]], int | None]:
    """How dbt ended, what it says of the model and each test, and how many models the whole project
    has, if it came so far. dbt never gets Logfire's token."""
    target = Path(os.environ.get("DBT_TARGET_PATH", "target"))
    results, manifest = target / "run_results.json", target / "manifest.json"
    for older in (results, manifest):  # An older build's must not be taken for this one's.
        older.unlink(missing_ok=True)
    environment = {name: value for name, value in os.environ.items() if name != "LOGFIRE_TOKEN"}
    command = ["dbt", "build", "--select", model]
    ended = subprocess.run(command, env=environment, check=False).returncode
    models = None
    if manifest.exists():
        nodes = json.loads(manifest.read_text())["nodes"].values()
        models = sum(node["resource_type"] == "model" for node in nodes)
    return ended, json.loads(results.read_text())["results"] if results.exists() else [], models


def why(result: dict[str, Any]) -> str:
    """dbt's word for what happened, and ClickHouse's code and its name when it gave one, as in
    `error, ClickHouse's code 159 TIMEOUT_EXCEEDED`. The rest of a message can hold rows of data, so
    it is only in the task's log."""
    message = result["message"] or ""
    code = re.search(r"Code: (\d+)\. DB::Exception", message)
    if not code:
        return str(result["status"])
    names = re.findall(r"\(([A-Z_]+)\)", message)  # ClickHouse writes it last.
    return f"{result['status']}, ClickHouse's code {' '.join([code[1], *names[-1:]])}"


def what_failed(ended: int, results: list[dict[str, Any]]) -> str:
    """The model and the tests that failed, by their names in the project."""
    # A `unique_id` is `model.poros.<name>`, or `test.poros.<name>.<hash>`.
    failed = [
        f"{result['unique_id'].split('.')[2]} ({why(result)})"
        for result in results
        if result["status"] not in (*GOOD, "warn", "skipped")
    ]
    named = ", ".join(failed[:NAMED]) or "it names no model and no test"
    more = f", and {len(failed) - NAMED} more" if len(failed) > NAMED else ""
    return f"dbt build ended with {ended}: {named}{more}"


def main(model: str, job: str = "by hand") -> int:
    configure_logfire()
    started = time.monotonic()
    fields: dict[str, Any] = {"job": job, "model": model, "result": "failed"}
    try:
        ended, results, models = dbt_build(model)
        if models is not None:
            fields["models"] = models
        fields["good"] = Counter(
            result["unique_id"].split(".")[0] for result in results if result["status"] in GOOD
        )
        if ended == 0 and fields["good"]["model"] == 0:
            # dbt takes a name that it does not know for no work, and ends well.
            ended = 1
            fields["error"] = "dbt built no model of this name"
        elif ended == 0:
            fields["result"] = "ok"
        else:
            fields["error"] = what_failed(ended, results)
    except BaseException as error:
        fields["error"] = type(error).__name__
        raise
    finally:
        fields["seconds"] = round(time.monotonic() - started, 3)
        logfire.log("info" if fields["result"] == "ok" else "error", "build run", fields)
    return ended


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

"""What the commands report to Logfire. `references/observability.md` lists the records."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from typing import Any

import logfire
from clickhouse_connect.driver.exceptions import ClickHouseError
from django.conf import settings
from django.core.management.base import CommandError


def configure_logfire() -> None:
    """Send this process's records when there is a token. No automatic tracing is switched on."""
    logfire.configure(
        send_to_logfire=bool(settings.LOGFIRE_TOKEN),
        token=settings.LOGFIRE_TOKEN or None,
        service_name="poros",
        service_version=version("poros"),
        environment=settings.LOGFIRE_ENVIRONMENT,
        console=False,
        metrics=False,
        inspect_arguments=False,
        # Logfire takes the word "session" for a login's, and would blank out the trading day.
        scrubbing=logfire.ScrubbingOptions(
            callback=lambda match: match.value if match.pattern_match[0] == "session" else None
        ),
    )


@contextmanager
def recorded(name: str, **fields: Any) -> Iterator[dict[str, Any]]:
    """Send one record when the block ends, however it ends, with the fields it has by then.

    It is not a Logfire span, which would attach an exception with its traceback and its causes.
    """
    started = time.monotonic()
    fields["result"] = "failed"
    try:
        yield fields
        fields["result"] = "ok"
    except CommandError as error:
        fields["error"] = str(error)
        raise
    except BaseException as error:
        # Only the command's own messages are known to be safe to send.
        fields["error"] = type(error).__name__
        raise
    finally:
        fields["seconds"] = round(time.monotonic() - started, 3)
        logfire.log("info" if fields["result"] == "ok" else "error", name, fields)


def clickhouse_failed(error: ClickHouseError) -> str:
    """Say that ClickHouse failed. Its own message can hold the address and the user."""
    code = getattr(error, "code", None)
    known = f", its code {code}" if code else ""
    return f"ClickHouse failed ({type(error).__name__}{known})"

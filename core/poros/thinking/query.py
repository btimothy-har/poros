"""A seat's read of ClickHouse through Django: one statement, sent on as it is, and the start of its
answer.

Who may read what is ClickHouse's to say. In the stack this is the user `sandbox`, whom the gate
takes for a seat's own requests too (`clickhouse/sandbox.xml`). Nothing here reads the statement.
"""

import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

import httpx
from django.conf import settings

# The most characters of an answer. Claude Code puts a longer one than 50,000 into a file by itself.
MOST_CHARACTERS = 30_000
# The most of ClickHouse's reason for a refusal. A syntax error can name every word that would fit.
_LONGEST_REASON = 1_000
# How long an answer may take, in seconds. Claude Code waits for 60.
SECONDS = 30
# Each holds a thread of the API's server, as a lookup does (lookups.py). Of eight they leave one.
AT_ONCE = 3
_places = BoundedSemaphore(AT_ONCE)


class QueryError(Exception):
    """There is no answer. The message says why, and is safe to show."""


def ask(sql: str) -> str:
    """The answer as ClickHouse writes it, or its start, with a first line that says so."""
    store = settings.CLICKHOUSE
    with (
        _a_place(),
        _lost(),
        httpx.Client(timeout=SECONDS, trust_env=False) as client,
        client.stream(
            "POST",
            f"{store['interface']}://{store['host']}:{store['port']}/",
            # Read-only is a second guard, beside the user's own rights. The format is for a
            # statement that names none.
            params={"readonly": "1", "default_format": "TabSeparatedWithNames"},
            headers={
                "X-ClickHouse-User": store["username"],
                "X-ClickHouse-Key": store["password"],
            },
            content=sql.encode(),
        ) as answer,
    ):
        text, more = _start(answer)
    if not answer.is_success:
        raise QueryError(_reason(text))
    if not more:
        return text.rstrip("\n") or "The answer is empty."
    # Only whole lines, unless the first alone is too long.
    shown = text[: text.rfind("\n")] if "\n" in text else text
    return (
        f"CUT: this is only the start of the answer, {len(shown):,} characters. An answer has "
        f"{MOST_CHARACTERS:,} at most. Ask for fewer rows or columns.\n\n{shown}"
    )


def _start(answer: httpx.Response) -> tuple[str, bool]:
    """The text up to the cap, and whether there is more of it."""
    end = time.monotonic() + SECONDS
    text = ""
    for piece in answer.iter_text():
        text += piece
        if len(text) > MOST_CHARACTERS:
            return text[:MOST_CHARACTERS], True
        if time.monotonic() > end:
            raise QueryError(f"ClickHouse took longer than {SECONDS} seconds: ask for less")
    return text, False


def _reason(said: str) -> str:
    return "ClickHouse refused: " + re.sub(r" \(version [^)]*\)+\s*$", "", said)[:_LONGEST_REASON]


@contextmanager
def _a_place() -> Iterator[None]:
    if not _places.acquire(blocking=False):
        raise QueryError(f"{AT_ONCE} queries run already, which is the most: ask again")
    try:
        yield
    finally:
        _places.release()


@contextmanager
def _lost() -> Iterator[None]:
    """ClickHouse breaks off when it fails after the answer has begun, so a part never passes for
    the whole. The client's own words are left out, because they can hold the address."""
    try:
        yield
    except httpx.TimeoutException:
        raise QueryError(f"ClickHouse took longer than {SECONDS} seconds: ask for less") from None
    except httpx.HTTPError as error:
        raise QueryError(f"ClickHouse gave no whole answer ({type(error).__name__})") from None

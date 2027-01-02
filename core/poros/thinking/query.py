"""A seat's read of ClickHouse through Django: one statement, sent on as it is, and the start of its
answer. And what the tables are that it can read.

Who may read what is ClickHouse's to say. In the stack this is the user `sandbox`, whom the gate
takes for a seat's own requests too (`clickhouse/sandbox.xml`). Nothing here reads the statement.
"""

import json
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

import httpx
from django.conf import settings

from poros.warehouse.raw.tables import database_for

MARKET_DATA = "market_data"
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
    text, more = _sent(sql)
    if not more:
        return text.rstrip("\n") or "The answer is empty."
    # Only whole lines, unless the first alone is too long.
    shown = text[: text.rfind("\n")] if "\n" in text else text
    return (
        f"CUT: this is only the start of the answer, {len(shown):,} characters. An answer has "
        f"{MOST_CHARACTERS:,} at most. Ask for fewer rows or columns.\n\n{shown}"
    )


def about(table: str | None) -> str:
    """What the tables hold, or what the columns of one mean, by the comments in ClickHouse, which
    dbt makes of its models' descriptions. ClickHouse shows a user only what it can read."""
    # While dbt builds a table, another stands beside it for a moment.
    tables = _described(
        "SELECT name, comment FROM system.tables WHERE database = {database:String}"
        " AND NOT position(name, '__dbt_') ORDER BY name"
    )
    if table is None:
        return "\n\n".join(f"{MARKET_DATA}.{one['name']}\n{_said(one)}" for one in tables)
    name = table.removeprefix(f"{MARKET_DATA}.")
    found = [one for one in tables if one["name"] == name]
    if not found:
        known = ", ".join(one["name"] for one in tables)
        raise QueryError(f"there is no such table that you can read. There are: {known}")
    columns = _described(
        "SELECT name, type, comment FROM system.columns WHERE database = {database:String}"
        " AND table = {table:String} ORDER BY position",
        param_table=name,
    )
    lines = [f"{one['name']} ({one['type']}): {_said(one)}" for one in columns]
    return "\n".join([f"{MARKET_DATA}.{name}", _said(found[0]), "", *lines])


def _described(sql: str, **params: str) -> list[dict[str, str]]:
    database = database_for(settings.CLICKHOUSE["database"], MARKET_DATA)
    params |= {"param_database": database, "default_format": "JSONEachRow"}
    text, _ = _sent(sql, most=1_000_000, **params)
    return [json.loads(line) for line in text.splitlines()]


def _said(one: dict[str, str]) -> str:
    return " ".join(one["comment"].split()) or "Nothing is said of it."


def _sent(sql: str, *, most: int = MOST_CHARACTERS, **params: str) -> tuple[str, bool]:
    """The answer up to so many characters, and whether there is more of it."""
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
            params={"readonly": "1", "default_format": "TabSeparatedWithNames", **params},
            headers={
                "X-ClickHouse-User": store["username"],
                "X-ClickHouse-Key": store["password"],
            },
            content=sql.encode(),
        ) as answer,
    ):
        end = time.monotonic() + SECONDS
        text = ""
        for piece in answer.iter_text():
            text += piece
            if len(text) > most:
                break
            if time.monotonic() > end:
                raise QueryError(f"ClickHouse took longer than {SECONDS} seconds: ask for less")
    if not answer.is_success:
        reason = re.sub(r" \(version [^)]*\)+\s*$", "", text)
        raise QueryError(f"ClickHouse refused: {reason[:_LONGEST_REASON]}")
    return text[:most], len(text) > most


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

"""EODHD, the market data provider: one plain request, and an error that is safe to show."""

import json
import logging
from collections.abc import Mapping

import httpx

_TIMEOUT_SECONDS = 90

# EODHD takes its key only in the address. httpx logs addresses at INFO, and httpcore logs response
# headers at DEBUG.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class EodhdError(Exception):
    """EODHD's answer cannot be used. The message holds no address, key or provider text."""


class NotFoundError(EodhdError):
    """EODHD does not know what was asked for."""


def fetch(path: str, params: Mapping[str, str], *, base_url: str, api_key: str) -> bytes:
    """Return the body of EODHD's answer, without HTTP's own transfer compression.

    A body that holds the key is refused, because whatever this returns may be kept for good.
    """
    kind = EodhdError
    try:
        response = httpx.get(
            f"{base_url}{path}",
            params={**params, "api_token": api_key},
            timeout=_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as error:
        failure = f"no answer ({type(error).__name__})"
    else:
        if response.status_code != httpx.codes.OK:
            failure = f"HTTP {response.status_code}"
            if response.status_code == httpx.codes.NOT_FOUND:
                kind = NotFoundError
        elif api_key and api_key.encode() in response.content:
            failure = "the answer holds the key"
        else:
            return response.content
    # Raised out here so that httpx's error, which can hold the address, is not attached to it.
    raise kind(failure)


def total_rows(page: bytes, *, offset: int, limit: int) -> int:
    """Return how many rows all pages have together, after checking that this one is whole.

    The page's link to the next one is not looked at: an address can hold the key.
    """
    try:
        answer = json.loads(page)
    except (ValueError, RecursionError):
        answer = None
    # Raised out here, because the JSON error holds the whole page.
    match answer:
        case {"meta": {"total": int(total), "offset": int(start)}, "data": list(rows)}:
            pass
        case _:
            raise EodhdError("the answer is not a page")
    if start != offset:
        raise EodhdError("the answer is another page")
    if len(rows) != max(0, min(limit, total - offset)):
        raise EodhdError("the page does not have the rows that its total implies")
    return total


def listed_rows(page: bytes, *, limit: int) -> int:
    """Return how many rows a page has that is a plain list, after checking that it is one."""
    try:
        answer = json.loads(page)
    except (ValueError, RecursionError):
        answer = None
    # Raised out here, because the JSON error holds the whole page.
    if not isinstance(answer, list) or len(answer) > limit:
        raise EodhdError("the answer is not a page")
    return len(answer)


def check_rows_under(content: bytes, name: str) -> None:
    """Check that an answer is an object with a list of rows under `name`.

    It cannot tell a list that was cut short: the answer gives no total.
    """
    try:
        answer = json.loads(content)
    except (ValueError, RecursionError):
        answer = None
    # Raised out here, because the JSON error holds the whole answer.
    rows = answer.get(name) if isinstance(answer, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise EodhdError("the answer is not a list of rows")

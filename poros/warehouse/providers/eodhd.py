"""EODHD, the market data provider: one plain request, and an error that is safe to show."""

import logging
from collections.abc import Mapping

import httpx

_BASE_URL = "https://eodhd.com/api"
_TIMEOUT_SECONDS = 90

# EODHD takes its key only in the address. httpx logs addresses at INFO, and httpcore logs response
# headers at DEBUG.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class EodhdError(Exception):
    """EODHD did not answer with HTTP 200. The message holds no address, key or provider text."""


def fetch(path: str, params: Mapping[str, str], *, api_key: str) -> bytes:
    """Return the body of EODHD's answer, without HTTP's own transfer compression."""
    try:
        response = httpx.get(
            f"{_BASE_URL}{path}",
            params={**params, "api_token": api_key},
            timeout=_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as error:
        failure = f"no answer ({type(error).__name__})"
    else:
        if response.status_code == httpx.codes.OK:
            return response.content
        failure = f"HTTP {response.status_code}"
    # Raised out here so that httpx's error, which can hold the address, is not attached to it.
    raise EodhdError(failure)

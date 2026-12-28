from collections.abc import Callable, Iterator
from pathlib import Path

import clickhouse_connect
import httpx
import pytest
from clickhouse_connect.driver.client import Client
from django.conf import settings
from pytest_django.fixtures import Settings

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

KEY = "invented-key-0123"

type Answer = Callable[[httpx.Request], httpx.Response]
type Provider = Callable[[Answer], None]


def pytest_sessionstart() -> None:
    """Refuse stores that are not local, and keep the tests out of the working ClickHouse database.

    A shell may export a server's address, and the tests create and drop databases there.
    """
    hosts = {
        "POROS_DATABASE_URL": settings.DATABASES["default"]["HOST"],
        "POROS_CLICKHOUSE_URL": settings.CLICKHOUSE["host"],
    }
    for variable, host in hosts.items():
        if host not in _LOCAL_HOSTS:
            pytest.exit(f"refusing to run tests: {variable} is not local ({host})", returncode=3)
    settings.CLICKHOUSE = {**settings.CLICKHOUSE, "database": settings.TEST_DATABASE}


@pytest.fixture
def clickhouse() -> Iterator[Client]:
    """A client on this working copy's own ClickHouse test database, empty for each test."""
    name = settings.TEST_DATABASE
    with clickhouse_connect.get_client(**{**settings.CLICKHOUSE, "database": "default"}) as server:
        server.command(f"DROP DATABASE IF EXISTS {name} SYNC")
        server.command(f"CREATE DATABASE {name}")
        try:
            with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
                yield client
        finally:
            server.command(f"DROP DATABASE {name} SYNC")


@pytest.fixture
def archive(settings: Settings, tmp_path: Path) -> Path:
    """An archive of the test's own, an invented key, and EODHD's own address."""
    settings.ARCHIVE_DIR = tmp_path / "archive"
    settings.EODHD_API_KEY = KEY
    settings.EODHD_BASE_URL = "https://eodhd.com/api"
    return tmp_path / "archive"


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Provider:
    """Answer every request in place of the network."""

    def answer_with(answer: Answer) -> None:
        monkeypatch.setattr(
            httpx.HTTPTransport, "handle_request", lambda _transport, request: answer(request)
        )

    return answer_with

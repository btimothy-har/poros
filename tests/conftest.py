from collections.abc import Iterator

import clickhouse_connect
import pytest
from clickhouse_connect.driver.client import Client
from django.conf import settings

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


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

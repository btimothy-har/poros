import hashlib
from pathlib import Path

import pytest
from clickhouse_connect.driver.client import Client
from django.db import connection

_COPY = hashlib.sha256(str(Path(__file__).resolve().parents[2]).encode()).hexdigest()[:12]


@pytest.mark.django_db
def test_postgres_tests_run_in_this_copys_own_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        assert cursor.fetchone() == (f"test_poros_{_COPY}",)


def test_clickhouse_tests_run_in_this_copys_own_database(clickhouse: Client) -> None:
    assert clickhouse.command("SELECT currentDatabase()") == f"test_poros_{_COPY}"

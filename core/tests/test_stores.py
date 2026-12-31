import hashlib
from pathlib import Path

import pytest
from clickhouse_connect.driver.client import Client
from django.db import connection

from poros.warehouse.raw.tables import create_tables, database_for

_COPY = hashlib.sha256(str(Path(__file__).resolve().parents[2]).encode()).hexdigest()[:12]


@pytest.mark.django_db
def test_postgres_tests_run_in_this_copys_own_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        assert cursor.fetchone() == (f"test_poros_{_COPY}",)


def test_clickhouse_tests_run_in_this_copys_own_database(clickhouse: Client) -> None:
    assert clickhouse.command("SELECT currentDatabase()") == f"test_poros_{_COPY}"


def test_the_databases_of_a_test_are_this_copys_own(clickhouse: Client) -> None:
    create_tables(clickhouse)
    own = f"test_poros_{_COPY}"
    found = clickhouse.query(f"SHOW DATABASES LIKE '%{_COPY}%'").result_rows
    assert {row[0] for row in found} == {own, f"{own}_eodhd_raw", f"{own}_reference"}


def test_the_servers_address_gives_the_databases_their_plain_names() -> None:
    assert database_for("poros", "eodhd_raw") == "eodhd_raw"

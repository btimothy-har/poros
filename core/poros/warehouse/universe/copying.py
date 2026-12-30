"""Copying the codes, members and sectors to ClickHouse, where a model can join them to bronze.

`references/spine.md` describes the tables there, and the query that reads them.
"""

from typing import Any

from clickhouse_connect.driver.client import Client
from django.db import connection, transaction

from poros.warehouse.raw.tables import create_tables

# Any number that no other lock of Poros's has.
_LOCK = 20261230

# What each table gets. What still holds ends on a far day in place of null, so that a reader needs
# no second condition, and what never held is left out.
_ROWS = {
    # The moments of the flags that no person has closed are cut out of a code's period. So a code
    # in doubt has no row, and resolves to nobody. One statement, so that the codes and the flags
    # are of one moment.
    "spine_code": """
        SELECT code.code, code.security_id, lower(sure),
            coalesce(upper(sure), '2200-01-01 00:00:00+00')
        FROM identity_code AS code
        CROSS JOIN LATERAL unnest(
            tstzmultirange(tstzrange(code.since, code.until)) - coalesce(
                (
                    SELECT range_agg(tstzrange(flag.since, flag.until))
                    FROM identity_flag AS flag
                    WHERE flag.security_id = code.security_id AND flag.closed_by_id IS NULL
                ),
                '{}'
            )
        ) AS sure
    """,
    "spine_member": """
        SELECT universe_id, security_id, since, coalesce(until, '2200-01-01')
        FROM universe_member
        WHERE until IS NULL OR since < until
    """,
    "spine_sector": """
        SELECT security_id, sector, since,
            lead(since, 1, '2200-01-01') OVER (PARTITION BY security_id ORDER BY since)
        FROM universe_sector
    """,
}


class CopyRunningError(Exception):
    """Another copy is running, so this one did nothing."""


def copy(client: Client) -> dict[str, int]:
    """Replace each table by what Postgres holds now, and return how many rows each has."""
    # Two copies at once would write to the same side tables. The lock ends with the transaction.
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [_LOCK])
        if cursor.fetchone() != (True,):
            raise CopyRunningError("another copy is running, so this one did nothing")
        create_tables(client)
        counts = {}
        for table, query in _ROWS.items():
            cursor.execute(query)
            rows = cursor.fetchall()
            _write_beside(client, table, rows)
            counts[table] = len(rows)
        for table in _ROWS:
            _replace(client, table)
    return counts


def _write_beside(client: Client, table: str, rows: list[tuple[Any, ...]]) -> None:
    client.command(f"CREATE OR REPLACE TABLE {table}_new AS {table}")
    if rows:
        client.insert(f"{table}_new", rows, settings={"async_insert": 0})


def _replace(client: Client, table: str) -> None:
    """Put the new rows in place of the old in one step, so that a reader sees either.

    Sent twice, it changes nothing, while a second EXCHANGE TABLES would put the old rows back.
    """
    client.command(
        f"ALTER TABLE {table} REPLACE PARTITION tuple() FROM {table}_new",
        # Without it, ClickHouse refuses to empty a table this way.
        settings={"allow_replace_partition_from_empty_source": 1},
    )
    client.command(f"DROP TABLE {table}_new")

"""Copying the securities, codes, members and sectors to ClickHouse, into the database `reference`,
where a model can read them and join them to the prices.

`references/spine.md` describes the tables there, and the query that reads them.
"""

from typing import Any

from clickhouse_connect.driver.client import Client
from django.db import connection, transaction

from poros.warehouse.raw.tables import REFERENCE, create_tables, full_name

# Any number that no other lock of Poros's has.
_LOCK = 20261230

# What each table gets. What still holds ends on a far day in place of null, so that a reader needs
# no second condition, and what never held is left out.
_ROWS = {
    # Every admitted security, with the code it holds now. A doubt is a flag that no person has
    # closed and that stands now, as `code_of` has it.
    "securities": """
        SELECT security.id, coalesce(code.code, ''),
            EXISTS (
                SELECT FROM identity_flag AS flag
                WHERE flag.security_id = security.id AND flag.closed_by_id IS NULL
                    AND flag.since <= now() AND (flag.until IS NULL OR now() < flag.until)
            ),
            (SELECT max(at) FROM identity_change)
        FROM identity_security AS security
        LEFT JOIN identity_code AS code ON code.security_id = security.id
            AND code.since <= now() AND (code.until IS NULL OR now() < code.until)
    """,
    # The moments of the flags that no person has closed are cut out of a code's period. So a code
    # in doubt has no row, and resolves to nobody. One statement, so that the codes and the flags
    # are of one moment.
    "security_codes": """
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
    "universe_members": """
        SELECT universe_id, security_id, since, coalesce(until, '2200-01-01')
        FROM universe_member
        WHERE until IS NULL OR since < until
    """,
    "security_sectors": """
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
    beside = full_name(client, REFERENCE, f"{table}_new")
    client.command(f"CREATE OR REPLACE TABLE {beside} AS {full_name(client, REFERENCE, table)}")
    if rows:
        client.insert(beside, rows, settings={"async_insert": 0})


def _replace(client: Client, table: str) -> None:
    """Put the new rows in place of the old in one step, so that a reader sees either.

    Sent twice, it changes nothing, while a second EXCHANGE TABLES would put the old rows back.
    """
    beside = full_name(client, REFERENCE, f"{table}_new")
    client.command(
        f"ALTER TABLE {full_name(client, REFERENCE, table)}"
        f" REPLACE PARTITION tuple() FROM {beside}",
        # Without it, ClickHouse refuses to empty a table this way.
        settings={"allow_replace_partition_from_empty_source": 1},
    )
    client.command(f"DROP TABLE {beside}")

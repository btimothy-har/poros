"""The raw tables and the reference tables, as numbered SQL files with one statement each.

A table's layer is its database, `bronze` or `reference`. Every load and every copy of the reference
tables runs all the files, in order. So each one has to be safe to run again, and what a merged one
defines is never edited: a change to a table is the next file, such as `ADD COLUMN IF NOT EXISTS`.

Only a table's name is changed in the files themselves, together with a line in `_MOVED`. A store
that has the table under its old name gets it renamed before the files run, so they find it there.
`references/bronze.md` has the same rule, with more words.
"""

from pathlib import Path

from clickhouse_connect.driver.binding import quote_identifier
from clickhouse_connect.driver.client import Client

_LAYERS = ("bronze", "reference")

# Tables that had another name once, in the address's database, and where each belongs now.
_MOVED = {
    "bronze_bars": ("bronze", "daily_prices"),
    "bronze_splits": ("bronze", "splits"),
    "bronze_dividends": ("bronze", "dividends"),
    "spine_code": ("reference", "security_codes"),
    "spine_member": ("reference", "universe_members"),
    "spine_sector": ("reference", "security_sectors"),
}

# What a copy that was stopped under those names left beside them, for the next one to clear away.
_LEFT_BEHIND = ("spine_code_new", "spine_member_new", "spine_sector_new")


def layer_database(address_database: str, layer: str) -> str:
    """The layer's own name when the address names the database `poros`, as the server's does.

    With any other database the layers are apart, as `<database>_bronze`: so each working copy's
    tests have their own. `dbt/profiles.yml` has the same rule.
    """
    return layer if address_database == "poros" else f"{address_database}_{layer}"


def full_name(client: Client, layer: str, table: str) -> str:
    """A table's database and name, as a statement of this client's needs them."""
    database = layer_database(str(client.database), layer)
    return f"{quote_identifier(database)}.{quote_identifier(table)}"


def create_tables(client: Client) -> None:
    databases = {layer: layer_database(str(client.database), layer) for layer in _LAYERS}
    for database in databases.values():
        client.command(f"CREATE DATABASE IF NOT EXISTS {quote_identifier(database)}")
    move_old_tables(client)
    for file in sorted(Path(__file__).parent.glob("*.sql")):
        client.command(file.read_text(), parameters=databases)


def move_old_tables(client: Client) -> None:
    """Rename what still has its old name. ClickHouse moves the table as it is and rewrites no row.

    Each rename is whole or not at all, so a run that is cut off is finished by the next one. Where
    both names exist, an older version ran after the move, and its table is left as it is.
    Where there is nothing to rename, nothing is made.
    """
    for old, (layer, name) in _MOVED.items():
        database = layer_database(str(client.database), layer)
        new = full_name(client, layer, name)
        if client.command(f"EXISTS TABLE {old}") and not client.command(f"EXISTS TABLE {new}"):
            client.command(f"CREATE DATABASE IF NOT EXISTS {quote_identifier(database)}")
            # Another run may have moved it since.
            client.command(f"RENAME TABLE IF EXISTS {old} TO {new}")
    for name in _LEFT_BEHIND:
        client.command(f"DROP TABLE IF EXISTS {name}")

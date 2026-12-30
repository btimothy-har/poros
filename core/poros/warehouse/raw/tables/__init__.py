"""The raw tables and the spine's, as numbered SQL files with one statement each.

Every load and every copy of the spine runs them all, in order. So each one has to be safe to run
again, and one that has been merged is never edited: a change to a table is the next file, such as
`ADD COLUMN IF NOT EXISTS`.
"""

from pathlib import Path

from clickhouse_connect.driver.client import Client


def create_tables(client: Client) -> None:
    for file in sorted(Path(__file__).parent.glob("*.sql")):
        client.command(file.read_text())

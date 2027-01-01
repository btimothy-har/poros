"""The provider's symbol changes, from landing into `eodhd_raw.symbol_changes`.

Each capture has the changes of the 30 days before it, so a change is there once for each capture
that holds it. A row with a value that cannot be typed is loaded without it, and says which.
"""

from poros.warehouse.raw.loading import Table, optional_day, optional_text, text

TABLE = Table(
    "symbol_changes",
    {
        "old_symbol": text,
        "new_symbol": text,
        "company_name": optional_text,
        "effective": optional_day,
        "exchange": optional_text,
    },
    keeps_untyped=True,
)

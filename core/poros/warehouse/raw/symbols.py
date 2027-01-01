"""Symbol lists, from landing into `eodhd_raw.symbols`, nothing removed and nothing corrected.

A row with a value that cannot be typed is loaded without it, and says which.
"""

from poros.warehouse.raw.loading import Table, optional_text, text

TABLE = Table(
    "symbols",
    {
        "Code": text,
        "Name": optional_text,
        "Country": optional_text,
        "Exchange": optional_text,
        "Currency": optional_text,
        "Type": optional_text,
        "Isin": optional_text,
    },
    keeps_untyped=True,
)

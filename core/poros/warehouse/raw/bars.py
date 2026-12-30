"""Bars, from landing into the table `bronze_bars`, with nothing removed and nothing corrected."""

from poros.warehouse.raw.loading import Table, day, optional_number, text

TABLE = Table(
    "bronze_bars",
    {
        "code": text,
        "exchange_short_name": text,
        "date": day,
        "open": optional_number,
        "high": optional_number,
        "low": optional_number,
        "close": optional_number,
        "adjusted_close": optional_number,
        "volume": optional_number,
    },
)

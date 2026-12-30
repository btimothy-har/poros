"""Dividends, from landing into `bronze_dividends`, with nothing removed and nothing corrected."""

from poros.warehouse.raw.loading import (
    Table,
    day,
    decimal_text,
    optional_day,
    optional_text,
    text,
)

TABLE = Table(
    "bronze_dividends",
    {
        "code": text,
        "exchange": text,
        "date": day,
        "dividend": decimal_text,
        "currency": text,
        "unadjustedValue": decimal_text,
        "declarationDate": optional_day,
        "recordDate": optional_day,
        "paymentDate": optional_day,
        "period": optional_text,
    },
)

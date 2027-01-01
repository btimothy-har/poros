"""The provider's earnings calendar, from landing into `eodhd_raw.earnings_calendar`.

A capture is one object with its rows in a list, and has every market's report days from 30 days
before its own day to 120 after it. So a period is there once for each capture that holds it. A row
with a value that cannot be typed is loaded without it, and says which.
"""

from poros.warehouse.raw.loading import Table, optional_day, optional_number, optional_text, text

TABLE = Table(
    "earnings_calendar",
    {
        "code": text,
        "report_date": optional_day,
        "date": optional_day,
        "before_after_market": optional_text,
        "currency": optional_text,
        "actual": optional_number,
        "estimate": optional_number,
        "difference": optional_number,
        "percent": optional_number,
    },
    keeps_untyped=True,
    rows_under="earnings",
)

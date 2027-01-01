"""The provider's economic events of the United States, from landing into
`eodhd_raw.economic_events`.

A capture is one or two pages, and has the releases from 30 days before its own day to 60 after it.
So a release is there once for each capture that holds it. A row with a value that cannot be typed
is loaded without it, and says which.
"""

from poros.warehouse.raw.loading import (
    Table,
    optional_clock,
    optional_number,
    optional_text,
    optional_whole,
    text,
)

TABLE = Table(
    "economic_events",
    {
        "id": text,
        "type": optional_text,
        "category": optional_text,
        "importance": optional_text,
        "status": optional_text,
        "country": optional_text,
        "date": optional_clock,
        "period": optional_text,
        "comparison": optional_text,
        "actual": optional_number,
        "estimate": optional_number,
        "previous": optional_number,
        "previous_revised_from": optional_number,
        "change": optional_number,
        "change_percentage": optional_number,
        "unit": optional_text,
        "scale": optional_text,
        "updated_at": optional_whole,
    },
    keeps_untyped=True,
    paged=True,
)

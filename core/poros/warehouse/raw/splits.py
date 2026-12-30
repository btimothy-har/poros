"""Splits, from landing into `bronze_splits`, with nothing removed and nothing corrected."""

from poros.warehouse.raw.loading import Table, day, text

TABLE = Table(
    "bronze_splits",
    {
        "code": text,
        "exchange": text,
        "date": day,
        # The ratio as sent, such as `2.000000/1.000000`. Reading it is a later layer's job.
        "split": text,
    },
)

"""The whole market's news, from landing into `eodhd_raw.news`, nothing removed or corrected.

A capture is many pages, and a day is captured as today so far and again once it is over. Every
capture is loaded, so an article is there once for each that holds it. A row with a value that
cannot be typed is loaded without it, and says which.
"""

from poros.warehouse.raw.loading import (
    Table,
    optional_moment,
    optional_text,
    scores,
    texts,
)

TABLE = Table(
    "news",
    {
        "date": optional_moment,
        "title": optional_text,
        "content": optional_text,
        "link": optional_text,
        "symbols": texts,
        "tags": texts,
        "sentiment": scores,
    },
    keeps_untyped=True,
    paged=True,
)

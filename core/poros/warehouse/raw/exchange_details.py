"""The exchange's holidays and early closes, from landing into `eodhd_raw.exchange_holidays` and
`eodhd_raw.exchange_early_closes`, nothing removed and nothing corrected.

One answer holds both. A row with a value that cannot be typed is loaded without it, and says which.
"""

from poros.warehouse.raw.loading import Table, day, optional_text

_FIELDS = {"Date": day, "Holiday": optional_text, "Type": optional_text}

HOLIDAYS = Table("exchange_holidays", _FIELDS, keeps_untyped=True, values_under="ExchangeHolidays")

# The time is a text here, and the model reads it.
EARLY_CLOSES = Table(
    "exchange_early_closes",
    {**_FIELDS, "EarlyClose": optional_text},
    keeps_untyped=True,
    values_under="ExchangeEarlyCloseDays",
)

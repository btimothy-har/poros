"""The datasets that Poros captures. A new one is one more entry here."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Dataset:
    """What one capture asks for. `name` is its folder in landing, so it can never change."""

    name: str
    provider: str
    path: str
    params: Mapping[str, str]
    # The provider only ever tells today's state. A day that was not captured stays missing.
    today_only: bool = False
    # The request names the days from this many before today up to today.
    days_back: int | None = None
    # The answer comes in pages of this many rows, one request for each.
    page_size: int | None = None

    def params_for(self, session: date, offset: int = 0) -> dict[str, str]:
        """The parameters of one request, all but the key."""
        asked: dict[str, str] = {}
        if not self.today_only:
            asked["date"] = session.isoformat()
        if self.days_back is not None:
            asked["from"] = (session - timedelta(days=self.days_back)).isoformat()
            asked["to"] = session.isoformat()
        if self.page_size is not None:
            asked["page[limit]"] = str(self.page_size)
            asked["page[offset]"] = str(offset)
        return {**asked, **self.params}


DATASETS = {
    dataset.name: dataset
    for dataset in [
        # The whole US market's daily bars.
        Dataset("bars", "eodhd", "/eod-bulk-last-day/US", {"fmt": "json"}),
        # The whole US market's splits.
        Dataset("splits", "eodhd", "/eod-bulk-last-day/US", {"type": "splits", "fmt": "json"}),
        # The whole US market's dividends.
        Dataset(
            "dividends", "eodhd", "/eod-bulk-last-day/US", {"type": "dividends", "fmt": "json"}
        ),
        # Every US code of today, with its name, exchange and type.
        Dataset("symbols", "eodhd", "/exchange-symbol-list/US", {"fmt": "json"}, today_only=True),
        # Which code became which. The days overlap, so that a change added late is still caught.
        Dataset(
            "symbol-changes",
            "eodhd",
            "/symbol-change-history",
            {"fmt": "json"},
            today_only=True,
            days_back=30,
        ),
        # The FIGI, CIK and other identifiers of every US code, live or delisted. It comes last,
        # because it takes more than a hundred requests.
        Dataset(
            "id-mapping",
            "eodhd",
            "/id-mapping",
            {"filter[ex]": "US"},
            today_only=True,
            page_size=1000,
        ),
    ]
}

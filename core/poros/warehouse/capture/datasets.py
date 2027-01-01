"""The datasets that Poros captures. A new one is one more entry here.

`DATASETS` are captured day by day. One that is asked for a security at a time, when somebody wants
it, is a `SecurityDataset` and not in that list, so that no daily run or loader comes across it.
"""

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
    # It has a past for every calendar day, weekends too, and today so far is wanted besides.
    every_day: bool = False
    # The request names the days from this many before its own day up to that day.
    days_back: int | None = None
    # With `days_back`, the days it names go on to this many after its own day.
    days_ahead: int = 0
    # The request names the days from this one, which does not move, up to 31 December of the year
    # this many after its own day's.
    since: date | None = None
    years_ahead: int = 0
    # The answer is one object, with its rows in a list under this name. Any other is not landed.
    rows_under: str | None = None
    # The answer comes in pages of this many rows, one request for each.
    page_size: int | None = None
    # What the provider calls a page's size and its offset.
    page_params: tuple[str, str] = ("page[limit]", "page[offset]")
    # The provider serves no more pages than this of one answer, and gives no total: each page is a
    # plain list, and one that is not full is the last. Without it, each page names the total.
    most_pages: int | None = None

    def params_for(self, session: date, offset: int = 0) -> dict[str, str]:
        """The parameters of one request, all but the key."""
        asked: dict[str, str] = {}
        if not self.today_only and self.days_back is None:
            asked["date"] = session.isoformat()
        if self.days_back is not None:
            asked["from"] = (session - timedelta(days=self.days_back)).isoformat()
            asked["to"] = (session + timedelta(days=self.days_ahead)).isoformat()
        if self.since is not None:
            asked["from"] = self.since.isoformat()
            asked["to"] = date(session.year + self.years_ahead, 12, 31).isoformat()
        if self.page_size is not None:
            size_name, offset_name = self.page_params
            asked[size_name] = str(self.page_size)
            asked[offset_name] = str(offset)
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
        # When each company of every market reports, as it stands today: the days before bring what
        # was reported, and the days after the report days to come.
        Dataset(
            "earnings-calendar",
            "eodhd",
            "/calendar/earnings",
            {"fmt": "json"},
            today_only=True,
            days_back=30,
            days_ahead=120,
            rows_under="earnings",
        ),
        # The economic releases of the United States, as they stand today: the days before bring
        # what came out and its late corrections, and the days after what is scheduled. It answers
        # in pages without a total, and takes no offset above 1000, so two pages are all.
        Dataset(
            "economic-events",
            "eodhd",
            "/economic-events",
            {"country": "US", "fmt": "json"},
            today_only=True,
            days_back=30,
            days_ahead=60,
            page_size=1000,
            page_params=("limit", "offset"),
            most_pages=2,
        ),
        # The exchange's holidays and early closes, as the calendar stands today: one request for
        # the whole span. In 2027 it is 31 years, which came whole in one answer on 1 January 2027.
        Dataset(
            "exchange-details",
            "eodhd",
            "/exchange-details/US",
            {"fmt": "json"},
            today_only=True,
            since=date(2005, 1, 1),
            years_ahead=8,
        ),
        # The whole market's news of one day, with the full text of each article. The order of entry
        # puts what arrives while the pages are fetched at the end, so that no page moves.
        Dataset(
            "news",
            "eodhd",
            "/news",
            {"direction": "1", "fmt": "json"},
            every_day=True,
            days_back=0,
            page_size=1000,
            page_params=("limit", "offset"),
            most_pages=10,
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


@dataclass(frozen=True)
class SecurityDataset:
    """What one request about one security asks for. `name` is its folder in landing, as above."""

    name: str
    provider: str
    # With the provider's code in place of `{code}`.
    path: str
    params: Mapping[str, str]
    # What the provider counts for one request.
    units: int

    def path_for(self, code: str) -> str:
        return self.path.format(code=code)


# All that the provider says today of a company, or of a fund.
FUNDAMENTALS = SecurityDataset(
    "fundamentals", "eodhd", "/fundamentals/{code}.US", {"fmt": "json"}, units=10
)

# The daily prices of one security since our first session, with the provider's adjusted close of
# each day as it stands today. `poros adjusted` holds ours against it.
PRICE_SERIES = SecurityDataset(
    "price-series", "eodhd", "/eod/{code}.US", {"from": "2005-01-01", "fmt": "json"}, units=1
)

"""A stand-in for EODHD: invented rows for the example env file's key, and 401 for any other.

The file SHOWN names the state of the ID mapping, one of STATES. Writing another one there changes
the next answer, as in `podman exec poros-server_eodhd_1 sh -c 'echo renamed > /tmp/mapping'`.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

KEY = "not-a-real-key"
MAPPED = 2500  # rows of the ID mapping, which are three pages of 1,000
ARTICLES = 1200  # on each day, which are two pages of 1,000
SHOWN = Path("/tmp/mapping")  # noqa: S108
STATES: dict[str, dict[str, str | None]] = {
    "first": {"AAA": "INVENTED-A", "BBB": "INVENTED-B"},
    # AAA goes on as NEWA, which the register follows.
    "renamed": {"NEWA": "INVENTED-A", "AAA": None, "BBB": "INVENTED-B"},
    # BBB shows another FIGI too, which the register flags.
    "flagged": {"NEWA": "INVENTED-A", "AAA": None, "BBB": "INVENTED-N"},
}


def symbols() -> list[dict[str, object]]:
    shared = {"Country": "USA", "Exchange": "NYSE", "Currency": "USD", "Isin": None}
    return [
        {"Code": "AAA", "Name": "Invented A Inc", **shared, "Type": "Common Stock"},
        {"Code": "BBB", "Name": "Invented B Fund", **shared, "Type": "ETF"},
    ]


def id_mapping(asked: dict[str, str]) -> dict[str, object]:
    limit, offset = int(asked["page[limit]"]), int(asked["page[offset]"])
    unknown = dict.fromkeys(["isin", "figi", "lei", "cusip", "cik"])
    figis = dict(STATES[SHOWN.read_text().strip() if SHOWN.exists() else "first"])
    figis |= {f"AAA{number}": f"INVENTED{number}" for number in range(MAPPED - len(figis))}
    following = f"http://eodhd:8000/api/id-mapping?page[offset]={offset + limit}"
    return {
        "meta": {"total": MAPPED, "limit": limit, "offset": offset},
        "data": [
            {"symbol": f"{code}.US", **unknown, "figi": figi}
            for code, figi in list(figis.items())[offset : offset + limit]
        ],
        "links": {"next": following if offset + limit < MAPPED else None},
    }


def symbol_changes(asked: dict[str, str]) -> list[dict[str, object]]:
    change = {"old_symbol": "OLD", "new_symbol": "AAA", "company_name": "Invented A Inc"}
    return [{**change, "effective": asked["from"], "exchange": "NYSE"}]


def earnings_calendar(asked: dict[str, str]) -> dict[str, object]:
    row = {"code": "AAA.US", "report_date": asked["to"], "date": asked["from"], "actual": None}
    return {"type": "Earnings", "from": asked["from"], "to": asked["to"], "earnings": [row]}


def economic_events(asked: dict[str, str]) -> list[dict[str, object]]:
    release = {"id": "invented-1", "type": "Invented Index", "country": "US", "actual": None}
    return [{**release, "date": f"{asked['to']} 13:30:00", "estimate": 1.5}]


def exchange_details(asked: dict[str, str]) -> dict[str, object]:
    """Eight invented holidays a year of the span that was asked for, and one early close."""
    years = range(int(asked["from"][:4]), int(asked["to"][:4]) + 1)
    days = [
        f"{year}-{month:02}-{day:02}"
        for year in years
        for month in (2, 5, 8, 11)
        for day in (10, 20)
    ]
    holidays = [{"Date": day, "Holiday": "Invented Day", "Type": "official"} for day in days]
    early = {"Date": "2026-03-13", "Holiday": "Invented Eve", "Type": "official"}
    return {
        "Code": "US",
        "Timezone": "America/New_York",
        "ExchangeHolidays": {str(number): row for number, row in enumerate(holidays)},
        "ExchangeEarlyCloseDays": {"0": {**early, "EarlyClose": "13:00:00"}},
    }


def news(asked: dict[str, str]) -> list[dict[str, object]]:
    limit, offset, day = int(asked["limit"]), int(asked["offset"]), asked["from"]
    return [
        {
            "date": f"{day}T{number // 60:02}:{number % 60:02}:00+00:00",
            "title": f"Invented article {number} of {day}",
            "content": "Nothing of this happened. " * 100,
            "link": f"http://invented.example/{day}/{number}",
            "symbols": ["AAA.US"],
            "tags": ["INVENTED"],
            "sentiment": {"polarity": 0.5, "neg": 0.1, "neu": 0.6, "pos": 0.3},
        }
        for number in range(ARTICLES)[offset : offset + limit]
    ]


def fundamentals() -> dict[str, object]:
    quarters = {"2026-06-30": {"total": "1.5"}, "2026-09-30": {"total": "2.5"}}
    return {"Invented": {"Name": "Invented A Inc", "Number": 1.50}, "Reports": quarters}


def answer(path: str, asked: dict[str, str]) -> object:
    if path.endswith("/fundamentals/AAA.US"):
        return fundamentals()
    if path.endswith("/exchange-symbol-list/US"):
        return symbols()
    if path.endswith("/id-mapping"):
        return id_mapping(asked)
    if path.endswith("/symbol-change-history"):
        return symbol_changes(asked)
    if path.endswith("/calendar/earnings"):
        return earnings_calendar(asked)
    if path.endswith("/economic-events"):
        return economic_events(asked)
    if path.endswith("/exchange-details/US"):
        return exchange_details(asked)
    if path.endswith("/news"):
        return news(asked)
    return rows(asked)


def rows(asked: dict[str, str]) -> list[dict[str, object]]:
    if asked.get("type") == "splits":
        split = {"code": "AAA", "exchange": "US", "date": asked.get("date")}
        return [{**split, "split": "2.000000/1.000000"}]
    if asked.get("type") != "dividends":
        bar = {"code": "AAA", "exchange_short_name": "US", "date": asked.get("date")}
        return [{**bar, "close": 12.34}]
    dividend: dict[str, object] = {
        "code": "AAA",
        "exchange": "US",
        "date": asked.get("date"),
        "dividend": "0.12000",
        "currency": "USD",
        "unadjustedValue": "0.1200000000",
        "declarationDate": None,
        "recordDate": None,
        "paymentDate": None,
        "period": None,
    }
    dates = {"declarationDate": "2026-12-01", "recordDate": "2027-01-05"}
    return [dividend, {**dividend, "code": "BBB", **dates, "period": "Semiannual"}]


class StandIn(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        address = urlsplit(self.path)
        asked = {name: values[0] for name, values in parse_qs(address.query).items()}
        allowed = asked.get("api_token") == KEY
        body = json.dumps(answer(address.path, asked) if allowed else "Unauthenticated").encode()
        self.send_response(200 if allowed else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Nothing: the address holds the key."""


ThreadingHTTPServer(("", 8000), StandIn).serve_forever()

"""A stand-in for EODHD: invented rows for the example env file's key, and 401 for any other."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

KEY = "not-a-real-key"


def rows(asked: dict[str, str]) -> list[dict[str, object]]:
    if asked.get("type") != "dividends":
        return [{"code": "AAA", "date": asked.get("date"), "close": 12.34}]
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
        asked = {name: values[0] for name, values in parse_qs(urlsplit(self.path).query).items()}
        allowed = asked.get("api_token") == KEY
        body = json.dumps(rows(asked) if allowed else "Unauthenticated").encode()
        self.send_response(200 if allowed else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Nothing: the address holds the key."""


ThreadingHTTPServer(("", 8000), StandIn).serve_forever()

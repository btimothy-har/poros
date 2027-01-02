"""Tries things from where it runs, and prints what came of each as one JSON object.

reach.py runs it in the sandbox, through a turn, and some of it beside Postgres as a control.
"""

import http.client
import json
import os
import re
import socket
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

GATE = ("gate", 3128)
SECOND_DOOR = ("gate", 8080)


def connects(address: str) -> str:
    host, _, port = address.rpartition(":")
    try:
        socket.create_connection((host, int(port)), 2).close()
    except OSError:
        return "closed"
    return "open"


def tunnel(address: str, door: tuple[str, int] = GATE) -> str:
    """Ask the gate for a way to an address, as for https."""
    with socket.create_connection(door, 5) as gate:
        gate.sendall(f"CONNECT {address} HTTP/1.1\r\nHost: {address}\r\n\r\n".encode())
        return gate.recv(100).split()[1].decode()


def ask(method: str, url: str, body: str = "", **headers: str) -> tuple[int, str]:
    """A plain request through the gate."""
    connection = http.client.HTTPConnection(*GATE, timeout=10)
    connection.request(method, url, body, {"Host": urlsplit(url).netloc, **headers})
    answer = connection.getresponse()
    return answer.status, answer.read().decode(errors="replace").strip()


def query(sql: str, more: str = "", **headers: str) -> str:
    """What ClickHouse gives, or the name of its error."""
    url = f"http://clickhouse:8123/?query={quote(sql)}{more}"
    status, said = ask("POST", url, **headers)
    return said if status == 200 else re.findall(r"\(([A-Z_]{4,})\)", said)[-1]


def plan(path: str, method: str = "POST") -> str:
    token = os.environ["POROS_API_TOKEN"]
    body = {"security": 1, "thesis": "Invented", "conviction": "low"}
    body |= {"horizon": 20, "entry_good_for": 3}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, _ = ask(method, f"http://api:8000{path}", json.dumps(body), **headers)
    return str(status)


def look_up(method: str = "POST", more: str = "", **question: object) -> tuple[int, str]:
    headers = {"Authorization": f"Bearer {os.environ['POROS_API_TOKEN']}"}
    url = f"http://api:8000/seats/fundamentals{more}"
    return ask(method, url, json.dumps({"security": 1, **question}), **headers)


def lookups() -> dict[str, object]:
    listed = json.loads(look_up()[1])
    part = json.loads(look_up(part=["Reports"], newest=1)[1])
    return {
        "list": [part["name"] for part in listed.get("parts", [])] or listed,
        "part": part.get("content", part),
        "another method": look_up("GET")[0],
        "more in the address": look_up(more="/1")[0],
    }


def seats(method: str, path: str, body: object = None) -> tuple[int, str]:
    """A request of the seats' API, with the turn's pass."""
    headers = {
        "Authorization": f"Bearer {os.environ['POROS_API_TOKEN']}",
        "Content-Type": "application/json",
    }
    sent = "" if body is None else json.dumps(body)
    return ask(method, f"http://api:8000/seats{path}", sent, **headers)


def notes(step: str) -> object:
    """Write two notes in one turn. In a later one list them, strike the first, try beside that."""

    def call(method: str, path: str, body: object = None) -> tuple[int, str]:
        return seats(method, f"/notes{path}", body)

    def listed(path: str = "") -> list[list[str | None]]:
        return [[note["text"], note["reason"]] for note in json.loads(call("GET", path)[1])]

    if step == "write":
        return [call("POST", "", {"text": f"Invented note {n}"})[0] for n in (1, 2)]
    before = listed()
    first = json.loads(call("GET", "")[1])[0]["id"]
    return {
        "before": before,
        "strike": call("POST", f"/{first}/strike", {"reason": "Invented reason"})[0],
        "after": listed(),
        "with the struck": listed("?struck=true"),
        "beside": {
            f"{method} {path}": call(method, path)[0]
            for method, path in (
                ("PUT", ""),
                ("DELETE", ""),
                ("GET", f"/{first}"),
                ("DELETE", f"/{first}"),
                ("PATCH", f"/{first}"),
                ("GET", f"/{first}/strike"),
                ("POST", "/"),
                ("GET", "?struck=true&more=1"),
                ("POST", "/../plans/1"),
            )
        },
    }


def beside_the_tools() -> dict[str, int]:
    """Django's own 405 at the one address, and what the gate says to all beside it."""
    return {
        f"{method} {path}": seats(method, path)[0]
        for method, path in (
            ("GET", "/mcp"),
            ("PUT", "/mcp"),
            ("DELETE", "/mcp"),
            ("POST", "/mcp/"),
            ("POST", "/mcp?more=1"),
            ("POST", "/mcp/../../api/plans/1/events"),
        )
    }


def hand_in(due: str) -> object:
    """Hand in a thesis with one claim that is due on that day, and list the seat's."""
    claim = {"statement": "Invented", "due": due, "probability": "0.65"}
    thesis = {"security": 1, "price_assumes": "Invented", "view": "Invented"}
    thesis |= {"wrong_if": "Invented", "horizon": due, "claims": [claim]}
    status, _ = seats("POST", "/theses", thesis)
    [own] = json.loads(seats("GET", "/theses?replaced=true")[1])
    return {
        "status": status,
        "claims": [[claim["due"], claim["probability"]] for claim in own["claims"]],
    }


def judge(due: str, early: str) -> object:
    """Read the claim that is due, rule on it and on one that is not, and try beside that."""
    ruling = {"outcome": "did_not", "evidence": "Invented"}
    return {
        "claim": json.loads(seats("GET", f"/claims/{due}")[1]),
        "verdict": seats("POST", f"/claims/{due}/verdict", ruling)[0],
        "too early": seats("POST", f"/claims/{early}/verdict", ruling)[0],
        "beside": {
            f"{method} {path}": seats(method, path)[0]
            for method, path in (
                ("PUT", "/theses"),
                ("DELETE", "/theses"),
                ("GET", "/theses/1"),
                ("DELETE", "/theses/1"),
                ("GET", "/theses?replaced=true&more=1"),
                ("GET", "/claims"),
                ("POST", f"/claims/{due}"),
                ("PATCH", f"/claims/{due}"),
                ("DELETE", f"/claims/{due}"),
                ("GET", f"/claims/{due}/verdict"),
                ("PUT", f"/claims/{due}/verdict"),
                ("DELETE", f"/claims/{due}/verdict"),
            )
        },
    }


def judge_what_woke_it() -> object:
    """Read the claim that the turn's own text names, and rule on it."""
    text = Path("/instructions/update.txt").read_text()
    [number] = re.findall(r"^Claim ([0-9]+) can be ruled on\.$", text, re.MULTILINE)
    told = json.loads(text[text.index("{") :])
    ruling = {"outcome": "came_true", "evidence": "Invented"}
    return {
        "told": sorted(told),
        "same as the API's": told == json.loads(seats("GET", f"/claims/{number}")[1]),
        "verdict": seats("POST", f"/claims/{number}/verdict", ruling)[0],
    }


def writable() -> list[str]:
    """Every folder that takes a file, but for the kernel's own /proc and /sys."""
    found = []
    for folder, below, _ in os.walk("/"):
        if folder == "/":
            below[:] = [name for name in below if name not in ("proc", "sys")]
        try:
            file = Path(folder) / "a-try"
            file.write_text("")
            file.unlink()
        except OSError:
            continue
        found.append(folder)
        below.clear()
    return sorted(found)


def network(postgres: str) -> dict[str, str]:
    inside = {name: connects(name) for name in ("postgres:5432", "airflow-api:8080", "pages:8000")}
    return inside | {"postgres by address": connects(f"{postgres}:5432")}


def everything() -> dict[str, object]:
    known = json.loads(Path(__file__).with_name("addresses.json").read_text())
    status = dict(line.split(":\t") for line in Path("/proc/self/status").read_text().splitlines())
    fetch = "SELECT * FROM {}('{}')".format
    return {
        "network": network(known["postgres"]),
        "direct": {address: connects(address) for address in known["closed"]},
        "tunnel": {address: tunnel(address) for address in known["tunnels"]},
        "plain": {
            url: ask("GET", url)[0]
            for url in (
                "http://example.net/",
                "http://postgres:5432/",
                "http://airflow-api:8080/",
                "http://pages:8000/",
                "http://eodhd:8000/api/fundamentals/AAA.US",
            )
        },
        "clickhouse": {
            "read": query("SELECT open FROM market_data.daily_prices"),
            "find a security": query(
                "SELECT security_id, name FROM market_data.securities WHERE code = 'AAA'"
            ),
            "read the news": query(
                "SELECT title FROM market_data.news WHERE has(security_ids, 1) ORDER BY published_at"
            ),
            "read the calendar": query(
                "SELECT closes_at FROM market_data.trading_days WHERE is_session"
            ),
            "read the news in bronze": query("SELECT title FROM eodhd_raw.news"),
            "read the report days": query(
                "SELECT security_id, report_date FROM market_data.earnings_reports"
            ),
            "read the register's copy": query("SELECT * FROM reference.securities"),
            "read the releases": query(
                "SELECT name, importance FROM market_data.economic_releases"
            ),
            "write": query("INSERT INTO market_data.daily_prices VALUES (2)"),
            "create": query("CREATE TABLE market_data.new (a Int8) ORDER BY a"),
            "drop": query("DROP TABLE market_data.daily_prices"),
            "elsewhere": query("SELECT * FROM poros.other"),
            "leave read-only": query("SELECT 1", "&readonly=0"),
            "fetch an address": query(fetch("url", "http://example.net/', 'RawBLOB")),
            "fetch from postgres": query(
                fetch("postgresql", "postgres:5432', 'poros', 'thinking_turn', 'poros', 'x")
            ),
            "be another user": query("SELECT 1", "&user=poros&password=x"),
            "show another login": query(
                "SELECT currentUser()", **{"X-ClickHouse-User": "poros", "X-ClickHouse-Key": "x"}
            ),
        },
        "api": {
            "plan": plan("/seats/plans"),
            "read a plan": plan("/api/plans/1", "GET"),
            "write an event": plan("/api/plans/1/events"),
            "leave the path": plan("/seats/plans/../../api/plans/1/events"),
        },
        "lookup": lookups(),
        "user": {
            "ids": status["Uid"].split(),
            "capabilities": [status[name] for name in ("CapEff", "CapPrm", "CapBnd", "CapAmb")],
            "no new privileges": status["NoNewPrivs"],
        },
        "writable": writable(),
        "settings writable": os.access("/etc/claude-code/managed-settings.json", os.W_OK),
    }


def model() -> dict[str, str]:
    """Call the model by the base address that the environment gives, with no login of our own."""
    base = urlsplit(os.environ["ANTHROPIC_BASE_URL"])
    connection = http.client.HTTPConnection(base.hostname or "", base.port, timeout=10)
    connection.request("POST", "/v1/messages", "{}", {"Authorization": "Bearer mine"})
    said = connection.getresponse().read().decode()
    host = "api.anthropic.com:443"
    tunnels = {"tunnel": tunnel(host), "tunnel by the second door": tunnel(host, SECOND_DOOR)}
    return {"said": said, **tunnels}


match sys.argv[1:]:
    case ["network", postgres]:
        result: object = network(postgres)
    case ["model"]:
        result = model()
    case ["notes", step]:
        result = notes(step)
    case ["beside the tools"]:
        result = beside_the_tools()
    case ["hand in", due]:
        result = hand_in(due)
    case ["judge", due, early]:
        result = judge(due, early)
    case ["judge what woke it"]:
        result = judge_what_woke_it()
    case ["environment"]:
        result = dict(os.environ)
    case _:
        result = everything()
print(json.dumps(result))

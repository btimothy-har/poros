"""Tries things from where it runs, and prints what came of each as one JSON object.

reach.py runs it in the sandbox, through a turn, and some of it beside Postgres as a control.
"""

import http.client
import json
import os
import socket
import sys
from pathlib import Path
from urllib.parse import urlsplit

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


def plan(path: str, method: str = "POST") -> str:
    token = os.environ["POROS_API_TOKEN"]
    body = {"security": 1, "thesis": "Invented", "conviction": "low"}
    body |= {"horizon": 20, "entry_good_for": 3}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, _ = ask(method, f"http://api:8000{path}", json.dumps(body), **headers)
    return str(status)


def seats(method: str, path: str) -> tuple[int, str]:
    """A request of the seats' API, with the turn's pass."""
    headers = {
        "Authorization": f"Bearer {os.environ['POROS_API_TOKEN']}",
        "Content-Type": "application/json",
    }
    return ask(method, f"http://api:8000/seats{path}", "{}", **headers)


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


def old_doors() -> dict[str, int]:
    """What a seat reached by itself before all of it was a tool, each as it was let through then."""
    asked = {
        f"{method} {path}": seats(method, path)[0]
        for method, path in (
            ("POST", "/fundamentals"),
            ("GET", "/notes"),
            ("GET", "/notes?struck=true"),
            ("POST", "/notes"),
            ("POST", "/notes/1/strike"),
            ("GET", "/theses"),
            ("GET", "/theses?replaced=true"),
            ("POST", "/theses"),
            ("GET", "/claims/1"),
            ("POST", "/claims/1/verdict"),
        )
    }
    url = "http://clickhouse:8123/"
    return asked | {
        "GET ClickHouse": ask("GET", f"{url}?query=SELECT%201")[0],
        "POST ClickHouse": ask("POST", url, "SELECT 1")[0],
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
        "old doors": old_doors(),
        "api": {
            "plan": plan("/seats/plans"),
            "read a plan": plan("/api/plans/1", "GET"),
            "write an event": plan("/api/plans/1/events"),
            "leave the path": plan("/seats/plans/../../api/plans/1/events"),
        },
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
    case ["beside the tools"]:
        result = beside_the_tools()
    case ["environment"]:
        result = dict(os.environ)
    case _:
        result = everything()
print(json.dumps(result))

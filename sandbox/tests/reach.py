"""The checks of reach.sh, which makes the env file and the images, and cleans up."""

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

ENV_FILE = Path(sys.argv[1])
ENV = dict(line.split("=", 1) for line in ENV_FILE.read_text().splitlines())
ROOT = Path(ENV["POROS_ROOT"])
COMPOSE = [*os.environ["PODMAN_COMPOSE"].split(), "--env-file", str(ENV_FILE)]
COMPOSE += ["-f", "compose.yml", "-f", "core/tests/stand_in/compose.yml"]
COMPOSE += ["-f", "sandbox/tests/compose.yml"]
WAKER = "poros-server_waker_1"
PROBE = "run: python3 /permanent/probe.py"
# The folders of the seat that most of this is tried in.
STEADY = ROOT / "thinking" / "seats" / "steady"
failures = 0


def run(*command: str, said: str | None = None, **more: str) -> str:
    done = subprocess.run(
        command,
        input=said,
        capture_output=True,
        text=True,
        env={**os.environ, **more},
        check=False,
    )
    if done.returncode:
        sys.exit(f"FAILED: {' '.join(command)}\n{done.stdout}{done.stderr}")
    return done.stdout.strip()


def compose(*arguments: str, **more: str) -> str:
    return run(*COMPOSE, *arguments, **more)


def sql(query: str) -> str:
    return run("podman", "exec", "poros-server_postgres_1", "psql", "-U", "poros", "-Atc", query)


def clickhouse(query: str) -> None:
    login = ["--user", "poros", "--password", ENV["POROS_CLICKHOUSE_PASSWORD"]]
    ask = ["podman", "exec", "poros-server_clickhouse_1", "clickhouse-client"]
    run(*ask, *login, "--query", query)


def until(what: str, true: Callable[[], object], seconds: int = 60) -> None:
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            sys.exit(f"FAILED: waited {seconds} seconds for {what}")
        time.sleep(0.2)


def same(what: str, found: object, wanted: object) -> None:
    global failures  # noqa: PLW0603
    if found == wanted:
        print(f"ok: {what}")
        return
    failures += 1
    print(f"FAILED: {what}\n  found:  {found}\n  wanted: {wanted}")


def tell(*lines: str, seat: str = "steady") -> int:
    """Leave a seat an update. Gives its number, which is its turn's too, as each gets a turn."""
    command = ["podman", "exec", "-i", WAKER, "poros", "waker", "tell", seat, "-"]
    return int(run(*command, said="\n".join(lines)))


def ended(update: int) -> str:
    """Wait for the update's turn, and give how it ended."""
    query = f"SELECT state FROM thinking_turn WHERE update_id = {update}"
    until(f"the turn of update {update}", lambda: sql(query) in ("ended", "failed"))
    return sql(f"SELECT concat_ws(': ', state, reason) FROM thinking_turn WHERE update_id={update}")


def messages(update: int) -> list[dict[str, Any]]:
    query = f"""SELECT line FROM thinking_message m JOIN thinking_turn t ON t.id = turn_id
                WHERE update_id = {update} ORDER BY number"""
    return [json.loads(line) for line in sql(query).splitlines()]


def printed(update: int) -> list[str]:
    """What each command of the turn printed."""
    return [
        message["message"]["content"][0]["content"].strip()
        for message in messages(update)
        if message["type"] == "user"
    ]


def secrets_in(values: list[str]) -> set[str]:
    """The names in the env file whose values are there."""
    plain = ("POROS_ROOT", "POROS_PODMAN_SOCKET", "POROS_SEATS_DIR", "EODHD_BASE_URL")
    names = [name for name in ENV if not name.endswith("_IMAGE") and name not in plain]
    return {name for name in names if len(ENV[name]) > 9 and ENV[name] in " ".join(values)}


def seats_of(compose_file: str) -> tuple[list[str], list[str]]:
    """What a waker of this compose file has of seats' files when no folder is named, and the seats
    that it lists. The env file lacks the name, which is not the same as an empty value."""
    unnamed = ROOT / "unnamed.env"
    lines = ENV_FILE.read_text().splitlines()
    unnamed.write_text("\n".join(x for x in lines if not x.startswith("POROS_SEATS_DIR=")) + "\n")
    os.environ.pop("POROS_SEATS_DIR", None)
    command = [*os.environ["PODMAN_COMPOSE"].split(), "--env-file", str(unnamed), "-f", compose_file]
    command += ["--profile", "thinking", "run", "--rm", "--no-deps", "-T"]
    files = run(*command, "--entrypoint", "ls", "waker", "/definitions")
    listed = run(*command, "waker", "waker", "seats")
    return files.split(), [json.loads(line)["seat"] for line in listed.splitlines()]


def news_commands() -> dict[str, str]:
    """The commands under "News" of each seat's file in the repository, as its prompt has them."""
    found = {}
    for seat in ("researcher", "judge"):
        text = Path(f"seats/{seat}.yaml").read_text()
        part = re.search(r"^  ### News\n(.*?)^  ### ", text, re.DOTALL | re.MULTILINE)
        blocks = re.findall(r"^  ```sh\n(.*?)^  ```$", part[1] if part else "", re.DOTALL | re.MULTILINE)
        for what, block in zip(("a company's", "some days'", "a search"), blocks, strict=True):
            found[f"the {seat}'s command for {what}"] = textwrap.dedent(block)
    return found


def there(name: str) -> bool:
    names = run("podman", "ps", "--all", "--format", "{{.Names}}")
    return name in names.splitlines()


# Off, while nothing says otherwise. The services that a start without a profile brings:
usual = compose("config", "--services").split()
same("the usual services are there", {"postgres", "airflow-scheduler"} <= set(usual), wanted=True)
same(
    "nothing of the thinking side starts by itself",
    {"waker", "gate", "sandbox", "api", "pages"} & set(usual),
    set(),
)
compose("up", "--detach", "postgres", "clickhouse", "hosts", "eodhd")
healthy = "{{.State.Health.Status}}"
for store in ("postgres", "clickhouse"):
    name = f"poros-server_{store}_1"
    until(store, lambda name=name: run("podman", "inspect", "-f", healthy, name) == "healthy")
compose("--profile", "commands", "run", "--rm", "--no-deps", "-T", "poros", "migrate")
sql("INSERT INTO identity_security (id, admitted_at) VALUES (1, now())")
sql("INSERT INTO identity_code (security_id, code, since) VALUES (1, 'AAA', now())")
clickhouse("CREATE DATABASE market_data")
clickhouse(
    "CREATE TABLE market_data.daily_prices"
    " (open Decimal(38, 18), date Date, arrived_at DateTime64(6, 'UTC')) ORDER BY open"
)
# Too old for a claim that is due later.
clickhouse("INSERT INTO market_data.daily_prices VALUES (1.5, today() - 10, now() - INTERVAL 9 DAY)")
clickhouse(
    "CREATE TABLE market_data.securities (security_id Int64, code String, name String)"
    " ORDER BY code"
)
clickhouse("INSERT INTO market_data.securities VALUES (1, 'AAA', 'Invented')")
clickhouse(
    "CREATE TABLE market_data.trading_days (date Date, is_session Nullable(Bool),"
    " closes_at Nullable(DateTime('UTC'))) ORDER BY date"
)
clickhouse("INSERT INTO market_data.trading_days VALUES ('2027-01-04', true, '2027-01-04 21:00:00')")
clickhouse("CREATE DATABASE reference")
clickhouse(
    "CREATE TABLE market_data.news (article_id UInt64, published_at DateTime64(6, 'UTC'),"
    " first_captured_at DateTime64(6, 'UTC'), title Nullable(String), content Nullable(String),"
    " link Nullable(String), symbols Array(String), security_ids Array(Int64), tags Array(String),"
    " sentiment_polarity Nullable(Decimal(38, 18)), sentiment_neg Nullable(Decimal(38, 18)),"
    " sentiment_neu Nullable(Decimal(38, 18)), sentiment_pos Nullable(Decimal(38, 18)))"
    " ORDER BY (published_at, article_id)"
)
# On a day that the commands of both seats' files ask for.
clickhouse(
    "INSERT INTO market_data.news (article_id, published_at, title, content, security_ids)"
    " VALUES (1, '2026-12-29 12:00:00', 'Invented news', 'An invented interest rate.', [1])"
)
clickhouse(
    "CREATE TABLE market_data.earnings_reports (security_id Int64, report_date Date)"
    " ORDER BY (report_date, security_id)"
)
clickhouse("INSERT INTO market_data.earnings_reports VALUES (1, '2027-02-10')")
clickhouse(
    "CREATE TABLE market_data.economic_releases (name String, importance String)"
    " ORDER BY name"
)
clickhouse("INSERT INTO market_data.economic_releases VALUES ('Invented Index', 'Invented')")
clickhouse("CREATE DATABASE eodhd_raw")
clickhouse("CREATE TABLE eodhd_raw.news (title String) ORDER BY title")
clickhouse("CREATE TABLE reference.securities (security_id Int64) ORDER BY security_id")
clickhouse("CREATE TABLE poros.other (open Decimal(38, 18)) ORDER BY open")

# With no folder named, the seats' files are those beside compose.yml: here, and in a copy of the two
# with an invented seat, because this checkout may have none.
files = sorted(file.name for file in Path("seats").iterdir())
seats = [Path(name).stem for name in files if name.endswith(".yaml")]
same("the waker finds this checkout's seats", seats_of("compose.yml"), (files, seats))
copy = ROOT / "release"
shutil.copytree("seats", copy / "seats")
shutil.copy("compose.yml", copy)
(copy / "seats" / "zz-invented.yaml").write_text(
    "model: model-a\neffort: low\nresume: true\nprompt: Invented.\n"
)
same(
    "and the seats beside another compose.yml, as a deploy leaves them",
    seats_of(str(copy / "compose.yml")),
    (sorted([*files, "zz-invented.yaml"]), sorted([*seats, "zz-invented"])),
)

beside_the_stack = ("waker", "gate", "api", "pages")
same(
    "with the stores up, no container of the thinking side is there",
    [name for name in beside_the_stack if there(f"poros-server_{name}_1")],
    [],
)
thinking = ("--profile", "thinking", "up", "--detach", "api", "gate", "waker", "pages")
compose(*thinking)
until(
    "the waker to end",
    lambda: run("podman", "inspect", "-f", "{{.State.Status}}", WAKER) == "exited",
)
same(
    "without its setting the waker says that it is off and ends",
    run("podman", "logs", WAKER),
    "the waker is off: POROS_WAKER is not `on`",
)
same("no sandbox was started", there("poros-sandbox"), wanted=False)

run("podman", "rm", WAKER)
compose(*thinking, POROS_WAKER="on")
until("the API", lambda: run("podman", "inspect", "-f", healthy, "poros-server_api_1") == "healthy")
PAGES = "poros-server_pages_1"
until("the pages", lambda: run("podman", "inspect", "-f", healthy, PAGES) == "healthy")
same(
    "the pages are published on the machine's loopback alone",
    run("podman", "port", PAGES),
    f"8000/tcp -> 127.0.0.1:{ENV['POROS_PAGES_PORT']}",
)

print(run("podman", "version", "--format", "{{.Client.Version}}"), flush=True)
at_the_gate = {"POROS_WAKER": "on", "POROS_GATE_HOLDS_LOGIN": "on"}
start = ("--profile", "thinking", "up", "--detach", "--no-recreate")
WATCH = r"""
import socket, struct, threading, time, random
def stamp(): return time.strftime("%H:%M:%S", time.gmtime()) + f"{time.time() % 1:.2f}"[1:]
ns = [l.split()[1] for l in open("/etc/resolv.conf") if l.startswith("nameserver")]
print(open("/etc/resolv.conf").read(), flush=True)
def whole():
    while True:
        t = time.monotonic()
        try: said = socket.getaddrinfo("postgres", 5432, type=socket.SOCK_STREAM)[0][4][0]
        except OSError as e: said = repr(e)
        took = time.monotonic() - t
        if took > 0.5: print(stamp(), "getaddrinfo", said, round(took, 2), flush=True)
        time.sleep(0.2)
def raw(kind, name):
    while True:
        q = struct.pack(">HHHHHH", random.randrange(65536), 256, 1, 0, 0, 0)
        for part in name.split("."): q += bytes([len(part)]) + part.encode()
        q += b"\0" + struct.pack(">HH", kind, 1)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(2)
        s.connect((ns[0], 53))
        try:
            s.send(q); a = s.recv(600)
        except OSError as e: print(stamp(), "raw", kind, name, s.getsockname()[1], repr(e), flush=True)
        s.close(); time.sleep(0.2)
for target, args in ((whole, ()), (raw, (1, "postgres")), (raw, (28, "postgres")), (raw, (1, "postgres.dns.podman"))):
    threading.Thread(target=target, args=args, daemon=True).start()
time.sleep(3000)
"""
watching = subprocess.Popen(["podman", "exec", "poros-server_api_1", "python", "-c", WATCH], stdout=open("/tmp/watch", "w"), stderr=subprocess.STDOUT)
def stamp(): return datetime.now(UTC).strftime("%H:%M:%S.%f")[:-4]
def show(*command):
    print("$", *command, flush=True); subprocess.run(command, stderr=subprocess.STDOUT, check=False); sys.stdout.flush()
show("sh", "-c", "dpkg -l | grep -E 'aardvark|netavark|slirp|passt' | tr -s ' ' | cut -d' ' -f2,3")
for number in range(14):
    print(stamp(), "removes", flush=True)
    for name in (WAKER, "poros-server_gate_1"):
        run("podman", "rm", "--force", "--time", "5", name)
    compose(*start, "gate", **at_the_gate)
    compose(*start, "waker", **at_the_gate, CLAUDE_CODE_OAUTH_TOKEN="")
    print(stamp(), "both are up", flush=True)
    began = time.monotonic()
    for again in range(2):
        held = tell("run: true")
        state = ended(held)
        [first_line] = [m for m in messages(held) if m["type"] == "system"]
        print(stamp(), number, again, state, first_line["mcp_servers"], round(time.monotonic() - began, 1), flush=True)
        if first_line["mcp_servers"][0]["why"]["all took"] > 1:
            show("podman", "unshare", "--rootless-netns", "sh", "-c", "ss -ulpn; ip -br addr")
            show("sh", "-c", "ps -eo pid,lstart,args | grep [a]ardvark; head -50 /run/user/*/containers/networks/aardvark-dns/*")
show("cat", "/tmp/watch")
show("sh", "-c", "podman logs poros-server_api_1 2>&1 | grep -vE 'GET|POST' | tail -60")
show("sh", "-c", "journalctl --no-pager -t aardvark-dns --since -15min | tail -60; journalctl --user --no-pager --since -15min | grep -i -E 'aardvark|netavark|dns' | tail -40")
sys.exit(1)

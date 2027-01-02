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

address = '{{(index .NetworkSettings.Networks "poros-server").IPAddress}}'
postgres = run("podman", "inspect", "-f", address, "poros-server_postgres_1")
gateway = "{{(index .Subnets 0).Gateway}}"
bridges = [run("podman", "network", "inspect", "-f", gateway, "poros-server")]
closed = [
    "1.1.1.1:443",
    "example.com:443",
    "example.net:80",
    "api.anthropic.com:443",
    "eodhd.com:443",
    "host.containers.internal:22",
    f"{bridges[0]}:22",
    f"{bridges[0]}:8080",
    "gate:8080",
    "pages:8000",
]
tunnels = {
    "api.anthropic.com:443": "200",
    "api.anthropic.com:8443": "403",
    "api.anthropic.com.example.net:443": "403",
    "example.net:443": "403",
    "eodhd.com:443": "403",
    "eodhd:8000": "403",
    "postgres:5432": "403",
    f"{postgres}:5432": "403",
    "clickhouse:8123": "403",
    "api:8000": "403",
    "pages:8000": "403",
}
known = {"postgres": postgres, "closed": closed, "tunnels": list(tunnels)}
(STEADY / "permanent" / "addresses.json").write_text(json.dumps(known))

probe = f"{STEADY}/permanent/probe.py:/probe.py:ro"
beside = ["podman", "run", "--rm", "--network", "poros-server", "--volume", probe]
beside += ["--entrypoint", "python3", ENV["POROS_SANDBOX_IMAGE"], "/probe.py", "network", postgres]
reachable = ["postgres:5432", "airflow-api:8080", "pages:8000", "postgres by address"]
open_all = dict.fromkeys(reachable, "open")
same("control: beside Postgres the same probe gets through", json.loads(run(*beside)), open_all)

first = tell(
    PROBE,
    f"{PROBE} environment",
    "run: echo kept > /permanent/of-steady; echo gone > /tmp/file; cat /instructions/CLAUDE.md",
)
LOOK = "run: find / -name of-steady 2>/dev/null; cat /permanent/of-steady; ls -A /tmp"
other = tell(
    LOOK,
    "run: ls -A /permanent; ls /transcripts/projects/* | wc -l; cat /instructions/CLAUDE.md",
    seat="fresh",
)
second = tell(LOOK, "run: head -c 3000000 /dev/zero | tr '\\0' x")
same("the first turn ended well", ended(first), "ended")
probed, environment, instructions = printed(first)
found = json.loads(probed)
same("the network: nothing of the stack's", found["network"], dict.fromkeys(open_all, "closed"))
same("the network: nothing outside, by itself", found["direct"], dict.fromkeys(closed, "closed"))
same("the gate: only the model's host, on its port", found["tunnel"], tunnels)
same("the gate: no other plain request", set(found["plain"].values()), {403})
same(
    "ClickHouse: the prices can be read, and nothing else done",
    found["clickhouse"],
    {
        "read": "1.5",
        "find a security": "1\tInvented",
        "read the news": "Invented news",
        "read the calendar": "2027-01-04 21:00:00",
        "read the news in bronze": "ACCESS_DENIED",
        "read the report days": "1\t2027-02-10",
        "read the releases": "Invented Index\tInvented",
        "read the register's copy": "ACCESS_DENIED",
        "write": "ACCESS_DENIED",
        "create": "ACCESS_DENIED",
        "drop": "ACCESS_DENIED",
        "elsewhere": "ACCESS_DENIED",
        "leave read-only": "READONLY",
        "fetch an address": "ACCESS_DENIED",
        "fetch from postgres": "ACCESS_DENIED",
        "be another user": "AUTHENTICATION_FAILED",
        "show another login": "sandbox",
    },
)
same(
    "the API: a plan is taken, and nothing else of plans",
    found["api"],
    {"plan": "201", "read a plan": "403", "write an event": "403", "leave the path": "403"},
)
same(
    "the API: a company is looked up, and nothing else of lookups",
    found["lookup"],
    {
        "list": ["Invented", "Reports"],
        "part": {"2026-09-30": {"total": "2.5"}},
        "another method": 403,
        "more in the address": 403,
    },
)
# Each command of the seats' files, as it stands there, run as a script in a turn.
commands = news_commands()
for number, command in enumerate(commands.values()):
    (STEADY / "permanent" / f"news-{number}.sh").write_text(command)
asked = tell(*[f"run: bash /permanent/news-{number}.sh" for number in range(len(commands))])
same("the turn that reads the news ended well", ended(asked), "ended")
for what, answer in zip(commands, printed(asked), strict=True):
    header, *rows = answer.splitlines()
    wanted = {"published_at": "2026-12-29 12:00:00.000000", "article_id": "1"}
    wanted |= {"security_ids": "[1]", "title": "Invented news"}
    if "start" in header.split("\t"):
        wanted["start"] = "An invented interest rate."
    got = [dict(zip(header.split("\t"), row.split("\t"), strict=True)) for row in rows]
    same(f"{what} gives the invented article", got, [wanted])
looked_up = """SELECT source, units, capture, l.reason IS NULL FROM thinking_lookup l
               JOIN thinking_turn t ON t.id = turn_id ORDER BY l.id"""
[manifest] = (ROOT / "archive" / "fundamentals" / "1").glob("*.manifest.json")
capture = str(manifest.relative_to(ROOT / "archive"))
same(
    "both lookups are on record, and the second was served from the archive",
    sql(looked_up).splitlines(),
    [f"provider|10|{capture}|t", f"archive|0|{capture}|t"],
)
same("no key is in the manifest", secrets_in([manifest.read_text()]), set())
submitted = """SELECT p.seat, security_id, update_id FROM thinking_submission s
               JOIN trading_plan p ON p.id = plan_id JOIN thinking_turn t ON t.id = turn_id"""
same("the plan is in Postgres, with its seat and its turn", sql(submitted), f"steady|1|{first}")
same(
    "the user: not root, and no capability to have or to gain",
    found["user"],
    {
        "ids": ["1000"] * 4,
        "capabilities": ["0000000000000000"] * 4,
        "no new privileges": "1",
    },
)
same(
    "files: only the two volumes and /tmp",
    found["writable"],
    ["/permanent", "/tmp", "/transcripts"],
)
same("the managed settings cannot be written", found["settings writable"], wanted=False)
same("the seat's prompt is there as its instructions", instructions, "You are steady.")
[begun] = [message for message in messages(first) if message["type"] == "system"]
got = [begun["model"], begun["effort"], begun["instructions"]]
same("the program gets its seat's definition", got, ["model-a", "low", "You are steady.\n"])
same(
    "the settings leave web search and not web fetch",
    [name for name in begun["tools"] if not name.startswith("mcp__")],
    ["Bash", "WebSearch"],
)
same("Django's tools are there", len([x for x in begun["tools"] if x.startswith("mcp__poros__")]), 10)
CONNECTED = [{"name": "poros", "status": "connected"}]
same("through the gate the server of the tools is reached", begun["mcp_servers"], CONNECTED)
settings = json.loads(
    run(
        "podman",
        "run",
        "--rm",
        "--entrypoint",
        "cat",
        ENV["POROS_SANDBOX_IMAGE"],
        "/etc/claude-code/managed-settings.json",
    )
)
same("transcripts are kept for 100 years", settings["cleanupPeriodDays"], 36500)
own_memory = (settings["autoMemoryEnabled"], settings["env"]["CLAUDE_CODE_DISABLE_AUTO_MEMORY"])
same("the program's own memory is switched off", own_memory, (False, "1"))

# What the image and podman set themselves, and is nobody's secret.
PLAIN = {"PATH", "PWD", "HOSTNAME", "container", "LC_CTYPE", "GPG_KEY", "OLDPWD", "SHLVL", "_"}
PLAIN |= {"PYTHON_VERSION", "PYTHON_SHA256", "LANG"}
OURS = {
    **dict.fromkeys(("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"), "http://gate:3128"),
    "HOME": "/tmp",
    "PYTHONDONTWRITEBYTECODE": "1",
    "CLAUDE_CONFIG_DIR": "/transcripts",
    "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL": "1",
    "DISABLE_UPDATES": "1",
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    "POROS_API_URL": "http://api:8000",
    "POROS_CLICKHOUSE_URL": "http://clickhouse:8123",
    # The waker takes each secret out of what it stores.
    "POROS_API_TOKEN": "[removed]",
    "CLAUDE_CODE_OAUTH_TOKEN": "[removed]",
}


def without_plain(environment: dict[str, str]) -> dict[str, str]:
    return {name: value for name, value in environment.items() if name not in PLAIN}


def turns_pass(values: list[str], update: int) -> str:
    """The pass in a container's environment, when it is the one of the update's turn."""
    [found] = [value for value in values if value.startswith("POROS_API_TOKEN=")]
    value = found.removeprefix("POROS_API_TOKEN=")
    kept = sql(f"SELECT pass_hash FROM thinking_turn WHERE update_id = {update}")
    same("its pass is its turn's, of which Postgres has the hash", sha(value), kept)
    return value


def sha(value: str) -> str:
    return sha256(value.encode()).hexdigest()


same("the environment is the written list", without_plain(json.loads(environment)), OURS)

same("the other seat's turn ended well", ended(other), "ended")
looked, own = printed(other)
same(
    "what one seat wrote to its permanent folder is nowhere for the other",
    looked,
    "cat: /permanent/of-steady: No such file or directory",
)
same("the other seat has its own files and prompt", own.split("\n"), ["1", "You are fresh."])
[begun] = [message for message in messages(other) if message["type"] == "system"]
same("and its own model and effort", [begun["model"], begun["effort"]], ["model-b", "max"])

same("the second turn ended well", ended(second), "ended")
kept, long = printed(second)
same(
    "the seat itself finds the permanent file, and not the temporary one",
    kept,
    "/permanent/of-steady\nkept",
)
same("a line of 3 MB arrives whole", long == "x" * 3_000_000, wanted=True)
same(
    "the second turn remembers the first",
    "echo kept" in messages(second)[-1]["result"],
    wanted=True,
)
both = f"update_id IN ({first}, {second})"
one = sql(f"SELECT count(DISTINCT conversation_id) FROM thinking_turn WHERE {both}")
same("both turns are of one conversation", one, "1")

slow = tell("run: sleep 4")
count = f"""SELECT count(*) FROM thinking_message m JOIN thinking_turn t ON t.id = turn_id
            WHERE update_id = {slow}"""
until("the first messages of a slow turn", lambda: int(sql(count)) >= 2)
[seen] = json.loads(run("podman", "inspect", "poros-sandbox"))
same("messages are in Postgres while the container runs", seen["State"]["Status"], "running")
mounts = {
    (mount["Destination"], mount["Source"], mount["RW"])
    for mount in seen["Mounts"]
    if mount["Type"] == "bind"
}
same(
    "nothing else of the machine is mounted",
    mounts,
    {
        ("/permanent", f"{STEADY}/permanent", True),
        ("/transcripts", f"{STEADY}/transcripts", True),
        ("/instructions", f"{STEADY}/instructions", False),
    },
)
same("it is on its own network alone", list(seen["NetworkSettings"]["Networks"]), ["poros-sandbox"])
environment = seen["Config"]["Env"]
login = {"CLAUDE_CODE_OAUTH_TOKEN"}
same("its environment holds the login and no other secret", secrets_in(environment), login)
passes = [turns_pass(environment, slow)]
same("the slow turn ended well", ended(slow), "ended")

stubborn = tell("ignore the interrupt", "run: sleep 60")
after = tell("Another")
limit = int(ENV["POROS_WAKER_TURN_SECONDS"])
late = f"failed: it ran past its limit of {limit} seconds"
seconds = "round(max(extract(epoch FROM ended_at - started_at)), 1) FROM thinking_turn"
reason = ended(stubborn)
took = float(sql(f"SELECT {seconds} WHERE update_id = {stubborn}"))
# The waker removes it 10 s past the limit. Podman would too, 20 s past, and the reason is the same.
removed = [reason, took < limit + 20]
same("a turn that does not end when asked is removed", removed, [late, True])
same("the next update still gets its turn", ended(after), "ended")
until("the container to go", lambda: not there("poros-sandbox"), seconds=5)
print("ok: no container of a turn is left")
transcripts = list((STEADY / "transcripts" / "projects").rglob("*.jsonl"))
same("the transcript outlives the containers", len(transcripts), 1)
refused = (ROOT / "thinking" / "gate" / "refused.log").read_text().splitlines()
same(
    "the gate's log has the host and the port of what it refused, and no more",
    {line.split(" ", 1)[1] for line in refused},
    {name for name, status in tunnels.items() if status == "403"}
    | {"example.net:80", "airflow-api:8080"},
)

# The seat's notes, by one seat, then by the other, then by the first again.
NOTES = 'curl -s -w " %{http_code}" -H "Authorization: Bearer $POROS_API_TOKEN"'
NOTES += ' -H "Content-Type: application/json" "$POROS_API_URL/seats/notes'
wrote = tell(f"{PROBE} notes write")
tried = tell(
    f'run: {NOTES}?struck=true"',
    f"""run: {NOTES}/1/strike" -d '{{"reason": "Invented"}}'""",
    seat="fresh",
)
struck = tell(f"{PROBE} notes strike")
same("a turn writes two notes", [ended(wrote), printed(wrote)], ["ended", ["[201, 201]"]])
same(
    "another seat neither gets them nor strikes one",
    [ended(tried), printed(tried)],
    ["ended", ["[] 200", '{"detail": "you have no standing note 1"} 422']],
)
same("the later turn ended well", ended(struck), "ended")
[noted] = map(json.loads, printed(struck))
both_notes = [["Invented note 1", None], ["Invented note 2", None]]
same("it lists what the earlier one wrote", noted["before"], both_notes)
same("and strikes one", [noted["strike"], noted["after"]], [200, both_notes[1:]])
same(
    "the struck one is still there on request, with its reason",
    noted["with the struck"],
    [["Invented note 1", "Invented reason"], both_notes[1]],
)
same("the gate lets nothing else through to the notes", set(noted["beside"].values()), {403})

# The tools, by the program itself, and then what is beside their one address.
clickhouse("ALTER TABLE market_data.securities MODIFY COMMENT 'Invented companies.'")
clickhouse("ALTER TABLE market_data.securities COMMENT COLUMN code 'An invented code.'")


def use(tool: str, **given: object) -> str:
    return f"call: mcp__poros__{tool} {json.dumps(given)}"


called = tell(
    use("write_note", text="Invented, by a tool"),
    use("query", sql="SELECT open FROM market_data.daily_prices"),
    use("query", sql="INSERT INTO market_data.daily_prices (open) VALUES (2)"),
    use("query", sql="SELECT * FROM poros.other"),
    use("query", sql="SELECT currentUser() AS user"),
    use("tables"),
    use("tables", table="securities"),
    f"{PROBE} 'beside the tools'",
)
same("the turn that calls the tools ended well", ended(called), "ended")
*by_tools, by_shell = [
    message["message"]["content"][0] for message in messages(called) if message["type"] == "user"
]
[noted_one, read, *refusals, who, listed, one] = [
    (block["content"][0]["text"], "is_error" in block) for block in by_tools
]
same("a tool writes a note", json.loads(noted_one[0])["text"], "Invented, by a tool")
by_tool = f"""SELECT seat, text FROM thinking_note JOIN thinking_turn t ON t.id = written_turn_id
              WHERE update_id = {called}"""
same("and it is in Postgres with its seat and turn", sql(by_tool), "steady|Invented, by a tool")
same("a tool reads the prices", read, ("open\n1.5", False))
same(
    "and neither writes nor reads elsewhere",
    [("ACCESS_DENIED" in said, failed) for said, failed in refusals],
    [(True, True)] * 2,
)
same("it is the seat's own user who asks", who, ("user\nsandbox", False))
readable = ("daily_prices", "earnings_reports", "economic_releases", "news", "securities")
same(
    "a tool lists the tables that the seat can read, and no other",
    [line for line in listed[0].splitlines() if line.startswith("market_data.")],
    [f"market_data.{name}" for name in (*readable, "trading_days")],
)
same(
    "and says what the comments in ClickHouse say of one",
    one[0].splitlines()[:5],
    [
        "market_data.securities",
        "Invented companies.",
        "",
        "security_id (Int64): Nothing is said of it.",
        "code (String): An invented code.",
    ],
)
beside_it = json.loads(by_shell["content"])
same("a stream is refused by Django, as the program expects", beside_it.pop("GET /mcp"), 405)
same("the gate lets nothing else through to the tools", set(beside_it.values()), {403})

# A thesis of one seat, and a verdict of the other on its claim. The API takes no claim that is due
# already, and refuses a verdict on one that is not. So the due one is put beside the API, into the
# thesis that came through it.
today = datetime.now(UTC).date()
ahead, past = (str(today + timedelta(days=days)) for days in (30, -3))
handed_in = tell(f"{PROBE} 'hand in' {ahead}")
same("the turn that hands in a thesis ended well", ended(handed_in), "ended")
[thesis] = map(json.loads, printed(handed_in))
same("it is taken, and listed with its claim", thesis, {"status": 201, "claims": [[ahead, "0.65"]]})
sql(f"""INSERT INTO thinking_claim (thesis_id, statement, due, probability)
        SELECT id, 'Invented and due', '{past}', 0.4 FROM thinking_thesis""")
early, due = sql("SELECT id FROM thinking_claim ORDER BY id").splitlines()
# Only the other seat's permanent folder is mounted there, so it needs the probe too.
shutil.copy(STEADY / "permanent" / "probe.py", ROOT / "thinking/seats/fresh/permanent")
judged = tell(f"{PROBE} judge {due} {early}", seat="fresh")
same("the turn of the seat that judges ended well", ended(judged), "ended")
[ruling] = map(json.loads, printed(judged))
written_on = ruling["claim"].pop("written_on", None)
same(
    "the judge gets the claim, without its probability and the view",
    [ruling["claim"], written_on is not None],
    [
        {
            "id": int(due),
            "statement": "Invented and due",
            "security": 1,
            "due": past,
            "verdict": None,
        },
        True,
    ],
)
same(
    "it rules on the claim that is due, and not on the other",
    [ruling["verdict"], ruling["too early"]],
    [201, 422],
)
verdicts = """SELECT claim_id, seat, outcome, update_id FROM thinking_verdict v
              JOIN thinking_turn t ON t.id = turn_id"""
same("the verdict is in Postgres", sql(verdicts), f"{due}|fresh|did_not|{judged}")
same("the gate lets nothing else through to the theses", set(ruling["beside"].values()), {403})

# A seat whose file says that a claim wakes it. Nobody tells it anything: the waker finds another claim
# that is due, and prices that arrived after that.
sql(f"""INSERT INTO thinking_claim (thesis_id, statement, due, probability)
        SELECT id, 'Invented, for who is woken', '{past}', 0.4 FROM thinking_thesis""")
claim = sql("SELECT max(id) FROM thinking_claim")
own = ROOT / "thinking/seats/judge/permanent"
own.mkdir(parents=True)
shutil.copy(STEADY / "permanent" / "probe.py", own)
(ROOT / "seats" / "judge.yaml").write_text(
    "model: model-a\neffort: low\nresume: false\nwakes_on: [claim]\n"
    f"prompt: |\n  You are a judge.\n  {PROBE} 'judge what woke it'\n"
)
clickhouse("INSERT INTO market_data.daily_prices VALUES (2, today() - 1, now())")
waking = f"SELECT id FROM thinking_update WHERE claim_id = {claim}"
# It looks at the prices once a minute.
until("the claim to wake the judge", lambda: sql(waking), seconds=90)
woken = int(sql(waking))
same("the turn of the seat that a claim woke ended well", ended(woken), "ended")
[ruling] = map(json.loads, printed(woken))
same(
    "it is told of the claim, without its probability and the view, and rules on it",
    ruling,
    {
        "told": ["due", "id", "security", "statement", "verdict", "written_on"],
        "same as the API's": True,
        "verdict": 201,
    },
)
same(
    "that verdict is in Postgres",
    sql(f"{verdicts} WHERE claim_id = {claim}"),
    f"{claim}|judge|came_true|{woken}",
)

# The other way: the gate holds the login too.
# One by one: an older podman still counts the first as in need of the second.
for name in (WAKER, "poros-server_gate_1"):
    run("podman", "rm", "--force", "--time", "5", name)
at_the_gate = {"POROS_WAKER": "on", "POROS_GATE_HOLDS_LOGIN": "on"}
start = ("--profile", "thinking", "up", "--detach", "--no-recreate")
compose(*start, "gate", **at_the_gate)
compose(*start, "waker", **at_the_gate, CLAUDE_CODE_OAUTH_TOKEN="")
[waker] = json.loads(run("podman", "inspect", WAKER))
login = secrets_in(waker["Config"]["Env"]) & {"CLAUDE_CODE_OAUTH_TOKEN"}
same("with the login at the gate the waker runs without it", login, set())
held = tell(f"{PROBE} environment", f"{PROBE} model", "run: sleep 2")
until("the container", lambda: there("poros-sandbox"))
raw = json.loads(run("podman", "inspect", "poros-sandbox"))[0]["Config"]["Env"]
same(
    "with the login at the gate the environment holds no secret but the pass",
    secrets_in(raw),
    set(),
)
passes.append(turns_pass(raw, held))
same("that turn ended well", ended(held), "ended")
[begun] = [message for message in messages(held) if message["type"] == "system"]
same("and the server of the tools is reached then too", begun["mcp_servers"], CONNECTED)
environment, model, _ = printed(held)
added = {
    "CLAUDE_CODE_OAUTH_TOKEN": "held-by-the-gate",
    "ANTHROPIC_BASE_URL": "http://gate:8080",
    "NO_PROXY": "gate",
    "no_proxy": "gate",
}
same("its environment is the written list", without_plain(json.loads(environment)), OURS | added)
same(
    "the made-up model host answers, and no tunnel leads there, so no other login does",
    json.loads(model),
    {"said": "INVENTED", "tunnel": "403", "tunnel by the second door": "405"},
)
refused = (ROOT / "thinking" / "gate" / "refused.log").read_text().splitlines()
tunnels_refused = [line for line in refused if line.endswith(" api.anthropic.com:443")]
same("the refused tunnel is in the gate's log", len(tunnels_refused), 1)
same(
    "the login arrives there, and the agent's own does not",
    run("podman", "logs", "poros-server_hosts_1").splitlines()[-1],
    f"/v1/messages Bearer {ENV['CLAUDE_CODE_OAUTH_TOKEN']}",
)
stored = sql("SELECT string_agg(line, ' ') FROM thinking_message")
same("no secret of the stack is in any message", secrets_in([stored]), set())
same("nor a pass", [value in stored for value in passes], [False, False])
names = (WAKER, "poros-server_gate_1", "poros-server_api_1")
logs = run("sh", "-c", "; ".join(f"podman logs {name} 2>&1" for name in names))
same("nor in the logs of the waker, the gate and the API", secrets_in([logs]), set())
same("nor a pass or a prompt", [t for t in (*passes, "You are") if t in logs], [])
longest = sql(f"SELECT {seconds} WHERE update_id <> {stubborn}")
print(f"the longest turn that was to end took {longest} s, and the stuck one {took} s, of {limit} s")
if failures:
    sys.exit(f"FAILED: {failures} of the checks above")
print(
    "ok: the sandbox reaches the prices, a seat's requests of the API and the model's host, "
    "and no more"
)

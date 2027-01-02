# Poros

Poros is to be a fully autonomous trading and investing engine. It trades US shares on paper only. Models set the
parameters, code executes them inside limits that no model can override, and Poros says plainly whether it has an edge.
This file gives the direction, the map and the rules for whoever changes the repository, human or agent, and
`references/` has the detail.

## Direction

- **The north star is a fully autonomous trading and investing engine.** It forms its own views, and does not only trade
  inside a strategy that we set.
- **Models set, code executes.** A model gives a thesis, a conviction that code turns into a size, and the entry and exit
  parameters. A logic-driven engine follows them inside the limits. No seat states a size.
- **It is built up in three stages** ([roadmap](docs/roadmap.md#the-three-stages)): a Researcher alone, which writes
  theses and plans and trades nothing, then the engine, deferred and not dropped, then plans that drive trades. Stage 1
  is being built.
- **The honest score against SPY is what makes the results believable.** “No edge” is a valid result.
- **Only forward results count.** Backtests and replays prove mechanics, never edge.
- **Data stays thin.** Earlier attempts failed on scope creep and on too much data, so nothing is modelled until a seat
  (a decision-making role in the loop) or the scorecard needs it.
- **Brian owns Poros and decides.** Where something here seems wrong, missing or not settled, ask, and do not guess.

## Map

The top level lists the parts of Poros. So far they are `core`, the Python side, `dbt`, the models in ClickHouse, `trade`, the
engine in Rust, of which only [its joint with Django](references/joint.md) is built, `seats`, the seats' files, and the
stack that runs them on a server, `compose.yml` with `airflow`, `clickhouse` and `systemd`. `core` holds one package, `poros`, with its project files and tests. The package lands the whole
market's daily bars, splits and dividends, each day's symbol list, symbol changes, earnings calendar, economic events, exchange details and ID mapping, and the whole market's news of every calendar day. It catches up on the
sessions that are missing, follows the admitted securities through each new ID mapping, admits every plain share that is new, and then loads bars, splits and dividends into ClickHouse, all
once a day by Airflow. News, symbol changes, the earnings calendar and the economic events are loaded too, in a task of their own. One model keeps the news, one row for each article, for a seat to read, one says when each of our companies reports, and one what economic figures are released when. The exchange's calendar is loaded in a task of its own, and from it a model says which days are sessions and when they close. The same run copies the codes and the universes' members to ClickHouse, and ends with the load. Each of dbt's models there has a DAG of its own, which
starts when what it reads was loaded. The register of security IDs is filled from the landed ID mapping, and the first admission of the whole market is by hand.
Admitted means only that we know who a security is. What is priced, scored and tradable are the named universes, each with the days on which a security is a member, which a command loads from files.
A seat can look up a company's fundamentals through Django, which files each answer in landing.

| Folder | What lives there | What it may import |
| --- | --- | --- |
| `core/poros/project` | Django's settings and the `poros` command | |
| `core/poros/thinking` | A Django app: the seats' versions, the waker, which gives each seat its turns and finds out what wakes it, their messages, their notes, and their theses with the claims and the verdicts on them, the API through which a seat submits a plan, looks up a company, keeps its notes, hands in a thesis, rules on another seat's claim, the MCP server that gives it the same doors as tools, and the read-only pages on which a person reads all of it | `trading` and `warehouse` |
| `core/poros/trading` | A Django app: plans, the engine's events, and the API that the engine calls | `warehouse` |
| `core/poros/warehouse` | The other Django app. Its folders follow, highest layer first | Nothing of `trading` or `thinking` |
| `core/poros/warehouse/management` | The commands, such as `poros capture`, `poros load`, `poros identity`, `poros universe` and `poros adjusted`, `records.py`, which reports runs to Logfire, and `comparing.py`, which holds our adjusted close against the provider's | All below |
| `core/poros/warehouse/universe` | Named universes with dated members, the sector of each security, in `lists` the member files, and the daily copy of codes and members to ClickHouse | `identity` and below |
| `core/poros/warehouse/identity` | The register of security IDs: its tables, the rule that follows a FIGI, its files in the archive, and the checks before an admission | `raw` and below |
| `core/poros/warehouse/migrations`, `models.py` | Where Django looks for the app's migrations and models. Each model is defined in its own folder | |
| `core/poros/warehouse/raw` | The loaders, from landing into ClickHouse, and in `tables` the numbered SQL files that define ClickHouse's tables, but for dbt's | `capture` and below |
| `core/poros/warehouse/capture` | Requests to a provider, and landing what comes back | `providers` |
| `core/poros/warehouse/providers` | A client for each data provider | None of the above |
| `core/tests` | The tests, the fixtures that reach the stores, and a stand-in for EODHD to try the stack with | |
| `dbt` | The dbt project, with the models `market_data.daily_prices`, `market_data.securities`, `market_data.news`, `market_data.trading_days` and `market_data.price_gaps`, an environment and an image of its own, and the script that builds one model and reports it. `core/tests/test_dbt.py` tests it, because the tables it reads are `core`'s | Nothing of `poros` |
| `trade` | The engine, one Rust program, `poros-trade`, with its image. `api.json` in it is the API's description, and `build.rs` makes its types from that. `core/tests/test_engine.py` runs it against Django | Nothing of `poros` |
| `sandbox` | What the agent runs in: its image, the gate, which is its only way out, a stand-in for the agent, and the script that tries all it can reach. On trial, and off | Nothing of `poros` |
| `seats` | The seats' files, one YAML file for each seat, which a deploy brings to the server: the Researcher and the judge. `core/tests/test_seats_folder.py` reads each | Nothing of `poros` |
| `clickhouse` | The ClickHouse users of the engine and of the agent, who can only read | |
| `airflow` | Airflow's DAGs: `daily`, `backfill`, `engine`, which only somebody's start runs, and in `dags/models.py` one for each dbt model. And the script that makes its database | Nothing of `poros`: the DAGs start its image and dbt's. `core/tests/test_dags.py` tests what they pass, and holds the list of models against dbt's graph |
| `systemd` | The one unit that starts and stops the server's stack, the script that it runs, and in `tests` what proves both on a Linux machine | Nothing of `poros` |

`.github` has CI and the deploy workflow, and `.github/deploy` the scripts that workflow uses.

**How a session's prices get from the provider to a seat.** It is built as far as silver, which has
the daily prices and the list of admitted securities, and the rest is the design. The server builds silver from the version after 0.5.0 on:

```text
core/poros/warehouse/management   a command starts it
  │
core/poros/warehouse/capture      one plain request, through core/poros/warehouse/providers
  ▼
landing   files              each response as received, with a manifest, under POROS_ARCHIVE_DIR
  │ core/poros/warehouse/raw
  ▼
bronze    ClickHouse         the same, typed, nothing removed, in the database `eodhd_raw`
  │ dbt, from a universe's members and their security IDs, which core/poros/warehouse/universe copies to `reference`
  ▼
silver    ClickHouse         one clean row for each security and session, in `market_data`
  │ dbt
  ▼
gold      ClickHouse         only what a seat or the scorecard reads
```

**Where a change goes, by example:**

- **Another dataset from the provider:** one more entry in `core/poros/warehouse/capture/datasets.py`, its row in
  `references/landing.md`, and a loader in `raw`. One that only tells today's state is marked `today_only`, and one that has every calendar day `every_day`.
- **Another dataset that a seat looks up, a security at a time:** a `SecurityDataset` in the same file, its row in `references/landing.md`, and a
  request in `core/poros/thinking/api.py`, as in `references/thinking.md`. It is not in the daily list, and has no loader.
- **A raw table, or a change to one:** the next numbered SQL file in `core/poros/warehouse/raw/tables`, safe to run again,
  and `references/bronze.md`. What a merged file defines is never edited.
- **Another name for a raw table:** the name in its files, and a line in `_MOVED` beside them, which renames the table that
  is there. How a table is named is decision [49](references/decisions/049-a-database-is-named-for-what-it-holds.md).
- **A table in Postgres, or a change to one:** the model in its folder, its name in `core/poros/warehouse/models.py`, and a new
  migration from `poros makemigrations`. A migration that has been merged is never edited.
- **A dbt model:** `dbt/models`, with its tests and its description beside it, and a line in
  `airflow/dags/models.py`, which gives it a DAG, as in `references/dbt.md`.
- **Another universe, or a newer list of one:** a member file in `core/poros/warehouse/universe/lists`, with its source, as in
  `references/universe.md`. No code names a universe.
- **A change to the API that the engine calls:** `core/poros/trading/api.py`, then `make api`, then `trade` until it compiles again, as in
  `references/joint.md`.
- **Another seat, or a change of one:** its YAML file in `seats`, as in `references/thinking.md`. It is public, and reaches
  the server by a deploy. No code names a seat.
- **Something else that wakes a seat:** a word in `core/poros/thinking/seats.py`, and what it means in `wakes.py` beside it, as in `references/thinking.md`.
- **Another tool of a seat:** an entry in `core/poros/thinking/tools.py`, as in `references/thinking.md`. What a table means to a seat is the description beside its model in `dbt/models`. The gate and the image stay as they are.
- **Something more that the agent may reach:** `sandbox/gate/squid.conf`, and what `sandbox/tests/reach.py` expects, as in
  `references/thinking.md`.
- **How the server's stack starts and stops:** `systemd`, and `references/deploying.md`. A container that is started through podman's socket is named
  `poros-<something>`, or a stop leaves it behind.
- **A new setting:** `core/poros/project/settings.py`, and a line in `.env.example`. If the server needs it, also
  `compose.yml`, `server.env.example`, and the list in `airflow/dags/poros_operator.py` that a task's container gets.

## Structure

- **A program of ours is named for its job,** such as `core`, which everything else ties back to. **A folder of set-up for
  somebody else's tool is named for the tool,** such as `airflow`.
- **Tests live with their part,** in a `tests/` folder beside the package, and not beside each module.
- **Imports run one way,** in the order of the map. `make imports` checks it.
- **The EODHD client, the archive writer and the ID rules import no Django,** so they are tested without a database.
- **Django is the only program that opens Poros's Postgres database.** It defines every table once, runs every migration,
  shows them in its admin, and later serves the internal API. It stores and shows what was decided, and holds no
  trading rules.
- **Rust never opens Postgres** and never gets its password. From stage 2 it holds the trading rules, reads prices from the
  dbt models in ClickHouse with a read-only user, reads and writes state through Django's API, and has its types
  generated from that API.
- **ClickHouse never goes through Django's ORM.** Numbered SQL files define the tables of `eodhd_raw` and `reference`, and dbt defines the models.
- **Airflow has its own database and its own user** on the same Postgres server, and never opens Poros's.
  The scheduler's container does hold the address of Poros's database, password included, to hand it on. Of a
  DAG's tasks, only `observe`, `admit` and `copy` open that database, each in a container of its own that runs `poros`.

## Hard limits

These hold for every agent and every ticket. (A ticket is one unit of work. Tickets are kept in Hopper, a separate tool, not in this repository.)

1. **Paper only.** No code path sends an order to a broker, and no agent places, changes or cancels one on any account.
2. **Limits are code.** Position, sector, exposure, daily loss, drawdown and model spend are versioned config that no seat can write. An order over a limit is rejected with a reason, never trimmed silently.
3. **Long only, daily, no leverage** in v1.
4. **Secrets stay in the environment.** Request URLs, keys and response headers never reach a database, the archive or a log. The `httpx` logger stays at WARNING, because it logs URLs that contain the key.
5. **The archive is never overwritten or deleted.** A second fetch is a new capture.
6. **No real provider or model call from a test or a build agent.** Tests use a fake transport and invented rows. Real calls run on the server, or in a ticket marked “ask me first”.
7. **Exact numbers.** Prices, quantities and money are exact decimals from the first parse, in Python and in Rust, and cross the API as strings.
8. **No peeking.** Whatever a seat reads was dated, and known, at or before the moment it decides.
9. **Security IDs are never reissued.** No build empties their table.

## Working here

You need [uv](https://docs.astral.sh/uv/), make, Rust (the version in `trade/rust-toolchain.toml`), and podman with podman-compose.

```sh
uv sync --frozen --project core   # set up: install the locked dependencies into core/.venv
make stores                       # start Postgres and ClickHouse for the tests
make check                        # what CI runs: format, lint, import rule, types, Django's system check and tests
make trade                        # only the engine: its format, lints and tests
make api                          # write trade/api.json again, after a change to the API
make dbt                          # build the dbt models in ClickHouse, and test them
uv run --project core poros       # Django's command runner: `poros check`, `poros migrate`
```

1. **Read the decisions of the area first,** before you change how something behaves:
   [the index](references/decisions/README.md) lists them. One is reopened only with a new reason, in writing.
2. **Build only what the ticket names.** A new idea becomes a ticket, with no work started. Build nothing that depends on
   a question that is still open in the [roadmap](docs/roadmap.md).
3. **Test what the acceptance criteria name,** and don't pile on more.
4. **This repository is public.** API keys, limits, trading records and real EODHD data (EODHD is the market data
   provider) never enter it, in a fixture, a commit or a pull request. Limits and records live in Django's database, and
   tests use invented data. The S&P 500 member list is not secret and may be here. A page, a decision record or a pull
   request states what the owner decided in plain words, and does not quote the owner.
5. **Leave the stores running.** All working copies on a machine share them.
6. **A tag, a release and a deploy each wait for the owner's yes,** every time. A merge does none of them.
7. **Write down what you learn about the data.** Whoever learns something about the data's quality adds it to
   [references/data-quality.md](references/data-quality.md) in the same pull request, with no real value of a security.

## Where more is

| Your question | Read |
| --- | --- |
| Why is it like this, and was something else tried? | [references/decisions](references/decisions/README.md) |
| How is Poros meant to work? | [references/architecture.md](references/architecture.md) |
| What does this word mean? | [references/glossary.md](references/glossary.md) |
| How do I run or write a test, and reach a store? | [references/testing.md](references/testing.md) |
| What is in landing, and how is it read? | [references/landing.md](references/landing.md) |
| What is in bronze, and how is it loaded? | [references/bronze.md](references/bronze.md) |
| Which security does a code mean, how is an ID issued, and what does a flag want? | [references/identity.md](references/identity.md) |
| Which security is a bronze row, and is it a member, in ClickHouse? | [references/spine.md](references/spine.md) |
| What is in silver, what does each column mean, and what is checked? | [references/silver.md](references/silver.md) |
| How do I write, run or test a dbt model, and what is odd about dbt's new engine? | [references/dbt.md](references/dbt.md) |
| Who is in a universe on a day, and how is a list loaded or corrected? | [references/universe.md](references/universe.md) |
| What have we seen of the provider's data, and what is not checked? | [references/data-quality.md](references/data-quality.md) |
| What is reported to Logfire, and what alerts us? | [references/observability.md](references/observability.md) |
| How do Django and the engine talk, what is a plan, and how do I try both? | [references/joint.md](references/joint.md) |
| What is a seat's file, how does a seat get its turns, what can it reach and look up, and how do I try it? | [references/thinking.md](references/thinking.md) |
| How is a version deployed, and what is in the server's stack? | [references/deploying.md](references/deploying.md) |
| How is a version numbered and released? | [references/releasing.md](references/releasing.md) |
| What may be taken from the old repository? | [references/argus.md](references/argus.md) |
| What comes next, and what is not decided? | [docs/roadmap.md](docs/roadmap.md) |

`references/` is for agents. `docs/` is for people.

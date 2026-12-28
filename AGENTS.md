# Rules for changing Poros

These are for anyone, human or agent, who changes this repository. Poros is a paper-trading AI harness; [README.md](README.md) says what it is for. There are no commands to list yet, because there is no code.

Where something in the docs seems wrong or missing, ask Brian, the project's owner.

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

## Two sides, one repo

Poros has a data side in Python and a trading side in Rust ([design](docs/design.md#two-sides)). These rules keep them apart.

- **Django is the only program that opens Poros’s Postgres database.** It defines every table once, runs every migration, shows them in its admin, and later serves the internal API. It stores and shows what was decided, and holds no trading rules.
- **Rust never opens Postgres** and never gets its password. It reads prices from the dbt models in ClickHouse with a read-only user, reads and writes state through Django’s API, and has its types generated from that API.
- **ClickHouse never goes through Django’s ORM.** Numbered SQL files define the raw tables, and dbt defines the models.
- **Airflow** has its own database and its own user on the same Postgres server, and never opens Poros’s.

## Private parts

The repository is public. API keys, limits, the stock list, trading records and real EODHD data (EODHD is the market data provider) never enter it. Limits and records live in Django’s database, and tests use invented data.

## Working rules

- Build only what the ticket names. A new idea becomes a ticket, with no work started.
- Test what the acceptance criteria name, and don’t pile on more.
- Never put real EODHD data in a fixture or a commit.

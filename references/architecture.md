# Architecture

How Poros is meant to work. It is to be a fully autonomous trading and investing engine, built in
[three stages](../docs/roadmap.md#the-three-stages). Only five things are built: landing daily bars, splits and dividends,
and each day's symbol list, symbol changes and ID mapping ([landing](landing.md)); loading bars, splits and dividends into bronze ([bronze](bronze.md)), which the DAG `daily`
does after the capture ([deploying](deploying.md#the-dags)); the register of security IDs ([identity](identity.md)), which a command fills and `daily` keeps up to date;
the universes ([universes](universe.md)), which a command loads from files; and the first model of silver, the members' daily
prices ([silver](silver.md)), which a DAG of its own builds after the daily load, from the version after 0.5.0 on. So read the present tense as the design. The rules that
hold while building it are in [AGENTS.md](../AGENTS.md), the reasons in [the decisions](decisions/README.md), and what
is still open in the [roadmap](../docs/roadmap.md).

## The loop

Airflow's DAG `daily` runs one loop for each US trading session. The seats decide. Code sizes, checks, fills and
scores. Every step lands in an append-only event log.

1. Capture last session's bars, splits and dividends, and today's symbol list, symbol changes and ID mapping,
   follow the admitted securities through that mapping, and load into bronze every bar, split and dividend that it lacks
2. Fill the last run's approved orders at that session's open
3. Regime decides: trade, reduce or stand down
4. Position manager decides: hold, trail or close
5. Trader proposes entries, each with a stop, target, time limit and thesis
6. Code sizes each entry and approves or rejects it
7. Approved orders wait for the next open
8. Scorecard compares the book with SPY

Daily bars are the truth. When a day holds both the stop and the target, the stop counts first and the exit is marked
ambiguous (decision [28](decisions/028-daily-bars-are-the-truth.md)).

## Seats

Models set the thesis, the conviction and the entry and exit parameters, and a logic-driven engine follows them inside
the limits (decision [53](decisions/053-poros-is-to-be-an-autonomous-engine.md)).

| Seat | Returns | In stage 1 |
| --- | --- | --- |
| Regime | Trade, reduce or stand down; a risk scale from 0 to 1; a reason | Always trade at full risk |
| Trader | Entries with security ID, stop, target, time limit in bars and thesis; never a size | Seeded random, long only |
| Position manager | Hold, trail with a new stop, or close; a reason | Close at the stop, target or time limit |
| Researcher | Theses. From stage 3, a trade needs a live one | Not there yet: it comes in stage 2 |

Code sizes each entry, by the formula in decision [2](decisions/002-code-sizes-each-entry.md). A seat may
state a conviction, which the sizing code reads.

## Stage 1 scope

**In stage 1:** one universe, the S&P 500 as it stood on one day, 503 tickers (decisions
[26](decisions/026-the-v1-universe-is-a-frozen-snapshot-of-the-sp-500.md) and
[44](decisions/044-the-universe-is-a-table-of-named-universes.md)), rules in the seats (the Trader is a seeded
random one), two baselines (SPY buy-and-hold and always flat), simulated fills in USD, and 20 forward sessions run
unattended.

**Not in stage 1:** a model in a seat, any agent runtime, the Researcher, a Regime that stands down, shorting, IBKR,
intraday, fundamentals, SGD conversion, and any use of dividends, which are only captured (decision
[37](decisions/037-dividends-are-captured-from-now-on.md)).

## The warehouse

Four layers, each made from the one before (decision [21](decisions/021-the-warehouse-has-four-layers.md)). In ClickHouse each
layer has a database that is named for what it holds (decision [49](decisions/049-a-database-is-named-for-what-it-holds.md)):

| Layer | Where | Holds | Which securities |
| --- | --- | --- | --- |
| Landing | Compressed files, each with a manifest | Each response as received | The whole market |
| Bronze | ClickHouse, `eodhd_raw`, loaded from the files by Python | The same, typed, nothing removed | The whole market |
| Silver | ClickHouse, `market_data`, by dbt | One clean row for each security and session | The universe's members, and SPY |
| Gold | ClickHouse, by dbt | Only what a seat or the scorecard reads | The universe's members, and SPY |

**Silver has one table so far,** [the members' daily prices](silver.md), without SPY's. **Gold has none.**

- **Capture** is a fixed list of plain requests, one of them in pages. One that fails fails the run (decisions
  [23](decisions/023-capture-is-a-fixed-list-of-requests.md) and [40](decisions/040-who-is-who-is-captured-every-day.md)).
- **Stage 1 fetches these:** daily bars, splits and dividends for the whole market, and the trading calendar (decisions
  [24](decisions/024-raw-is-wide-and-models-are-narrow.md),
  [30](decisions/030-data-starts-around-2005-and-a-dataset-keeps-one-endpoint.md) and
  [37](decisions/037-dividends-are-captured-from-now-on.md)). Bars are wanted from about 2005 on. The history of splits
  and dividends waits until something needs it.
- **It also lands who is who, every day:** the symbol list, the symbol changes and the ID mapping, for the whole market
  (decision [40](decisions/040-who-is-who-is-captured-every-day.md)). They have no past to fetch, and stop at landing.
- **History comes through the same daily requests,** one past session at a time, by a DAG of its own, `backfill`, which is
  started by hand (decision [38](decisions/038-the-history-has-its-own-job.md)).
- **The trading calendar** comes from EODHD's exchange details.
- **A security is admitted through checks,** and gets its ID then. Being in a universe is another matter: named universes
  have members with a first and a last day, loaded from files ([universes](universe.md), decision
  [44](decisions/044-the-universe-is-a-table-of-named-universes.md)).
- **The register of security IDs** says which security a provider's code meant at a moment of capture, and follows a
  security to a new code by its FIGI ([identity](identity.md), decision
  [41](decisions/041-poros-issues-its-own-security-ids.md)).
- **SPY is the benchmark.** The scorecard and a baseline need its bars, so it is admitted as a security with an ID. It is
  in no universe, so no seat may trade it.

## Stores

| Store | Holds | If lost |
| --- | --- | --- |
| Archive files | Landing: every provider response, unchanged. The register of security IDs: every change to it | Restore from the off-site copy |
| ClickHouse | Bronze, silver and gold, and in `reference` [a copy](spine.md) of the security IDs' codes and the universe's members | Rebuild from the archive, and copy again from Postgres |
| Postgres | Security IDs, universe membership, event log, config, ledger, scorecard. Airflow's own data sits in a separate database beside it | Restore from the nightly backup. The security IDs can be rebuilt from the archive |

## Two sides

- **Data side, Python and Django, from M1:** capture, the archive, the loaders, security IDs, the dbt models, Airflow,
  and every Postgres table with its migrations.
- **Trading side, Rust, from stage 1:** one binary, `poros-trade`, holds every trading rule. Airflow starts it once per
  session. Its workspace will be in `trade/`.

Which side may open which store is in [AGENTS.md](../AGENTS.md#structure).

## Traps

- **Raw tables are keyed by the provider's code, not by `security_id`.** A code changes its security when a ticker is
  reused, and raw rows are never updated. The dbt models do the lookup.
- **That lookup goes by the moment a row was fetched, not by its session,** and a code in doubt belongs to nobody
  ([identity](identity.md#moments-of-capture)).
- **A replayed session cannot use the "known at the time" filter.** History is fetched long after its sessions, from
  early 2027, so that filter would hide all of it. How silver serves both live runs and replays is open.
- **A security holds its code from the moment it was admitted, or from an earlier one that whoever admits it gives.** Both
  are moments of capture. Rows fetched before it, whatever their session, belong to nobody.

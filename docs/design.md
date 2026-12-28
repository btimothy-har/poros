# Design

This is how Poros is meant to work. Only its empty frame is built so far, so read the present tense as the design. The rules that must hold while building it are in [AGENTS.md](../AGENTS.md), and the reasons something is fixed or still open are in [decisions.md](decisions.md).

## The loop

Airflow (a workflow scheduler) runs one DAG (its term for a graph of tasks), which runs one loop per US trading session. The *seats* are the decision-making roles. They decide; code sizes, checks, fills and scores; and every step lands in an append-only event log.

1. Capture last session’s bars and splits
2. Fill the last run’s approved orders at that session’s open
3. Regime decides: trade, reduce or stand down
4. Position manager decides: hold, trail or close
5. Trader proposes entries, each with a stop, target, time limit and thesis
6. Code sizes each entry and approves or rejects it
7. Approved orders wait for the next open
8. Scorecard compares the book with SPY (an exchange-traded fund that tracks the S&P 500)

## Stores

| Store | Holds | If lost |
| --- | --- | --- |
| Archive files | Every provider response, unchanged | Restore from the off-site copy |
| ClickHouse (an analytics database) | Raw tables that keep every version, with dbt models (SQL transformations) on top | Rebuild from the archive |
| Postgres | Captures, security IDs, event log, config, ledger, scorecard. Airflow’s own data sits in a separate database beside it | Restore from the nightly backup |

## v1 scope

**In v1:** SPY plus about 50 liquid common stocks, rules in every seat (the Trader is a seeded random one), two baselines (SPY buy-and-hold and always flat), simulated fills in USD, and 20 forward sessions run unattended.

**Not in v1:** models in any seat, any agent runtime, hypothesis tracking, a Regime that stands down, shorting, IBKR (the broker Interactive Brokers), intraday, fundamentals, dividends, SGD conversion.

## Two sides

- **Data side, Python, from M1:** capture, the archive, the loaders, security IDs, the dbt models, Airflow and Django (a Python web framework).
- **Trading side, Rust, from M2:** one binary, `poros-trade`, holds every trading rule. Airflow starts it once per session.

M1 and M2 are [milestones](roadmap.md). Which side may open which store is set out in [AGENTS.md](../AGENTS.md#two-sides-one-repo).

## Python layout

One package, `poros`. `poros.project` holds the Django settings, and `poros.warehouse` is the only Django app in M1, with `providers`, `capture`, `raw` and `identity` inside. Imports run one way: commands, `identity`, `raw`, `capture`, `providers`. The EODHD client, the archive writer and the ID rules import no Django, so they are tested without a database. The `poros` command is Django’s own command runner, so `poros migrate` sits beside `poros capture`. The Rust workspace arrives in M2, in `trade/`.

## Seats

| Seat | Returns | v1 filler |
| --- | --- | --- |
| Regime | Trade, reduce or stand down; a risk scale from 0 to 1; a reason | Always trade at full risk |
| Trader | Entries with security ID, stop, target, time limit in bars, thesis and hypothesis ID; never a size | Seeded random, long only |
| Position manager | Hold, trail with a new stop, or close; a reason | Close at the stop, target or time limit |

## Sizing

Code, not a seat, sizes each entry, and no seat ever gives a size. The formula is a settled decision: see **Sizing** under [Settled](decisions.md#settled-do-not-reopen).

## What carries over from Argus

Argus is the earlier repository that Poros replaces. Working code is taken only where an M1 ticket needs it, and all of it comes from `btimothy-har/argus` at commit `00a9a9d`.

| Piece | Verdict | What changes |
| --- | --- | --- |
| `reference/identity.py`, `reference/registry.py` | Copy as they are | Nothing. They import no Django, and their tests passed without it installed |
| `providers/eodhd/` client and redaction | Port | Settings become arguments: six lines |
| `capture/archive.py` | Port | One setting |
| `capture/eodhd*.py` | Port, without the identifier mapping | It keeps its Django model. Its address check refuses a dot, so it has to be widened for `/eod/AAPL.US` |
| Models `Capture` and `ReferenceSecurityIdentity` | Port, with their constraints | Their final shape goes into new migrations. No other old model comes along |
| `raw/` parsers | Keep the field mappings, rewrite the output | Rows go to ClickHouse instead of Django models. Per-ticker splits need a new one |
| `reference/build.py`, `inputs.py` | Port the registry half | The transaction and the table lock stay. Inputs come from ClickHouse, and the five derived tables go |
| Tests | Move with their code | Those for the rules, client, archive and captures carry over. Those for the registry build and the raw tables are rewritten around ClickHouse |
| `AGENTS.md` | Reuse the secrets, archive, money and testing rules | Drop the Postgres-only rules, and add the ones under [“Two sides, one repo”](../AGENTS.md#two-sides-one-repo) |

**Left behind:** `server/` (a smaller settings module replaces it), the old migration files, the identifier mapping, `reference/securities.py` and the trading-state tables (Phase 2, when the universe varies by date), anything before the October restart, and the old development IDs. The ID rules expect a fresh start, and nothing stored depends on the old numbers.

### What fetching data fresh loses

Poros fetches its history again rather than exporting it from Argus. That loses nothing that M1 or v1 needs, since each full price or split history is one call. What can’t be fetched again:

- EODHD’s exact answers from October and November, with any figures it has revised since. Only forward results count, so nothing scores on them.
- Companies that leave the listed exchanges before the first identity run on the server. They never get an ID, which is a known gap in the rules and touches no liquid v1 name.
- Any history that EODHD stops serving. The old Argus folder would then be the only copy, so it stays where it is.

## Three traps

- **Raw tables are keyed by the provider’s code, not by `security_id`.** An ID can move when securities merge or a ticker is reused, and raw rows are never updated. The dbt models do the lookup.
- **A replayed session cannot use the “known at the time” filter.** All history will be fetched in one go early in 2027, so that filter would hide every session before it. Models need two reads: as known at T for live runs, and as dated to T for replays.
- **Security IDs start with the first run on the server.** Every bar before that has no ID version of its own, so dates before a code’s first version belong to that first version.

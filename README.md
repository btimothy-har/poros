# Poros

Poros is a paper-trading AI harness. The harness is the product: a model trades US shares on paper inside limits it cannot override, and the harness says plainly whether it has an edge. v1 is the thinnest loop that runs unattended and scores itself honestly.

## Goal and bar

- **The bar:** at least 12 months of forward paper trading, after all costs in SGD (Singapore dollars), with a Sharpe ratio above S&P 500 buy-and-hold and a drawdown no deeper than the index.
- **“No edge” is a valid result.** So is “not the right time to trade”, which is scored like any other decision.
- **Only forward results count.** Backtests and replays prove mechanics, never edge.
- **The stop rule:** an 18-month paper trial with a review at 9 months. If nothing clears the bar, strategy work stops.

## Not goals

A data warehouse for its own sake, a fixed strategy, intraday trading in v1, or live money. Earlier attempts failed on scope creep and on too much data, so data enters only when a seat (a decision-making role in the loop) or the scorecard needs it.

## Where it stands

As of 28 December 2026, there is an empty frame: the Python package, stores to test against and one check command. Nothing trades or captures data yet. Poros is built in public.

## Documentation

- [Design](docs/design.md): how Poros is meant to work
- [Roadmap](docs/roadmap.md): milestones and what has to be true for v1
- [Decisions](docs/decisions.md): what is settled, what is open, and the decision log
- [AGENTS.md](AGENTS.md): the commands, and the rules for anyone who changes this repository

## Licence

[AGPL-3.0-only](LICENSE).

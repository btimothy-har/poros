# Poros

Poros is a paper-trading AI harness. A model trades US shares on paper inside limits it cannot override, and the harness says plainly whether it has an edge.

## Objectives

- **Run unattended and score itself honestly.** v1 is the thinnest loop that does both.
- **Clear the bar, or say that it didn't:** at least 12 months of forward paper trading, after all costs in SGD (Singapore dollars), with a Sharpe ratio above S&P 500 buy-and-hold and a drawdown no deeper than the index. “No edge” is a valid result.
- **Only forward results count.** Backtests and replays prove mechanics, never edge.
- **Stop when it's time:** an 18-month paper trial with a review at 9 months. If nothing clears the bar, strategy work stops.

## Where it stands

As of 28 December 2026, one command, `poros capture`, fetches the daily bars and splits of the whole US market and keeps each response unchanged. With `--missing` it catches up on every session it doesn't have yet. A compose file brings up the stack that will run it every day on a server, tried so far on a Mac only. Nothing loads that data or trades yet. Poros is built in public.

## Documentation

- [Roadmap](docs/roadmap.md): milestones, what has to be true for v1, and the questions that are still open
- [Release notes](docs/releases/): what each version does, and what to do after upgrading
- [Architecture](references/architecture.md): how Poros is meant to work
- [Decisions](references/decisions/README.md): what is settled, and why
- [AGENTS.md](AGENTS.md): the map, the commands and the rules for anyone who changes this repository

## Licence

[AGPL-3.0-only](LICENSE).

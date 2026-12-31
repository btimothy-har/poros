# Poros

Poros is to be a fully autonomous trading and investing engine. It trades US shares on paper only, inside limits no model can override, and says plainly whether it has an edge.

## Objectives

- **Be fully autonomous.** Poros forms its own views, and does not only trade inside a strategy we set.
- **Models set, code executes.** A model gives a thesis, a conviction that code turns into a size, and the entry and exit parameters. A logic-driven engine follows them.
- **Build it up in three stages:** the frame with rules in the seats, then a Researcher that trades nothing, then theses that drive trades. Stage 1 is being built.
- **Run unattended and score itself honestly.** The score against SPY is what makes the results believable.
- **Clear the bar, or say that it didn't:** at least 12 months of forward paper trading, after all costs in SGD (Singapore dollars), with a Sharpe ratio above S&P 500 buy-and-hold and a drawdown no deeper than the index. “No edge” is a valid result.
- **Only forward results count.** Backtests and replays prove mechanics, never edge.
- **Stop when it's time:** an 18-month paper trial with a review at 9 months. If nothing clears the bar, strategy work stops.

## Documentation

- [Roadmap](docs/roadmap.md): milestones, the three stages, and the questions that are still open
- [Release notes](docs/releases/): what each version does, and what to do after upgrading
- [Architecture](references/architecture.md): how Poros is meant to work
- [Decisions](references/decisions/README.md): what is settled, and why
- [AGENTS.md](AGENTS.md): the map, the commands and the rules for anyone who changes this repository

## Licence

[AGPL-3.0-only](LICENSE).

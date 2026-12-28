# Decisions

## Settled, do not reopen

Brian, the project’s owner, decided these between 16 and 28 December 2026. One reopens only with a written reason, dated in the [decision log](#decision-log).

- **Seats:** Regime, Trader, Position manager, and later a Researcher. A seat exists only if its decisions can be scored on their own. Limits, sizing, fills and the scorecard are code.
- **Sizing:** risk per trade × net asset value × risk scale ÷ (last close − stop), rounded down.
- **No entry without an exit:** every entry carries a stop, a target, a time limit and a thesis.
- **Cadence:** daily and long only. Intraday is a later goal, so timestamps and a cadence setting are fine, and nothing else intraday is.
- **Repo:** a fresh `poros` repo. Argus stays behind as `argus-archive`.
- **Stack:** ClickHouse for market data, dbt, Airflow with one DAG, and a small Postgres, all in Poros’s own deploy. drydock supplies only the bare server.
- **Languages:** Python for the data side and Rust for the trading side, from M2. M1 has no Rust.
- **Tables:** Django defines every Postgres table and runs every migration, the trading ones included. Rust goes through Django’s API, and no table is defined twice.
- **Server:** its own Vultr VM in Singapore with 6 shared vCPU, 16 GB RAM, 320 GB SSD and a 100 GB volume for the stores and archive.
- **Models:** from Phase 5, plain structured calls through OpenRouter, with a hard monthly cap and a model set per seat. No agent runtime in v1.
- **Private parts:** API keys, limits, the stock list, trading records and real EODHD data never enter the repo.
- **Prompts:** seat prompts are files in the repo, versioned with the code. Each decision record notes the prompt version it used.
- **Data stays thin.** EODHD is the source, and IBKR is only ever a broker. History is fetched fresh, and nothing comes from the old folder.
- **Name:** Poros. Argus is the old repo and its history.
- **Licence:** AGPL-3.0 (`AGPL-3.0-only`), GitHub's standard file with no extra terms. Code from other projects comes in only under a licence that AGPL-3.0 accepts, such as MIT, BSD or Apache 2.0, with its own notices kept.
- **Public:** the repository is public on GitHub and Poros is built in public (28 December 2026).

### Also settled on 28 December 2026

These, with the fresh repo, the languages and the private parts above, were the calls that held up the first tickets.

- **Old data:** fetched fresh, with no export. SPY and the v1 list get their full history again, and the daily capture covers the whole market from its first session. The old Argus folder stays untouched on the Mac.
- **Data provider:** EODHD. The capture code already works with it. Its price history for delisted shares is not tested in full, and v1 doesn’t need that.
- **Django:** it stays.

The fresh repo leaves Argus’s issues #108 to #127 behind. Fetching fresh also closes two earlier open calls: the old database is neither dumped nor dropped, and there is no market-wide backfill to scope.

## Open, not decided

**Nothing in this section is decided.** “Starting point” is a suggestion to argue with, not an instruction. Build nothing that depends on one of these before Brian has settled it. Each group is raised with him before the work or milestone that needs it, and a settled one moves to [Settled](#settled-do-not-reopen) with its date.

### During M1

| Topic | Question | Starting point | Needed for |
| --- | --- | --- | --- |
| Loop timing | When does the daily run start? | 08:00 New York time: 21:00 SGT (Singapore time), or 20:00 SGT in US summer time. It is before the open all year, and the previous session’s data has had the night to settle. The time is read from the settings file, so that part can be built before this is settled | Scheduling the daily run |
| Repeated symbol lists | Is a list that hasn’t changed loaded again? | No. Archive every one, and load it only when it differs from the last. The symbol-list capture is written this way | The symbol-list capture |
| News from M1 | Do we store news before any seat reads it? | Yes, capture only. EODHD’s [pricing page](https://eodhd.com/pricing) lists news on every plan, the current one included, at 5 calls a request. One real call would confirm it | News capture |
| Server | Do Vultr’s price and its Singapore volume tier hold, and does the tailnet work? | About US$85 a month for the VM and the volume. The first deploy works around drydock’s missing secrets delivery ([roadmap](roadmap.md#what-drydock-can-do-for-m0)) | The first deploy |
| v1 stock list | Which names, and by what rule? | SPY and about 50 liquid common stocks, spread over sectors and fixed for v1 | Choosing the v1 list |
| Real EODHD calls | Is the spend of calls fine? | About 105 once, then about 200 a session, out of 100,000 a day | The first real captures and the daily run |
| Backup home | Where do backups go? | A private Cloudflare R2 (object storage) bucket, at [US$0.0185 a GB each month](https://developers.cloudflare.com/r2/pricing) after 10 GB free, so 40 GB is under US$1 | Backups |

### Before M2, the harness core

| Topic | Question | Starting point |
| --- | --- | --- |
| Paper capital | How much, and in which currency? | The amount Brian would really start with. v1 books in USD |
| Risk and limits | Risk per trade, and the values for position, sector, exposure, daily loss and drawdown | None yet |
| Trading costs | What slippage and commission does the simulated broker charge? | Fixed slippage a side, and IBKR’s published commission |
| Trading tables | When are Django’s trading tables and the API’s description written, and with which API library? | At the start of M2, because the Rust types are generated from them. The library is open |
| Rust layout | How is the workspace split, and how much of [Hopper](https://github.com/btimothy-har/hopper)’s (the ticket tool’s) shape carries over? | Pure rules in one crate with no input or output, and the clients around it |
| March target | Rust makes M2 the largest milestone. What gives if it slips? | Move the date before cutting the v1 done test |

### Before M4, the runner and scorecard

| Topic | Question | Starting point |
| --- | --- | --- |
| Internal API | When does it run, and how does Rust prove who it is? | It runs from M4, on the server only, with a token |
| Scorecard | What exactly counts as “no edge” in v1, and how is each seat scored? | None yet |
| Scorecard statistics | Rust, or Python over the stored events? | Rust, beside the other rules. Python has more ready-made libraries |
| Admin | What does Brian need to see and change in Django’s admin, and what waits for proper pages? | Read decisions, change limits. Proper pages in Phase 6 |

### After v1

| Topic | Question | Starting point | Needed by |
| --- | --- | --- | --- |
| Sharpe convention | Which returns and which risk-free rate? | Daily SGD returns over the 3-month SGD T-bill, for the book and the S&P 500 alike | Phase 2 |
| Delisted shares | Is EODHD’s price history for them complete enough? | Test a sample before the universe grows. Massive Starter (another data provider’s plan) is the fallback | Phase 2 |
| Attempt penalty | How is trying many ideas counted against a result? | None yet | Phase 3 |
| Standing down | What are Regime’s first real rules? | Index trend and volatility, in shadow from v1, because 40 logged sessions are needed. M4 has to leave room for that | Phase 4, but decide before M4 |
| Models | Which model for each seat, and what monthly OpenRouter cap in SGD? | None yet | Phase 5 |
| Discovery | What may the model explore? | Daily bars of US common stock | Phase 5 |
| Researcher | How does it run, and how does it write? | Its own process on the Pi SDK, with one way in: logging a hypothesis through Django’s API | After Phase 5 |
| Broker connection | Which IBKR client, and does Rust become a server? | A server only if the connection has to stay up. No official Rust client is known | Phase 7 |

Going live with real money is Brian’s decision alone, and no ticket prepares it.

## Decision log

Newest last. A reopened decision gets its reason here, and so does a missed milestone target.

| Date | Entry |
| --- | --- |
| 16–28 Dec 2026 | The decisions under [Settled](#settled-do-not-reopen) were made |
| 27 Dec 2026 | The plan was drafted as a handoff |
| 28 Dec 2026 | The plan was revised for the Rust and Django split and the fresh repo |
| 28 Dec 2026 | The five calls that held up the first tickets were settled: fresh repo, Django and languages, what stays out of the repo, old data, data provider |
| 28 Dec 2026 | The repository is public and Poros is built in public. This settles where the second copy of the code lives and whether Poros goes public, and replaces the earlier plan to keep the repo local for now |
| 28 Dec 2026 | These documents were written from the handoff |

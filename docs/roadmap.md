# Roadmap

Built so far: the Python package, the test stores, the check command, and `poros capture`, which lands the whole market's daily bars, splits and dividends, catches up on missing sessions, and lands each day's symbol list, symbol changes and ID mapping, and `poros load`, which puts the landed bars, splits and dividends into ClickHouse. A register of security IDs is there too, with commands that admit securities from the landed ID mapping, follow them from day to day and flag what a person has to decide. Named universes stand beside it, each with the days on which a security is a member, and a command loads them from files. The first file is the S&P 500 as of 28 December 2026. From 0.5.0 on, the daily run does the following and flagging, and copies codes and members to ClickHouse, where the models will read them. dbt, [on trial](../references/decisions/048-dbt-oss-on-trial.md), builds the first real model: `market_data.daily_prices`, one checked row for each member and day ([silver](../references/silver.md)). From 0.6.0 on it has a DAG of its own on the server, which builds it after each daily load. Admitting and loading a universe are done by hand, and nothing is admitted or loaded into a universe on the server yet. The server's stack has run on a server since 30 December 2026, with Airflow running the capture of the last sessions once a day. The server runs 0.5.0 since 31 December 2026, so the daily run there also follows the securities, copies them and loads ClickHouse. 0.6.0 is not deployed. The history since 2005 has a job of its own, which is started by hand. The history of the bars and of the dividends is landed whole since 31 December 2026, 5,737 sessions each. The history of the splits is not fetched, by Brian’s decision. Each milestone is done when its exit test can be shown to be true. Targets are soft months, and a miss gets a line under the table, with its date and reason. Questions that are [still open](#open-questions) stand below, by the milestone that needs them.

| Milestone | Done when | Target |
| --- | --- | --- |
| M0 Server | The Poros VM is up on the tailnet (a Tailscale private network), with secrets delivery and a 100 GB volume that survives a rebuild | Week of 21 Dec 2026 |
| M1 Deploy and capture | Ten straight sessions captured with checks and an alert, and one restore practised | Jan 2027 |
| M2 Harness core | Replaying 60 past sessions twice gives identical checksums | Early Feb 2027 |
| M3 Seats as rules | Rules fill every seat, and the limit and drawdown drills pass | Feb 2027 |
| M4 Runner and scorecard | The DAG runs the whole loop, and the ledger reconciles every session | End Feb 2027 |
| M5 v1 | The v1 done test passes, including 20 unattended forward sessions | Late Mar 2027 |

## v1 is done when

A replay of 60 past sessions gives the same checksums twice, the ledger reconciles every session and rebuilds from the event log, buy-and-hold tracks SPY within costs, always flat keeps its starting value, the random trader is scored “no edge”, the over-limit and drawdown drills pass, and 20 forward sessions have run unattended.

## Open questions

**Nothing in this section is decided.** "Starting point" is a suggestion to argue with, not an instruction. Build nothing
that depends on one of these before Brian, the project's owner, has settled it. Each is raised with him before the work
that needs it, and a settled one becomes a [decision](../references/decisions/README.md).

### M1, deploy and capture

| Topic | Question | Starting point | Needed for |
| --- | --- | --- | --- |
| Loop timing | When does the daily run start? | 08:00 New York time: 21:00 SGT (Singapore time), or 20:00 SGT in US summer time. It is before the open all year, and the previous session’s data has had the night to settle. This is what the DAG says now, and another time is a new version | Scheduling the daily run |
| News from M1 | Do we store news before any seat reads it? | Yes, capture only. EODHD’s [pricing page](https://eodhd.com/pricing) lists news on every plan, the current one included, at 5 calls a request. One real call would confirm it | News capture |
| Server | Do Vultr’s price and its Singapore volume tier hold, and does the tailnet work? | About US$85 a month for the VM and the volume. drydock delivers the app’s secrets since its version 0.6.0 ([below](#what-drydock-can-do-for-m0)) | The first deploy |
| Two reads in silver | How does silver serve both live runs and replays? | Two reads: as known at a moment for live runs, and as dated to it for replays. History is fetched long after its sessions, so a filter on what was known would hide all of it. The first silver model has neither read, and keeps each row’s moment of capture for one: “we can apply filters for more realistic tests in future” (Brian, 31 December 2026) | The first replay or seat that reads silver |
| Reach of the daily file | EODHD’s whole-market daily file goes back as far as 2005. A capture of bars for 2005-01-03, made on 28 December 2026, has about 19,000 rows, against about 49,000 for a session of December 2026. It lists a renamed company under today’s code, and has some names that were delisted since but not all. Is that good enough? | None yet | Using the history |
| Real EODHD calls | Does EODHD draw on extra call units by itself, once the day’s 100,000 are used? | None yet. The daily run needs 300 a session for bars, splits and dividends, as measured on 30 December 2026, and about 113 a day for the symbol list, the symbol changes and the ID mapping. The history of the bars is about 5,730 requests at 100 each, about 573,000, and Brian tops up for it. The first long backfill will show it | Filling the history of the bars |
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

Going live with real money is Brian's decision alone, and no ticket prepares it.

## What drydock can do for M0

[drydock](https://github.com/btimothy-har/drydock) is a separate tool that supplies the bare server. This is read from its code at version 0.5.0 (commit `0284a01`) in late December 2026. Nothing was run, and whether the VM exists was not checked. The part on secrets is from its [guide](https://github.com/btimothy-har/drydock/blob/v0.6.0/docs/secrets.md) at version 0.6.0.

- **Server and volume, yes.** `drydock server new poros-vm --region sgp --size vc2-6c-16gb --storage 100` covers both. The 6 vCPU, 16 GB plan is [US$80 a month](https://www.vultr.com/pricing/) at Vultr, the hosting provider. The volume’s price and its Singapore tier still need a look in the console.
- **Keeping data across a rebuild, yes, in two commands.** The path that replaced a machine in place was removed on 24 Dec. Now `server destroy` keeps the volume by default, and `server new` with `--storage poros-vm-data` takes it back. The app then has to be added again, and it finds its own files. `--purge` is the flag that deletes the volume.
- **Delivering an app’s secrets, yes, since 0.6.0.** The server reads the app’s own Environment in 1Password (a password manager) and writes it to a file that only the app’s account can read. The server’s Environment is `poros-production`, and Poros builds no delivery of its own ([deploying](../references/deploying.md#before-the-first-deploy)).
- **Backups, no.** Separate M1 backup work covers them.

Name the server and the app differently, since both names appear on the tailnet and could clash.

## Later phases

After v1, the work is counted in phases. **None of them is planned yet.** This is only what is already said about them; the questions are [open](#after-v1).

| Phase | What is named so far |
| --- | --- |
| 2 | The universe of stocks varies by date, and grows. The table for it is there already, with dated members |
| 3 | A penalty for trying many ideas is needed by then |
| 4 | Regime’s first real rules for standing down are needed by then |
| 5 | Models enter the seats (settled), and what a model may explore is needed by then |
| 6 | Proper admin pages (a starting point, not decided) |
| 7 | The broker connection question is needed by then |

A Researcher seat comes later, with no phase fixed for it. Going live with real money is not a phase.

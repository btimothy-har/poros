# Roadmap

Built so far: the Python package, the test stores, the check command, and `poros capture`, which lands the whole market's daily bars, splits and dividends, catches up on missing sessions, and lands each day's symbol list, symbol changes, earnings calendar, economic events, exchange details and ID mapping, and the whole market's [news](../references/landing.md#news) of every calendar day, and `poros load`, which puts the landed bars, splits and dividends into ClickHouse. A register of security IDs is there too, with commands that admit securities from the landed ID mapping, follow them from day to day and flag what a person has to decide. Named universes stand beside it, each with the days on which a security is a member, and a command loads them from files. The first file is the S&P 500 as of 28 December 2026. From 0.5.0 on, the daily run does the following and flagging, and copies codes and members to ClickHouse, where the models will read them. dbt, [on trial](../references/decisions/048-dbt-oss-on-trial.md), builds the first real model: `market_data.daily_prices`, one checked row for each member and day ([silver](../references/silver.md)). From 0.6.0 on it has a DAG of its own on the server, which builds it after each daily load. Version 0.7.0 ([notes](releases/0.7.0.md)) made the daily run on the server capture news. The news of 2026 was fetched by a backfill, and the years before it are not. The table holds SPY's prices too, from the universe of benchmarks. And the [joint](../references/joint.md) between Django and the engine is built as a trial, which stays off on the server. Loading a universe is done by hand, and so was admitting, and on the server the S&P 500 was done on 31 December 2026. From 0.8.0 ([notes](releases/0.8.0.md)) the daily run also admits every plain share by itself, once somebody has admitted the whole market by hand ([decision](../references/decisions/062-every-plain-share-is-admitted-each-day.md)), which was done on the server on 1 January 2027, and captures the earnings calendar each day. Version 0.9.0 ([notes](releases/0.9.0.md)) loads the news, the earnings calendar, the economic releases and a trading calendar, with a model of each in [silver](../references/silver.md), gives the prices [an adjusted close of our own](../references/silver.md#the-adjusted-close), counts [the sessions that a member lacks](../references/silver.md#market_dataprice_gaps), and starts the server's stack by [one systemd unit](../references/deploying.md#the-unit). Of stage 1 it has the first two seats, a Researcher that writes theses with dated claims and a judge that rules on them, what wakes them, and pages on which a person reads it all ([the thinking side](../references/thinking.md)). All of that is built and off on the server, and no seat has taken a turn there. Version 0.9.1 ([notes](releases/0.9.1.md)) puts right the command that [compares that adjusted close with the provider's](../references/silver.md#the-comparison-with-the-providers-own-series). The server's stack has run on a server since 30 December 2026, with Airflow running the capture of the last sessions once a day. The server runs 0.9.1 since 2 January 2027. Its run of the comparison showed that the provider's adjusted close [can be wrong](../references/data-quality.md#the-providers-adjusted-close-can-go-the-wrong-way-over-a-spin-off), and ours of an old day with it. Nothing is corrected yet, and how a correction gets in is not decided. The history since 2005 has a job of its own, which is started by hand. The history of the bars and of the dividends is landed whole since 31 December 2026, 5,737 sessions each. The history of the splits is not fetched, by Brian’s decision. Each milestone is done when its exit test can be shown to be true. Targets are soft months, and a miss gets a line under the table, with its date and reason. Questions that are [still open](#open-questions) stand below, by the milestone or stage that needs them.

| Milestone | Done when | Target |
| --- | --- | --- |
| M0 Server | The Poros VM is up on the tailnet (a Tailscale private network), with secrets delivery and a 100 GB volume that survives a rebuild | Week of 21 Dec 2026 |
| M1 Deploy and capture | Ten straight sessions captured with checks and an alert, and one restore practised | Jan 2027 |

## The three stages

The engine is built up gradually, in this order. No dates are set. Stage 1 is being built, beside M1.

| Stage | What it is |
| --- | --- |
| 1, the Researcher | A Researcher seat alone, which writes theses and plans and trades nothing, and is scored |
| 2, the engine | Ledger, limits, fills and scorecard, in Rust, with rules in the other seats. Deferred, not dropped |
| 3, plans trade | Plans drive trades, on paper, inside the limits |

**v1** is the whole engine ready to start its forward paper trading, after stage 3.

## Stage 2 is proven when

A replay of 60 past sessions gives the same checksums twice, the ledger reconciles every session and rebuilds from the event log, buy-and-hold tracks SPY within costs, always flat keeps its starting value, the random trader is scored “no edge”, the over-limit and drawdown drills pass, and 20 forward sessions have run unattended.

## Open questions

**Nothing in this section is decided.** "Starting point" is a suggestion to argue with, not an instruction. Build nothing
that depends on one of these before Brian, the project's owner, has settled it. Each is raised with him before the work
that needs it, and a settled one becomes a [decision](../references/decisions/README.md).

### M1, deploy and capture

| Topic | Question | Starting point | Needed for |
| --- | --- | --- | --- |
| Loop timing | When does the daily run start? | 08:00 New York time: 21:00 SGT (Singapore time), or 20:00 SGT in US summer time. It is before the open all year, and the previous session’s data has had the night to settle. This is what the DAG says now, and another time is a new version | Scheduling the daily run |
| Server | Do Vultr’s price and its Singapore volume tier hold, and does the tailnet work? | About US$85 a month for the VM and the volume. drydock delivers the app’s secrets since its version 0.6.0 ([below](#what-drydock-can-do-for-m0)) | The first deploy |
| Two reads in silver | How does silver serve both live runs and replays? | Two reads: as known at a moment for live runs, and as dated to it for replays. History is fetched long after its sessions, so a filter on what was known would hide all of it. The first silver model has neither read, and keeps each row’s moment of capture for one. Brian decided on 31 December 2026 that filters for more realistic tests can be applied later | The first replay or seat that reads silver |
| Reach of the daily file | EODHD’s whole-market daily file goes back as far as 2005. A capture of bars for 2005-01-03, made on 28 December 2026, has about 19,000 rows, against about 49,000 for a session of December 2026. It lists a renamed company under today’s code, and has some names that were delisted since but not all. Is that good enough? | None yet | Using the history |
| Real EODHD calls | Does EODHD draw on extra call units by itself, once the day’s 100,000 are used? | None yet. The daily run needs 300 a session for bars, splits and dividends, as measured on 30 December 2026, about 117 a day for the symbol list, the symbol changes, the earnings calendar, the economic events, the exchange details and the ID mapping, and about 10 to 20 for news. The history of the bars is about 5,730 requests at 100 each, about 573,000, and Brian tops up for it. The first long backfill will show it | Filling the history of the bars |
| Backup home | Where do backups go? | A private Cloudflare R2 (object storage) bucket, at [US$0.0185 a GB each month](https://developers.cloudflare.com/r2/pricing) after 10 GB free, so 40 GB is under US$1 | Backups |

### Stage 1, the Researcher

| Topic | Question | Starting point |
| --- | --- | --- |
| Models | Which model for each seat, and what monthly cap in SGD? | None yet |
| Discovery | What may the model explore? | None yet |
| Researcher | How does it run, and how does it write? | An agent in a sandbox, which submits plans through Django’s API. [The frame](../references/thinking.md) is on trial |
| Scoring a seat | How is each seat scored? | None yet |

### Stage 2, the engine

| Topic | Question | Starting point |
| --- | --- | --- |
| Paper capital | How much, and in which currency? | The amount Brian would really start with. Stage 2 books in USD |
| Risk and limits | Risk per trade, and the values for position, sector, exposure, daily loss and drawdown | None yet |
| Trading costs | What slippage and commission does the simulated broker charge? | Fixed slippage a side, and IBKR’s published commission |
| Rust layout | How is the workspace split, and how much of [Hopper](https://github.com/btimothy-har/hopper)’s (the ticket tool’s) shape carries over? | Pure rules in one crate with no input or output, and the clients around it |
| Scorecard | What exactly counts as “no edge”? | None yet |
| Scorecard statistics | Rust, or Python over the stored events? | Rust, beside the other rules. Python has more ready-made libraries |
| Admin | What does Brian need to see and change in Django’s admin, and what waits for proper pages? | Read decisions, change limits. Proper pages later |
| Standing down | What are Regime’s first real rules? | In shadow from stage 2, because 40 logged sessions are needed. The runner has to leave room for that |

### No stage named yet

| Topic | Question | Starting point |
| --- | --- | --- |
| Sharpe convention | Which returns and which risk-free rate? | Daily SGD returns over the 3-month SGD T-bill, for the book and the S&P 500 alike |
| Delisted shares | Is EODHD’s price history for them complete enough? | Test a sample before the universe grows. Massive Starter (another data provider’s plan) is the fallback |
| Attempt penalty | How is trying many ideas counted against a result? | None yet |
| Broker connection | Which IBKR client, and does Rust become a server? | A server only if the connection has to stay up. No official Rust client is known |

Going live with real money is Brian's decision alone, and no ticket prepares it.

## What drydock can do for M0

[drydock](https://github.com/btimothy-har/drydock) is a separate tool that supplies the bare server. This is read from its code at version 0.5.0 (commit `0284a01`) in late December 2026. Nothing was run, and whether the VM exists was not checked. The part on secrets is from its [guide](https://github.com/btimothy-har/drydock/blob/v0.6.0/docs/secrets.md) at version 0.6.0.

- **Server and volume, yes.** `drydock server new poros-vm --region sgp --size vc2-6c-16gb --storage 100` covers both. The 6 vCPU, 16 GB plan is [US$80 a month](https://www.vultr.com/pricing/) at Vultr, the hosting provider. The volume’s price and its Singapore tier still need a look in the console. That was the plan: the server that runs has 12 GB, as read on it on 1 January 2027.
- **Keeping data across a rebuild, yes, in two commands.** The path that replaced a machine in place was removed on 24 Dec. Now `server destroy` keeps the volume by default, and `server new` with `--storage poros-vm-data` takes it back. The app then has to be added again, and it finds its own files. `--purge` is the flag that deletes the volume.
- **Delivering an app’s secrets, yes, since 0.6.0.** The server reads the app’s environment, which is its settings and secrets, and writes it to a file that only the app’s account can read. The app on the server is `poros-production`, and Poros builds no delivery of its own ([deploying](../references/deploying.md#before-the-first-deploy)).
- **Backups, no.** Separate M1 backup work covers them.

Name the server and the app differently, since both names appear on the tailnet and could clash.

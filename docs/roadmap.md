# Roadmap

Only the empty frame is built so far: the Python package, the test stores and the check command. Each milestone is done when its exit test can be shown to be true. Targets are soft months, and a miss gets a line in the [decision log](decisions.md#decision-log).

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

## What drydock can do for M0

[drydock](https://github.com/btimothy-har/drydock) is a separate tool that supplies the bare server. This is read from its code at version 0.5.0 (commit `0284a01`) in late December 2026. Nothing was run, and whether the VM exists was not checked.

- **Server and volume, yes.** `drydock server new poros-vm --region sgp --size vc2-6c-16gb --storage 100` covers both. The 6 vCPU, 16 GB plan is [US$80 a month](https://www.vultr.com/pricing/) at Vultr, the hosting provider. The volume’s price and its Singapore tier still need a look in the console.
- **Keeping data across a rebuild, yes, in two commands.** The path that replaced a machine in place was removed on 24 Dec. Now `server destroy` keeps the volume by default, and `server new` with `--storage poros-vm-data` takes it back. The app then has to be added again, and it finds its own files. `--purge` is the flag that deletes the volume.
- **Delivering an app’s secrets, no.** The server has a reader for them, but no drydock command says which secrets an app gets. The first deploy works around this by filling an env file from 1Password (a password manager) on the Mac and sending it over SSH. A drydock change can replace that later.
- **Backups, no.** Separate M1 backup work covers them.

Name the server and the app differently (`poros-vm` and `poros`), since both names appear on the tailnet and could clash.

## Later phases

After v1, the work is counted in phases. **None of them is planned yet.** This is only what is already said about them; the questions are open and listed in [decisions.md](decisions.md#open-not-decided).

| Phase | What is named so far |
| --- | --- |
| 2 | The universe of stocks varies by date, and grows |
| 3 | A penalty for trying many ideas is needed by then |
| 4 | Regime’s first real rules for standing down are needed by then |
| 5 | Models enter the seats (settled), and what a model may explore is needed by then |
| 6 | Proper admin pages (a starting point, not decided) |
| 7 | The broker connection question is needed by then |

A Researcher seat comes later, with no phase fixed for it. Going live with real money is not a phase: see [decisions.md](decisions.md#open-not-decided).

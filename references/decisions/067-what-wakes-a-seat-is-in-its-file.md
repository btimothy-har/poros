---
status: active
areas: [core/poros/thinking, seats, clickhouse]
amends: [60]
---

## 67. What wakes a seat is in its file, and the waker finds it in the stores

Settled on 1 January 2027. The owner decided that seats meet only through records, that code decides what wakes a seat, and that how they are woken is public. How it works is in [the thinking side](../thinking.md#what-wakes-a-seat).

- **What it changes in decision [60](060-a-seat-is-a-file-with-recorded-versions.md):** a seat's file can have a fifth value, `wakes_on`, a list. It is part of the version, as the others are. Without it only a person wakes the seat.
- **There are two words.** `day` wakes a seat once on a day when new prices came, and `claim` once for each claim that it may rule on.
- **The waker reads Poros's own stores, and no DAG tells it.** Airflow runs data and knows no seat.
- **The prices are in when the newest session's rows arrived:** today in New York for `day`, and after the end of its due day for a claim, for which the session must not be older than that day either. So a judge never rules before Poros has the close.
- **A day without new prices wakes nobody,** whether the run failed or there was no session, and it is not made up for.
- **A claim whose turn ended without a verdict comes again on the next day, three turns at most.** Then a person can see that it was given up.

**Picked by the Foreman, the agent who runs the work:** the list with its two words, one update a day without making up for one, and the three turns.

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| The arrival of the newest session | The newest arrival of any row | A backfill of old sessions would count as the morning's prices, and release claims without their close |
| An update made together with its turn | Updates put in the queue when a claim becomes due | Many claims would stand before the next day's update, could get a verdict meanwhile, or wait for a seat whose file is gone |
| One turn kept for each seat with `day` | The order alone | The cap starts again in New York's evening, so claims would use up the new turns before the morning |
| The ClickHouse user `sandbox` for the waker too | A third user | It reads the same and can do as little, and the gate beside the waker needs its password already. So the server gets no further secret |

**Cost:**

- **The news lands every day, and a seat with `day` is not woken every day.** It sleeps from Saturday to Tuesday, and reads the weekend's news only after Monday's session. Another word under `wakes_on` could later wake a seat on every day that the daily run ended, without changing `day`.
- **The waker cannot see that a build of silver failed its checks,** and wakes the seats on its rows. The alert of the failed build is what says so.
- **With a cap that is no higher than the number of seats with `day`, no claim gets a turn.**

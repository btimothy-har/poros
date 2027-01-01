---
status: active
areas: [dbt, core/poros/warehouse/raw, airflow]
---

## 73. One model says when each of our companies reports

Settled on 1 January 2027. The owner decided that the data is completed before the thinking side is taken further, and
the earnings calendar, which was captured and which nothing could read, is part of that. The Foreman, the agent who runs
the work, set what the table and the model have to hold. The agent who built it chose the names, the task that loads it
and what follows. How it works is in [silver](../silver.md#market_dataearnings_reports).

- **Bronze keeps every row of every capture,** for every market.
- **`market_data.earnings_reports` has one row for each of our securities and period,** as the newest capture that held
  the period has it. A code is tied by the register as it was when the capture arrived.
- **A row says since when:** when the period was first had, since when it has had its present report day, and when a
  capture last held it.
- **A period that the newest calendar no longer holds keeps its row.** Most are only past the capture's window.
- **`universes` is the membership of today,** as in `market_data.securities`.
- **It says what is known now.** A replay reads bronze by capture.
- **It is loaded in `daily`'s task `load_news`,** with the news and the symbol changes, which is where what can be refused
  is loaded without holding back a price.

**Weighed, and why not:**

- **A row for each capture and period,** so that a replay could read the model. Bronze has just that, and a reader of the
  calendar wants one report day.
- **Dropping a period that the newest capture lacks.** Every report would be gone a month after it was made.
- **A task of its own for the load.** One more container in each run, which differs from `load_news` in nothing.
- **Reading the universes from `market_data.securities`.** The model would wait for the symbol list too.

**Cost:**

- **A period that the provider withdrew or renamed stays in the model,** and only `last_captured_at` shows it.
- **The load of the calendar fails with the news' load's job,** so the alert for a day without a good run does not ask for
  it. The alert for a failed run does.
- **The build reads every capture ever loaded.**

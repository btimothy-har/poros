---
status: active
areas: [dbt, core/poros/warehouse/capture, core/poros/warehouse/raw, airflow]
---

## 75. The economic releases are captured, and one model says what is released when

Settled on 1 January 2027. The owner decided that the United States' economic releases belong to the data that has to be
there before the thinking side is taken further, and that the whole calendar is wanted, with nothing filtered out. The
Foreman, the agent who runs the work, set what the capture, the table and the model have to hold. The agent who built it
chose the window, the names and what follows. How it works is in [silver](../silver.md#market_dataeconomic_releases).

- **`daily` captures EODHD's economic events for the United States,** from 30 days before the day to 60 after it.
- **Every release of every capture is in bronze, and every release has its row in the model,** the small ones too.
  Importance is a column to sort and filter by, and never a rule of what is kept.
- **`market_data.economic_releases` is keyed by the provider's `id`,** and takes the newest capture that held it.
- **A row says since when:** when the release was first had, since when it has had an actual, since when it has had the
  present one, and when a capture last held it.
- **The provider names no time zone, and the model takes it to be UTC,** in one place. Bronze keeps what was written.
- **It is loaded in `daily`'s task `load_news`,** beside the other loads that can be refused without holding back a price.

**Weighed, and why not:**

- **A key of name, country and period.** It would stay the same if an `id` changed, but two releases of a name and period,
  such as a monthly and a yearly comparison, or a first and a second estimate, would be one row.
- **A window of several captures,** to have more than 2,000 rows. A month had a third of that.
- **A task of its own for the load, or another name for `load_news`.** The name says less than it does now, and changing it
  changes the deploy's script and the containers' names for no change in what runs.

**Cost:**

- **The time zone is an assumption** until a release whose hour is public was compared. Seen since, on 1 January 2027: UTC
  [fits in winter](../data-quality.md#a-releases-date-names-no-time-zone), and a day in summer is still to be seen.
- **If the provider gives a moved or renamed release a new `id`,** the old row stays, and only `last_captured_at` shows it.
- **An answer of 2,000 rows or more lands nothing,** until the window is cut.
- **`load_news` is a name for four loads,** one of which is news.

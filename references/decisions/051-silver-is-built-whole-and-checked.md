---
status: active
areas: [dbt]
amends: [48]
amended_by: [74]
---

## 51. Silver says what the provider said, is built whole, and is checked and not repaired

Settled on 31 December 2026, for the first real model, `market_data.daily_prices`. The owner asked for the focus to be on a
truthful data warehouse, with filters for more realistic tests added later. The Foreman, the agent who runs the work, described
the model, and the owner agreed. [Silver](../silver.md) says what is in it.

- **The numbers are the provider's.** Nothing is adjusted, filled in or rounded. Each row keeps the moment its capture
  arrived, so that a filter on what was known when can come later.
- **Every build starts from nothing.** So the table says what bronze and the register say today, also when the register
  takes a code or a member back.
- **A row that cannot be right fails the build.** It is neither dropped nor put right, and a person looks.
- **Of a day captured twice, the newest row of each security counts,** and not only what the newest capture holds.

**What this changes in decision [48](048-dbt-oss-on-trial.md):** of its four proofs, CI keeps three. The one that a new session is added
without a rewrite went with the trial model, because no model adds rows any more.

**Weighed, and why not:**

- **Adding only what is new,** as the trial model did. It kept rows that the register had taken back. Building all of it takes
  [seconds](../dbt.md#how-long-a-build-takes), so nothing is gained.
- **Dropping bad rows.** A gap would then look like a day without a price, and nobody would hear of it.
- **Only what the newest capture of a day holds.** A capture that lacks a member, or that came while its code was in doubt,
  would take away a price that is known.

**Cost:** one bad row of one member fails the whole build. And dbt checks after it has swapped the new table in, so a reader
has to know that the build passed.

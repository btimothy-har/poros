---
status: active
areas: [airflow, core/poros/warehouse/universe, core/poros/warehouse/raw]
amends: [45]
amended_by: [49, 50, 52]
---

## 47. The spine is copied into ClickHouse every day

Settled on 30 December 2026. The Foreman, the agent who runs the work, offered the owner "The spine copied into ClickHouse,
if you want it in this version", and the owner said "yeah lets start" to the list that it was on, without a word on this
one. The shape below was agreed between the Foreman and the agent who did the work. How it works is in [the
spine](../spine.md).

dbt cannot reach Postgres, so the models need the codes and the members beside bronze.

- **Three tables, and the doubt is cut out of the codes' periods.** A code in doubt has no row, so a model that joins
  cannot forget the flags. The reason of a doubt is only in Postgres.
- **The columns are named for what they are compared with,** `arrived_since` and `day_since`, because ClickHouse compares a
  day with a moment without complaint.
- **An end is never null.** What still holds ends on 2200-01-01, so each period takes two plain conditions.
- **Each table is replaced whole, by `REPLACE PARTITION` from one beside it.** A reader sees the old rows or the new ones.
- **What this changes in decision 45:** `daily` has four tasks that work, `capture >> observe >> copy >> load`, and
  `all_ended_well` needs all four. The alert for a day without a good run asks for a good record of four kinds, since a
  copy that is killed sends none. `observe` is no longer the only task that opens Poros's database.
- **Before the load,** which has no time limit and could keep a copy waiting. 10 minutes for each try, as for `observe`.
- **The copy's container gets both stores' addresses, and not the archive.** `resolve` reads the database alone, and the
  copy answers from the same state.

**Weighed, and why not:**

- **The flags as a table of their own:** every model would have to remember them.
- **`EXCHANGE TABLES`:** as whole for a reader. But if it were sent twice, it would put the old table back.
- **One wide table for all three, with views over it:** they would change in one instant, but it is harder to read and to
  get right. An ID is never issued again, so codes of today beside members of yesterday give no row to a wrong security.
- **ClickHouse reading Postgres itself:** the password would be in ClickHouse, and a model would fail when Postgres is away.

**Cost:** what a person decides counts in ClickHouse only after the next copy. When the copy fails, the load starts about 10
minutes later, and about 40 when each try runs into its limit. After a deploy of a version from before the copy, the tables
stay and grow old.

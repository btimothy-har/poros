---
status: active
areas: [core/poros/warehouse/raw, core/poros/warehouse/universe, dbt]
amends: [21, 47]
---

## 49. The layer is the database, and a table is named for what it holds

Settled on 31 December 2026, before the first real model. The owner: "can we name the tables better", and to the names
below, "agree on your new naming". How the names are kept apart in tests, and how a table moves, was agreed between the
Foreman, the agent who runs the work, and the agent who did it.

**The rule for the next table:**

- **Its database is its layer:** `bronze`, `silver` or `gold`. What is copied from Postgres for the models to join is no
  layer, and is in `reference`.
- **Its name says in plain words what a row is about,** in the plural: `daily_prices`, `universe_members`. No layer in
  the name, no word that only we know, and not the provider's word where a plainer one exists.

| Before, all in the database `poros` | Now |
| --- | --- |
| `bronze_bars`, `bronze_splits`, `bronze_dividends` | `bronze.daily_prices`, `bronze.splits`, `bronze.dividends` |
| `spine_code`, `spine_member`, `spine_sector` | `reference.security_codes`, `reference.universe_members`, `reference.security_sectors` |

**The database in the address decides.** With `poros` in `POROS_CLICKHOUSE_URL`, as on the server, the layers have these
plain names. With any other database they carry it in front, as in `test_poros_0123456789ab_bronze`. Working copies share
one ClickHouse, so each one's tests have layers of their own.

**A table that is there is renamed, before the numbered files run.** `create_tables` has a list of old and new names. It
renames a table when the old one is there and the new one is not. ClickHouse then moves the table as it is, and rewrites no
row. So the store itself says what is left to do: a run that is cut off is finished by the next, and a later one finds
nothing. For this alone the merged files were edited, in the names only.

**Weighed, and why not:**

- **A table that records which files have run,** as migration tools have. No merged file would ever be edited. But it could
  disagree with the store: a table that was dropped would not come back with the next load, and the window of decision
  [46](046-bronze-drops-an-insert-that-comes-twice.md) would no longer be set again at each one.
- **A setting for what stands in front of the names.** It could differ between `poros` and dbt, and a test that lacked it
  would write into the plain ones.
- **Loading or copying the rows into new tables:** hours of work and twice the disk, for the same rows.

**Cost:** an address with another database than `poros` gets the longer names, which surprises whoever did not read this.
The list of old names stays in the code until no store can have them. And after a return to a version from before the move,
that version [loads the history again](../deploying.md#going-back-to-050).

### Renaming a layer later

The owner, on the same day: "should keep an option to rename the schemas/datasets too". Nothing is built for it. It is cheap, as
one try shows: on ClickHouse 26.8, `RENAME DATABASE` gave `bronze`, with 13.6 million invented rows, and `silver`, with dbt's
table, another name at once. All parts kept their names, times and folders. Into a name that exists it fails, and changes nothing.

- **The move** is a list of old and new layers, worked off in `create_tables` before it makes the databases: rename when the old
  one is there and the new one is not. It goes first, or an empty new database would be in the way.
- **`silver` and `gold` are dbt's,** and dbt makes a database that is not there. So they need the same rename before dbt runs,
  or are built anew and the old one is dropped by hand.
- **The places that name a layer today:** `_LAYERS`, `_MOVED` and the parameters of the SQL files in
  `core/poros/warehouse/raw/tables`; `raw/loading.py`, `universe/copying.py` and the message of `load --check`;
  `dbt/profiles.yml`; `dbt/models/sources.yml`, which cuts off the six letters of `silver`, and the models that name its
  sources; `dbt/tests/offline.sh`; `core/tests/conftest.py`; and the pages.

---
status: active
areas: [core/poros/warehouse/raw, core/poros/warehouse/universe, dbt]
amends: [21, 47]
---

## 49. A database and a table are named for what they hold

Settled on 31 December 2026, before the first real model. The owner: "can we name the tables better", then on databases called
`bronze`, `reference` and `silver`: "datasets should be named descriptively", and to the names below: "i like this for now". How the
names are kept apart in tests, and how a table moves, was agreed between the Foreman, the agent who runs the work, and the
agent who did it.

**The rule for the next one:**

- **A database is named for what it holds.** A provider's data as it came is in `<provider>_raw`.
- **A table's name says in plain words what a row is about,** in the plural: `daily_prices`, `universe_members`. No word that only
  we know, and not the provider's word where a plainer one exists.
- **Bronze, silver and gold are words for the layers,** and no database or table has them in its name. Gold's database gets
  its name with the first gold model, for whoever reads it.

| Layer | Database | Tables | Before, all in the database `poros` |
| --- | --- | --- | --- |
| Bronze | `eodhd_raw` | `daily_prices`, `splits`, `dividends` | `bronze_bars`, `bronze_splits`, `bronze_dividends` |
| None: copied from Postgres, to join to | `reference` | `security_codes`, `universe_members`, `security_sectors` | `spine_code`, `spine_member`, `spine_sector` |
| Silver | `market_data` | `daily_prices` | None |

**The database in the address decides.** With `poros` in `POROS_CLICKHOUSE_URL`, as on the server, the databases have these plain
names. With any other, that one stands in front, as in `test_poros_0123456789ab_eodhd_raw`. Working copies share one
ClickHouse, so each one's tests have databases of their own.

**A table that is there is renamed, before the numbered files run.** `create_tables` has a list of old and new names. It
renames a table when the old one is there and the new one is not. ClickHouse then moves the table as it is, and rewrites no
row. So the store itself says what is left to do: a run that is cut off is finished by the next, and a later one finds
nothing. For this alone the merged files were edited, in the names only.

**Weighed, and why not:**

- **The layer as the database,** `bronze`, `silver` and `gold`. It was merged, and never released: the words say nothing about
  what is inside.
- **A table that records which files have run,** as migration tools have. No merged file would ever be edited. But it could
  disagree with the store: a table that was dropped would not come back with the next load, and the window of decision
  [46](046-bronze-drops-an-insert-that-comes-twice.md) would no longer be set again at each one.
- **A setting for what stands in front of the names.** It could differ between `poros` and dbt, and a test that lacked it
  would write into the plain ones.
- **Loading or copying the rows into new tables:** hours of work and twice the disk, for the same rows.

**Cost:** an address with another database than `poros` gets the longer names, which surprises whoever did not read this.
A name does not tell its layer, so the pages have to. The list of old names stays in the code until no store can have them.
And after a return to a version from before the move, that version
[loads the history again](../deploying.md#going-back-to-050).

### Renaming a database later

The owner, on the same day: "should keep an option to rename the schemas/datasets too". Nothing is built for it. It is cheap, as
one try shows. On ClickHouse 26.8, `RENAME DATABASE` gave another name to one with 13.6 million invented rows, and to one with a
table that dbt had built. All parts kept their names, times and folders. Into a name that exists it fails with an error.

- **The move** is a list of old and new names, worked off in `create_tables` before it makes the databases: rename when the old
  one is there and the new one is not. It goes first, or an empty new database would be in the way.
- **`market_data` is dbt's,** and dbt makes a database that is not there. So it needs the same rename before dbt runs, or it is
  built anew and the old one is dropped by hand.
- **The places that name a database today:** in `core/poros/warehouse/raw/tables` the two names at the top of `__init__.py` and
  the parameters of the SQL files; `dbt/profiles.yml`; `dbt/models/sources.yml`, and the models that name its sources;
  `dbt/tests/offline.sh`; the tests, mostly through `core/tests/conftest.py`; and the pages.

---
status: active
areas: [airflow, core/poros/warehouse/management]
amends: [32, 38, 39, 40]
amended_by: [45]
---

## 42. The daily run loads bronze in a task of its own

`daily` captures and then loads every landed capture of bars, splits and dividends that ClickHouse lacks. The owner, on 30
December 2026, to loading as a step of `daily` and the release that brings it: "i think a and b can start?" The shape below
was agreed with the Foreman, the agent who runs the work.

- **Two tasks, `capture` and `load`.** The load runs when the capture has ended, well or not. A failed or stopped load is
  tried again alone, Airflow's screen shows which half failed, and each container gets only its own secret.
- **A third task that does nothing,** `both_ended_well`, needs both. Airflow judges a run by its last task. Without it, a
  failed capture with a good load after it ended as a success, when it was tried in Airflow 3.4.1.
- **What this changes in decision 40:** it turned a second task down, since the alert for a day without a good run would be
  content with whichever of the two went well. That holds when both send the same record. The load sends a record of its
  own, and the alert asks for a good one of each kind.
- **In decision 32:** a load reports as a capture does, and both alerts look at both.
- **In decision 38:** `daily` has a second job, and what a `backfill` landed is loaded by the next `daily`. `backfill` is as
  it was, and loads nothing.
- **In decision 39:** a second load is now refused, by a lock on the archive's folder.
- **The first load of the whole history runs inside `daily`,** with no time limit.

**Weighed, and why not:**

- **One task that runs both commands:** a load that fails would start the capture again too, and one container would hold
  both secrets.
- **Airflow's own mark for a last task that cleans up, `teardown`:** with it, the failed capture still counted as a success.
- **A lock in Postgres:** a load would then need a database that it has no other use for.
- **The first load by hand:** a stopped one goes on by itself in `daily`, and one by hand does not.

**Cost:** an empty task that looks like something to delete. The two good records need not be of one run, so the alert for no
good run can come about two hours later than for a single record. The lock works only between loads on one machine that see
the same folder. And a capture that can never be loaded fails `daily` every day, until somebody has looked.

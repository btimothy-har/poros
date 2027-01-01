---
status: active
areas: [airflow, core/poros/warehouse/management]
amends: [42]
amended_by: [47, 61]
---

## 45. The daily run follows the admitted securities, before the load

`daily` runs `poros identity observe` each day, as a task between the capture and the load. The owner, on 30 December 2026,
to the Foreman's "The rule runs every day. `observe` as a step of `daily`", the owner agreed to start. The shape below was agreed
with the Foreman, the agent who runs the work.

- **Every day,** because an open flag holds back all new rows of its security, so it has to be seen the day it opens.
- **After the capture, well or not:** the mapping can have landed when only the prices failed.
- **Before the load, which runs whether the observe ended well or not.** It takes under a second for a mapping, and the first load
  of the whole history about an hour, for which a flag would have waited.
- **10 minutes for each try.** The register is written under a lock on a table, and a lock that somebody else holds would
  hold up the observe without end, and the load behind it. A stopped observe loses nothing: the next goes on from the
  register's files.
- **What this changes in decision 42:** `daily` has three tasks that work, one after another. The one that does nothing needs all
  three, and is called `all_ended_well` in place of `both_ended_well`, because there are no longer two. The alert for a day
  without a good run asks for a good record of three kinds.
- **The alert "A flag is open" comes again every day** until a person closes the flag, and no longer only on the day it was
  raised.
- **The scheduler's container holds the address of Poros's database, password included,** as it does the provider's key and
  ClickHouse's address. It hands it to the observe's container, which alone opens the database.

**Weighed, and why not:**

- **After the load:** nothing could then hold up the load, but a flag would be seen late, or not that day.
- **Beside the load:** podman on a Mac could not always start two containers in the same moment.
- **As a part of the capture's task:** its container would hold the provider's key and the database's password, and a failed
  observe would start the capture again.
- **No time limit, as for the load:** a held lock would stop the load until somebody looks.

**Cost:** when the observe fails, the load starts about 10 minutes later, and about 40 when each try runs into its limit.
More of Poros's secrets are in the scheduler's container.

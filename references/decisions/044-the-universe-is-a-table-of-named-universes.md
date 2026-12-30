---
status: active
areas: [core/poros/warehouse/universe]
amends: [26]
---

## 44. The universe is a table of named universes, and the S&P 500 is the first

Settled on 30 December 2026. The owner: "i think 0.5.0 should be built as a stand in reference table/spine that we can
pull out or expand if we need to. that gives us the flexibility to adjust universes if we need to". And on who gets a
security ID: "yeah i think for now we do selected and we keep the path to widen in future?"

This changes decision [26](026-the-v1-universe-is-a-frozen-snapshot-of-the-sp-500.md), which reads as if the S&P 500 were
the universe. It is what goes into the table first. How it works is in [universes](../universe.md).

- **Named universes with dated members.** Everything later asks who is in universe X on day D, and nothing else. No code
  names one.
- **Only selected securities get an ID,** by naming their codes. Membership and admission stay apart, so either can widen
  without the other.
- **A list is a file in the repository,** with its source and its day.

The Foreman, the agent who runs the work, and the agent who did it settled the rest:

- **Only a universe's first file reaches back,** to the day each name was added. A later one counts from its own day, for
  who is new as for who is gone, so the answer for an earlier day never changes by a later load.
- **While a code is refused, a file ends nobody.** The refused code may be the new name of a member that seems to be gone.
- **The sector is the security's,** from the day of the list that says it.
- **Each row records when it was written,** so that it can be told later what was known when.

**Weighed, and why not:**

- **Starting a new name on the day it was really added, in later files too:** a replay would then see a member that the
  live run of that day did not.
- **Ending the others although a code is refused:** a listed member could drop out until somebody noticed.
- **A name that can never get an ID as an exception in the code:** it is not selected, so its row leaves the file.

**Cost:** the first list flatters the past, because who left before it is missing. A later file counts from its own day
although it may be loaded some days after. One refused code holds up every end. And a name is a member some days later
than it was in the index.

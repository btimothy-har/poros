---
status: active
areas: [core/poros/warehouse/raw]
amends: [22]
amended_by: [42, 46, 58]
---

## 39. Python loads bronze, exactly and whole

Settled on 30 December 2026, for bars first. The owner, while the history was still to be fetched, found
10 hours long, and asked whether anything could be built in parallel and proven locally.

- **Python reads each file and sends its rows.** Decision 22 had ClickHouse read the files. Every number goes from the
  file's text straight to an exact decimal, and one that the column cannot hold is refused, never rounded.
- **Every capture is kept.** A session captured twice is in bronze twice, and each row says which capture it came from.
  Choosing between them is silver's job.
- **A capture is loaded whole or not at all.** One bad row keeps out its whole capture. The others are loaded, and the
  command then names each bad one and fails.
- **The table is the only record of what is loaded.**

**Weighed, and why not:**

- **ClickHouse reading the files:** it reads a JSON number exactly, but cuts off decimals that the column has no room for,
  without a word. It would also need to see the archive, which on the server it does not.
- **A second table of loaded captures:** it could disagree with the rows, and dropping only one of the two would break a
  rebuild. Asking the table itself took 0.1 seconds with 285 million invented rows.
- **`Decimal(76, 38)`:** twice the bytes, for digits that the provider does not send. `Decimal(38, 18)` has room to spare
  for all that was seen ([data quality](../data-quality.md#the-numbers-are-short-and-never-have-an-exponent)).

**Cost:** a capture that cannot be loaded fails every later run too, until the loader can read it, because landing never
changes. And nothing stops two loads that run at once from both adding the same capture.

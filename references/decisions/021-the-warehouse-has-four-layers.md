---
status: active
amended_by: [49]
---

## 21. The warehouse has four layers

- **Landing:** each response as received.
- **Bronze:** the same, typed, with nothing removed.
- **Silver:** one clean row for each security and session.
- **Gold:** only what a seat or the scorecard reads.

The owner: "functionally this means we need a data model/data warehouse. so medallion type arch?"

- **Weighed:** leaving the design's layers without names, as an archive, raw tables and dbt models.
- **Why:** every change has one place. Reading a provider's field is bronze, choosing between versions of a row is
  silver, and what a seat reads is gold. Each layer can be thrown away and rebuilt from the one before it.
- **Cost:** it invites layers for their own sake. So a gold model exists only when a seat or the scorecard reads it, and
  a silver one only when a gold one needs it.
- **What the names do not settle:** time, meaning what was known when, and the security IDs, which are the one thing
  that cannot be rebuilt.

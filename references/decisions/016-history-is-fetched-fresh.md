---
status: active
amended_by: [24, 26, 30]
---

## 16. History is fetched fresh

Nothing is exported from the old database, which is neither dumped nor dropped. SPY and the v1 list get their full
history again, and the daily capture covers the whole market from its first session. There is no backfill of the whole
market.

Each full price or split history is one call, so fetching again loses nothing that M1 or v1 needs.
[What it does lose](../argus.md#what-fetching-data-fresh-loses) is small, and the old Argus folder stays untouched.

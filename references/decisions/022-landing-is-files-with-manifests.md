---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/raw]
supersedes: [18]
amended_by: [39, 40]
---

## 22. Landing is compressed files, each with a manifest

ClickHouse reads the files to load bronze. Postgres has no table of captures.

- **Weighed:** responses straight into ClickHouse, and the table in Postgres (decision 18).
- **Why:** the raw response is the one thing that cannot be had again. Files that never change are the easiest to back
  up, and the archive must be readable on its own.
- **Still to prove:** that prices stay exact decimals on the way from the files into ClickHouse (hard limit 7).

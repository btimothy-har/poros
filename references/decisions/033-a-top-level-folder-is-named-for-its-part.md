---
status: superseded
superseded_by: 35
---

## 33. A top-level folder is named for the part it holds

*A program of ours is named for its job, and a tool's set-up for the tool (decision 35).*

Every top-level folder is named for the part of the system it holds, such as `airflow`, and none for an activity, such
as deploying. Later parts arrive the same way: `dbt/`, `clickhouse/` and the Rust side. The owner objected on 28 December
2026 to a `deploy/` folder, asked about an `airflow/` folder or another structure, and agreed to the move that followed.

- **Weighed:** one `deploy/` folder for everything that has to do with the server.
- **Why:** what was in `deploy/` were four unrelated things, which had only the server in common.

---
status: active
areas: [core/poros/project, core/poros/warehouse]
---

## 8. Django stays and defines every Postgres table, and Rust goes through its API

Django defines every Postgres table and runs every migration, the trading ones included, and no table is defined twice.
Rust never opens Postgres. It goes through Django's API, and its types are generated from that API. The owner
reaffirmed this on 28 December 2026: Django migrates the tables "so we can apply migrations as versions get bumped",
and Rust is "the smaller part of trading".

- **Weighed:** all Rust without Django, and Rust with a database of its own.
- **Why:** Django gives a frame to think in, and capture is glue.
- **Cost:** an interface between the two sides.

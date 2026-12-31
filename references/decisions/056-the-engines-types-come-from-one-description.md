---
status: active
areas: [core/poros/trading, trade, clickhouse, airflow]
amends: [35]
---

## 56. The engine's types come from one committed description of Django's API

Settled on 31 December 2026, by a trial. The owner had said that the interface to the Rust side needs to be proven. The Foreman, the agent
who runs the work, named what was open, and the agent who did it chose. How it works is in [the joint](../joint.md).

- **`trade/api.json` is the contract.** `make api` writes it from Django. A test fails when Django's own differs from it, and Rust's types
  are made from it on every build, so an engine that does not follow does not compile.
- **The API is written with django-ninja,** and gunicorn serves it from the Poros image, on the stack's network alone.
- **The engine shows one shared token.** The API does not start without one of 32 characters or more.
- **Rust's crates are ureq, bigdecimal, chrono and serde,** with typify for the types.
- **The engine has a ClickHouse user of its own,** `engine`, who may read `market_data` and nothing else.
- **What this changes in decision 35:** the Rust side is the folder `trade` and the program `poros-trade`, not `desk`.

**Weighed, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| django-ninja | Django REST framework with drf-spectacular | Two packages, and the second one, which writes the description, does not name Django 6.1 yet |
| | django-modern-rest | Its version is still 0.x |
| | Plain Django and a description by hand | Nothing holds the two together |
| typify | progenitor, which makes the client too | It is for OpenAPI 3.0, and Ninja writes 3.1. So the two paths are written by hand in Rust, and a test holds them against the description |
| | openapi-generator | It needs Java |
| | Generated code in the repository | One more thing that can drift |
| ureq, also for ClickHouse | reqwest, and ClickHouse's own crate | Both bring an async runtime, for a program that makes three requests and ends |
| bigdecimal | rust_decimal, which more programs use | It holds 28 digits, and our tables 38 |
| gunicorn | Django's `runserver` | It is not made for production |
| | uvicorn, granian | Servers for async code, which we have none of |
| A shared token | Certificates on both sides | An authority of our own, for two containers on one private network |
| | Users with sessions or signed tokens | A user table, for one caller |
| | The network alone | Every container of the stack could write events |
| A user in a file | `CREATE USER` | The user `poros` may not, on a Mac, in CI or on the server |
| | The user `poros` with a read-only setting | It is the caller who asks for that |

**The way back:** each of these can go alone. Without typify, the types are written by hand and a test compares them with `api.json`. Without
Ninja, whatever takes its place has to write the same file.

**Cost:** typify brings about 65 more crates, which only the build needs, and is a 0.x version. The API is a server that
has to run beside the rest. And the engine's ClickHouse password has two values in the env file, itself and its hash.

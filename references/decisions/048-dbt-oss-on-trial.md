---
status: active
areas: [dbt]
amended_by: [50, 51]
---

## 48. dbt-oss builds the models, on trial

Settled on 31 December 2026. The owner: "i think we try dbt fusion?", and then "okay dbt oss is fine, but we should trial
and maybe fall back to dbt 1".

dbt has a new engine, written in Rust. It comes as `dbt-oss`, under Apache 2.0, and as `dbt`, the full build that was once
called Fusion. Poros takes `dbt-oss`, and builds one small model with it before any real one.

- **It had to prove four things:** exact numbers, a new session added without rewriting the table, tests that catch a wrong
  row, and nothing fetched or reported when it runs. It did, on version 2.0.15, with invented rows on a Mac. All four stay as
  checks in CI ([dbt](../dbt.md#what-ci-checks)).
- **The way back is `dbt-core` 1.12 with `dbt-clickhouse` 1.10,** the finished adapter in Python. If the new engine gives a
  wrong number, or lacks something that a model needs, that goes to the owner, who decides. Nobody switches quietly.
- **dbt has an environment and an image of its own,** in the folder `dbt`. A beta stays out of `core`'s lock, and going back
  changes that folder and the test that runs it.

**Weighed, and why not:**

- **`dbt`, the proprietary build:** what it adds, such as SQL checking, does not work for ClickHouse yet. Its licence limits
  whoever passes the program on, and Poros's image is public.
- **`dbt-core` from the start:** it is finished, and stays the way back.
- **dbt in the Poros image:** one image to build and deploy. But that image is built from `core/` alone, and would grow by
  about 200 MB for every task that has nothing to do with dbt.

**Cost:** ClickHouse on the new engine is a beta, and ClickHouse recommends to try it outside production first and to stay on
the finished adapter where its guarantees are needed. And there is a second image, which every deploy builds, publishes
and checks beside Poros's, since the daily run builds the models (decision [50](050-the-build-reports-from-inside-dbts-image.md)).

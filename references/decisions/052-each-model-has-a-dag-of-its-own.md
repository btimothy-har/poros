---
status: active
areas: [airflow, dbt, .github/deploy]
amends: [47, 50]
---

## 52. Loading and modelling are apart, and each model has a DAG of its own

Settled on 31 December 2026. The owner leaned to separating loading from
modelling in the DAGs, so that their behaviour is not chained, and then to one DAG for each model. The Foreman, the agent who runs the work, and the
agent who did it agreed on the shape. How it works is in [deploying](../deploying.md#the-models-dags).

With the build as a step of `daily`, one failed check of a model made the whole daily run a failed one, a model could not be
built again without the run around it, and `daily` had to know of dbt.

- **`daily` ends with the load** and names no model. A model's DAG builds one model and runs its checks.
- **They are joined by a signal alone,** an asset of Airflow's with the name of the table that was updated. No task starts another
  DAG or waits for one. A model's DAG gives a signal too, when its build passed, for whatever comes to read the table.
- **The list of the DAGs is written by hand** in `airflow/dags/models.py`, because Airflow's image has nothing of dbt. A test holds it
  against dbt's own graph.
- **The tables in `reference` have no signal.** `copy` fills them just before the load. With one, a model would be built twice a
  day, or on a day when only the copy failed not at all.
- **Each build says how many models there are,** so the alert for a day without a good run asks for all of them and is not pasted
  again for a new one. One model has been left out of the count since: [`price_gaps`](../observability.md#no-good-daily-run-in-26-hours).
- **What this changes in decision [47](047-the-spine-is-copied-into-clickhouse.md):** the four tasks of `daily` are again all that
  `all_ended_well` needs, and the alert asks for the models' builds beside them.
- **What this changes in decision [50](050-the-build-reports-from-inside-dbts-image.md):** there is no fifth task. The script
  in dbt's image builds one model, says which, and fails when dbt does not know it. The report and the three limits stay, now
  for each model.

**Tried first on Airflow 3.4.1, with our own operator:** a signal is given only when the task ended well. One that comes during a run
waits for its end, and one that comes while the scheduler is stopped is kept.

**Weighed, and why not:**

- **One DAG for all models, with dbt running its own graph.** No list to keep, and dbt knows the order. But one failed model fails
  the run of all, and one cannot be started or seen by itself.
- **A task for each model inside one DAG.** The same list by hand, and still one run and one result for all.
- **A fixed time instead of a signal.** Simple, but a load has no time limit. A model would be built too early on a slow day, and on a
  day without a load all the same.
- **A task in `daily` that starts the model's DAG.** Then `daily` knows its models again.

**Cost:**

- **A day whose load failed builds no model,** even if the copy brought new members. Before, the build ran anyway.
- **A DAG that is switched off loses its signals.** Somebody has to start it by hand afterwards.
- **A new model takes one more line,** and models that listen to the same signal start together.
- **For up to 26 hours after a model was taken out,** the alert can miss that another one was not built.

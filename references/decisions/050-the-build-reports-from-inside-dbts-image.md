---
status: active
areas: [dbt, airflow, .github/workflows, .github/deploy]
amends: [47, 48]
amended_by: [52]
---

## 50. The daily run builds the models, and the build reports from inside dbt's image

Settled on 31 December 2026. The owner said "yup" to a ticket that has the server build the models once a day. The shape below
was agreed between the Foreman, the agent who runs the work, and the agent who did it.

- **A fifth task that works, `build`, after the load.** It runs `dbt build` in dbt's own image, also when a task before it
  failed, since it builds from what is there. A failed test of dbt's fails the run.
- **dbt's image has a script that starts dbt and then sends one record,** `build run`, through the same Logfire SDK as Poros's
  commands. It names the models and tests that failed, with ClickHouse's code. dbt itself does not get Logfire's token.
- **What this changes in decision 47:** `daily` has five tasks that work, `all_ended_well` needs all five, and the alert for a
  day without a good run asks for a good record of five kinds.
- **What this changes in decision 48:** the deploy builds, publishes and checks dbt's image beside Poros's.
- **ClickHouse ends a query after 10 minutes, and a retry waits 11.** ClickHouse goes on with a query whose client is gone, so a
  build that started beside a stopped one's insert could add the same rows again.
- **The deploy checks that dbt can read the models,** and so its image is copied for the container's user then, and not in the
  first daily run.

**Weighed, and why not:**

- **Reporting from Airflow's side:** Airflow's image happens to hold OpenTelemetry's exporter, which can reach Logfire, and the
  scheduler has the token already. A build that is killed or cut off would be reported too. But we would write Logfire's
  protocol by hand on a library that we don't pin, it would know only how dbt ended and not what failed, and our tests have
  no Airflow.
- **A second container, of Poros's image, that reports how the first one ended:** it would have to be handed dbt's results,
  and could itself fail or be left out.
- **An alert in Airflow:** decision [32](032-logs-and-alerts-go-to-logfire.md) turned that down.

**Cost:** the build's container holds Logfire's token, beside a program that is a beta. dbt's image is 27 MB larger, and the few
lines that set Logfire up are there twice. A build that is killed or stopped at its limit sends nothing, so only the alert for
no good run tells of it, up to 38 hours after the last good one. And 10 minutes is a guess, until a model was measured on the
server.

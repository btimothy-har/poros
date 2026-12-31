---
status: active
areas: [core/poros/warehouse/management]
amended_by: [42]
---

## 32. Logs and alerts go to Pydantic Logfire

Poros sends a record of each capture run to Logfire, and alerts there watch the server's. The owner asked on 28 December 2026
for logs to go to Pydantic Logfire, since Poros is in Python, and noted that alerts are by email only on the free plan.
[Observability](../observability.md) has what is sent and the alerts.

Each record names its environment, `dev`, `staging` or `prod`, and the alerts look only at `prod`. The owner asked the same day for
the environment to be passed in too.

- **Weighed:** a separate "dead man's switch" service, which raises the alarm when a job stops reporting, and Airflow's
  own emails.
- **Why:** Poros is in Python, as Logfire is, and one place holds both the records and the alerts. An alert that fires when no
  good run arrived does the work of the switch. Airflow's emails stop with the server that they would report on.
- **Cost:** a third party holds the record of our runs, and the free plan alerts by email only.

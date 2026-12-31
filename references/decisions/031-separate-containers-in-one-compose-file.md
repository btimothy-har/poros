---
status: active
areas: [airflow]
---

## 31. Separate containers in one compose file

The server's stack is one compose file with a container for each part: Postgres, ClickHouse, Airflow from its own
official image, and Poros from an image of its own. The owner asked on 28 December 2026 for
separate containers in a compose file, not one lump.

- **Weighed:** one image that holds both Poros and Airflow.
- **What follows:** Airflow cannot call Poros as a program. Each task starts a container of the Poros image through
  Podman's socket.
- **Cost:** whoever controls Airflow's scheduler controls the account that runs the stack, because the socket gives that
  much. So only the scheduler's container has the socket.

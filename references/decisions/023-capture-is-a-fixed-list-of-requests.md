---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/providers]
amended_by: [40, 53]
---

## 23. Capture is a fixed list of requests

A step that fails fails the run. The owner wanted capture simplified "as much as possible".

- **Weighed:** what Argus had: retries, a check of the provider's allowance, rows for errors, and checks on free-form
  request strings.
- **Why each can go:**
  - The allowance is 100,000 calls a day, and a nightly run uses about 200. Filling the history uses far more
    (decision 30).
  - The scheduler retries a failed step, and a second fetch is a new capture (hard limit 5).
  - A failed run fires the alert, and a check catches a missing session.
  - A request from the list takes only a date or a ticker, so there is no free-form string to check.
- **Cost:** a failed attempt leaves no record beyond the run's history, and a new dataset is a change of code.

---
status: active
areas: [airflow]
amends: [6, 30, 36, 37]
amended_by: [40, 42, 53]
---

## 38. The history has its own job, started by hand

There are two DAGs. `daily` is scheduled and fetches what is missing of the last 10 weekdays, for all three datasets.
`backfill` has no schedule, and fills one dataset's history when somebody starts it. The owner, on 30 December 2026: "i
think backfill should be a one time dag that we run. daily is only one thats scheduled and it has its own catch up
mechanism."

- **What this changes:** decision 6 had one DAG. In decision 30 the daily job filled the past by catching up, and in
  decision 36 it did so under one cap, 10 requests and later 900. Now `daily` never goes further back than its 10
  weekdays, and the cap of 900 never came. The backfill that decision 37 waited for is there.
- **A start says how many requests it may make,** and has to, because each one costs 100 of the provider's call units.
  Without a word on the dataset it takes bars: "we only want to backfill price/bars first".
- **One start can fill a dataset's whole history,** since the owner tops up units for the bars. The ceiling, 6,000, is
  code. A start that asks for more is refused, and not trimmed.
- **A backfill is never tried again by itself,** not even after a deploy stopped it, when Airflow would. A new start
  goes on from what has landed.
- **The two never share a session,** so they need no lock and never wait for each other. Both take the 10 from one
  place.
- **Every start waits for the owner's yes:** "dont run the backfill until we agree on the mechanics."
- **Weighed:** the one daily job with a cap of 900, which would have filled the history over some weeks by itself.
- **Cost:** after an outage of more than 10 weekdays, somebody has to start a backfill for each dataset. A deploy during
  a backfill ends it.

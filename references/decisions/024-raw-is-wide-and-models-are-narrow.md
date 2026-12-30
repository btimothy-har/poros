---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/raw]
amends: [16]
amended_by: [30, 37, 40]
---

## 24. Raw is wide, and models are narrow

The whole market's daily bars and splits are landed and typed, and only the universe is modelled. So the whole-market
capture of decision 16 stops at bronze. The owner: "we would still grab all the raw data / closing prices for the
universe, but we'd only model the ones that we care about".

Symbol lists and symbol changes are not fetched at all in v1.

- **Weighed:** fetching only the members, one ticker at a time, and modelling the whole market, which the owner called
  "excessive".
- **Why the whole market:** the provider sells a day as one file, for one request. A later harness nominates names from
  the wide record: "we need to have a data set that allows the agent/harness to build a dynamic universe in future".
- **Why no symbol lists:** the daily bars already record which codes traded each day, and the lists' type labels are the
  unreliable ones (decision 25). EODHD's delisted list and its history of renames are cumulative, so they can be fetched
  whole on the day they are wanted.
- **Cost:** bronze holds rows that nobody reads, warrants and funds among them. A name outside the universe has no ID,
  only the provider's code. If IDs are ever built for the whole market, that starts from the codes seen in the bars, not
  from a daily record of the lists.

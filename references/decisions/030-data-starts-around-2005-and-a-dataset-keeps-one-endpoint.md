---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/providers]
amends: [16, 24, 26]
amended_by: [37, 38]
---

## 30. Data starts around 2005, and a dataset keeps one endpoint

The owner decided on 28 December 2026 that the universe starts 20 years back, at about 2005, with nothing before, and
that one job keeps to one endpoint, so that nothing is tripped up: the daily job does not read the endpoint for a single
ticker.

- **Nothing before about 2005 is fetched.**
- **The reach back to 2005 is confirmed:** on 28 December 2026 the daily request answered for 2005-01-03. How complete
  old files are is another matter ([data quality](../data-quality.md)).
- **A dataset has one endpoint for good.** Daily bars never come from the endpoint for a single ticker.
- **What follows:** history comes through the same daily request for the whole market, one past session at a time, by the
  daily job catching up. Past and present bars then have one shape and one loader.
- **What this changes:** decision 16 had no backfill of the whole market, and gave each name on the list its full
  history. Now the past is fetched as the present is, for the whole market. So the members of decisions 24 and 26 get no
  history of their own either.
- **Weighed:** one call for each member's whole history, which is far fewer calls.
- **Cost:** about 5,500 past sessions for each dataset, at 100 of the provider's call units each, as measured on 30 December
  2026 over 18 requests of all three datasets. So filling the history takes days of the allowance, and bronze holds 20
  years of the whole market.

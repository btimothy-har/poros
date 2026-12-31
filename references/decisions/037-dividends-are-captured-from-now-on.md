---
status: active
areas: [core/poros/warehouse/capture]
amends: [24, 30]
amended_by: [38]
---

## 37. Dividends are captured from now on, and their history waits

The whole market's dividends are a third dataset, beside bars and splits. The owner agreed to
dividends on 30 December 2026, and then decided that all three are captured daily from then on, that backfills are built for
all three, and that only the bars are backfilled first.

- **Why now:** v1 has to show that buy-and-hold tracks SPY within costs. Without dividends that can be shown on price
  only, and not on total return.
- **The same endpoint as the other two,** with `type=dividends`, so decision 30 holds for it.
- **Nothing is modelled.** Dividends stop at landing: there is no loader and no table until the scorecard needs one.
- **Their history is not filled until something needs it,** and neither is that of splits. Decision 30 had the daily job
  fill the past of every dataset. Now a backfill apart from the daily run is to be built for all three, and only bars are
  filled first.
- **Until that backfill is there,** `poros capture --missing` still goes back to its first session for every dataset, and
  so fetches past dividends too, as far as its cap on requests lets it.
- **Cost:** a third request for each session, at 100 of the provider's call units, as measured on 30 December 2026. And until
  the history is filled, total return can be compared only over the sessions whose dividends were captured.

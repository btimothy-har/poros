---
status: active
amends: [2, 7, 10, 29, 35]
---

## 53. Poros is to be a fully autonomous engine, built in three stages

Settled on 31 December 2026. The owner: "poros should be the fully autonomous trading/investing engine". It forms its own
views, and does not only trade inside a strategy that we set.

- **Models set, code executes:** "the output of models really just will be thesis, portfolio sizing, entry/exit
  parameters. execution needs to be a logic driven engine that just follows parameters set by the models".
- **No seat states a size,** as decision 2 says. A seat may state a conviction, which the sizing code reads.
- **Three stages,** "we can build it up gradually": the frame with rules in the seats (ledger, limits, fills,
  scorecard); a Researcher alone, which writes theses, trades nothing and is scored; then theses that drive trades, on
  paper, inside the limits.
- **Unchanged:** the hard limits, the score against SPY, and that only forward results count.
- **What this changes in earlier records:** M2 to M5 and the later phases give way to the three stages. So the Rust side
  comes in stage 1 (decisions 7 and 35), a model first takes a seat in stage 2 (decision 10), and the v1 done test of
  decision 29 is what proves stage 1.
- **Weighed:** the harness as the product, "the referee": Poros is there to score a strategy honestly, and is not itself
  what forms the views.
- **Why not:** the owner wants the engine itself to be the product. The honest score stays, as what makes its results
  believable.

---
status: active
amends: [2, 7, 10, 29, 35]
---

## 53. Poros is to be a fully autonomous engine, built in three stages

The owner decided on 31 December 2026 that Poros is to be a fully autonomous trading and investing engine. It forms its
own views, and does not only trade inside a strategy that we set.

- **Models set, code executes.** A model's output is a thesis, sizing, and entry and exit parameters. Execution is a
  logic-driven engine that only follows the parameters that the models set.
- **No seat states a size,** as decision 2 says. A seat may state a conviction, which the sizing code reads.
- **Three stages,** built up gradually, in this order:
  1. A Researcher alone, which writes theses and plans, trades nothing and is scored.
  2. The engine: ledger, limits, fills and the scorecard, in Rust, on [the joint](../joint.md). Deferred, not dropped.
  3. Plans drive trades, on paper, inside the limits.
- **The thinking side comes first,** and the execution engine after it. The thinking side is Python and the engine is
  Rust, and they meet only at Django's API.
- **Unchanged:** the hard limits, the score against SPY, and that only forward results count.
- **What this changes in earlier records:** M2 to M5 and the later phases give way to the three stages. So the engine's
  rules in Rust come in stage 2 (decisions 7 and 35), and a model first takes a seat in stage 1 (decision 10).
- **v1, and with it `1.0.0`,** is the whole engine ready to start its forward paper trading, after stage 3. The v1 done
  test of decision 29 now proves stage 2 only, and `1.0.0` no longer waits for that alone.
- **Weighed:** the harness as the product, a referee: Poros is there to score a strategy honestly, and is not itself
  what forms the views.
- **Why not:** the owner wants the engine itself to be the product. The honest score stays, as what makes its results
  believable.

---
status: active
areas: [dbt, core/poros/warehouse/universe]
---

## 55. Silver holds the members of the universes that it is told, and SPY is in one of benchmarks

Settled on 31 December 2026. SPY's prices were needed in `market_data.daily_prices`, which held the members of `sp-500`
alone. The Foreman, the agent who runs the work, picked the way and told the owner.

- **SPY is the one member of a second universe, `benchmarks`,** loaded from a file like any other. It is never a member of
  `sp-500`.
- **The model builds every universe that its variable names,** with one row for a security and day. No code names one.
- **The table does not say which universe a row is from.** Who wants only what may be traded asks
  `reference.universe_members`.

**Weighed, and why not:** building the prices of every security that has an ID. It is simpler, but it ties the size of the
table to the register, which may one day hold the whole market, and the table is built whole on every run.

**Cost:** that a security is in the price table no longer means that it may be traded. And SPY's prices are there only once
the file has been loaded, which is done by hand.

---
status: active
areas: [core/poros/warehouse/identity]
amended_by: [62]
---

## 43. Only plain shares on a main exchange are admitted, and an ETF by name

Settled on 30 December 2026. The owner had said that day that even a
wider universe would keep to standard shares, without over-the-counter ones, warrants, units and preferred shares, and also
that the design should generalise beyond the 500 names. The checks below were picked from that by the Foreman, the agent who runs the work, and are listed in full
in [identity](../identity.md#the-command).

- **The symbol list has to call a code Common Stock, on NYSE, NASDAQ, NYSE ARCA, NYSE MKT or BATS.** That leaves out
  over-the-counter shares, warrants, units and preferred shares, and names no index.
- **An ETF gets in only when the person names it as one.** That is how SPY does.
- **One FIGI on the code, and that FIGI on no other.** The rule of decision
  [41](041-poros-issues-its-own-security-ids.md) follows a security by its FIGI, so one without a clear FIGI would be
  flagged at once.
- **A missing CIK is no failure.** On 30 December 2026, 17% of the common stocks on NYSE and NASDAQ had none, and the rule
  does not use it.
- **From the newest mapping only, and after every older one is observed.** An admission from an older one can miss a
  rename.

**Weighed, and why not:**

- **Checks on the bars,** such as a bar on nearly every session and no unexplained jump in price: a first proposal had
  them. They say whether a history is good, not who a code is.
- **Refusing the whole list when one code fails:** one odd name would keep 499 good ones out.

**Cost:** the provider's own type is trusted, and the repository before this one, Argus, found delisted warrants that were
typed as Common Stock. A listed one with that mistake would get in when a person names it. A common stock without a FIGI,
about 2% on NYSE and NASDAQ, cannot be admitted by the command.

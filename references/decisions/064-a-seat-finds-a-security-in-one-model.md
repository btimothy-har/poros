---
status: active
areas: [dbt, core/poros/warehouse/raw, core/poros/warehouse/universe, airflow]
amends: [42, 47, 58]
---

## 64. A seat finds a security in one model of the admitted securities

Settled on 1 January 2027. A seat thinks in tickers and company names, and a plan and a lookup take our security ID. The
owner decided that the list is nothing new, only a way for a seat to read the admitted securities, that a seat searches by
ticker or by ID, and that the name is shown beside them, so that a seat sees which company it has. A ticker is renamed and
reused. How it works is in [silver](../silver.md#market_datasecurities).

- **`market_data.securities` is silver,** so the seat's and the engine's users read it, and no grant changed.
- **It is today's state only.** Nothing of it says what was known on an earlier day.

The agent who built it settled the rest, and the Foreman, the agent who runs the work, agreed or asked for it:

- **The symbol list is loaded into `eodhd_raw.symbols`,** and an odd value is left out of its row, as for splits in decision
  [58](058-an-odd-value-of-a-split-or-a-dividend-is-left-out.md). One odd name among 50,000 rows is no reason to refuse a list.
- **`daily` loads it in a task of its own.** Prices are what the score rests on, so a list that the loader refuses holds back
  this model and nothing else.
- **A fourth table is copied, `reference.securities`.** The table of codes cuts out the moments of doubt, so a code in doubt
  could not be told from a closed one.
- **While a code is in doubt, no name is shown.** What the list has under it may be another company's.
- **The list is the newest of the day that the register knows,** or before, as an admission pairs them. So the model never
  reads a newer list beside an older register, whatever started its build.

**Weighed, and why not:**

- **Showing the register alone, without a name.** Simpler, and a seat could not check that a reused ticker is the company it
  means.
- **The model in `reference`.** The seat's user would need a grant on the database, and would read the copied tables too.
- **The load going on past a refused list, and giving the signals of what it loaded.** Airflow gives a task's signals only
  when it ends well.
- **A second signal from the copy.** The pairing by day already keeps an old list and a new register apart.

**Cost:** when the day's ID mapping fails, the names are a day old. A day whose symbol list is refused leaves the model as it
was. The two loads of `daily` send the same record, which the alert for a day without a good run has to tell apart.

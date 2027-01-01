---
status: active
areas: [core/poros/warehouse/raw]
amends: [39]
amended_by: [64]
---

## 58. An odd value of a split or a dividend is left out, and its row is loaded

Settled on 31 December 2026. The first load of the whole history on the server refused 31 captures of dividends, of 5,737,
each for a single value such as a missing currency. That kept 18,129 rows out, and failed every later load, which the
models' DAGs wait for.

- **A row of splits or dividends is loaded even when a value cannot be typed.** Its column holds nothing, and the column
  `untyped` names the field and what was written. Nothing is made up, and the run's record counts such values.
- **A capture is still refused when it cannot be read as rows:** damaged files, a body that is not a list, a row that is
  not an object, or one with a field twice or one that is not known.
- **Bars stay as strict as they were.** A seat reads prices, and silver's checks rest on them.
- **The dates stay `Date`,** which holds 1970-01-01 to 2149-06-06. An earlier one is left out like any other odd value.

**Weighed, and why not:**

- **`Date32` for the dates,** which would type them from 1900: some odd dates are before 1900 too, so the rule is needed
  anyway. A date before 1970 in the captures that were refused is more likely a mistake than a fact, though that was not
  checked, and nothing reads these columns yet.
- **A zero, or 1970-01-01, in a column that cannot take null:** it would read as a fact. So those columns take null now.
- **The field's name alone:** what was written would then have to be found in landing, where a row has no number.

**Cost:** whoever reads splits or dividends has to take null in every field. A provider's change to a field's form no
longer fails the load: it shows only in the count of `load run`, which raises no alert. The two tables' changed columns
are rewritten once, at the first load or copy of the version that brings this.

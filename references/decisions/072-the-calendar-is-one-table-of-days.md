---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/raw, dbt, airflow]
---

## 72. The trading calendar is one table of days, checked against SPY

Settled on 1 January 2027. The owner decided that Poros needs a trading calendar before the data layer is called done, and
it comes from EODHD, as decision [27](027-the-trading-calendar-comes-from-eodhd.md) says. A day is New York's, as for a
claim's due day in decision [65](065-a-thesis-has-claims-that-another-seat-rules-on.md). How it works is in
[silver](../silver.md#market_datatrading_days).

The agent who built it settled the rest:

- **One request for the whole span,** from 2005 to the end of the eighth year ahead. 31 years in one request were not tried when this was decided, and [came whole since](../data-quality.md#the-whole-span-comes-in-one-answer):
  the width is one line, and a short answer fails a check.
- **The capture is today's state,** so the newest one is the calendar, and a late closure turns its day. The earlier ones
  stay in landing and bronze.
- **A year with fewer than 7 weekday holidays is not in the capture,** and no day of it counts as a session by default.
  Its days have a null `is_session`, and the years after the last full one are left out.
- **The regular close, 16:00 in New York, is ours,** and the provider's `TradingHours` are not loaded. They are today's
  hours, and its UTC ones are fixed.
- **Before a day can be called a known close, the capture has to list early closes in its year.** Otherwise 16:00 is
  assumed and the table says so.
- **The cross-check reads bronze,** which has the whole market's bars. Silver has SPY only once the universe of benchmarks
  is loaded.
- **It fails the build for a disagreement in the last 30 days that were captured, and warns for an older one.** A warning
  reaches nobody, so a fresh disagreement has to fail. Nobody can put an old one right, and a build that failed on it for
  good would hide the fresh ones.
- **The check prints the days itself,** since dbt only counts the rows of a failed check.
- **`daily` loads the calendar in a task of its own,** last, and gives its signals also when the load failed, as for the
  news. So a refused answer holds back no price, and the model is built from the captures that were loaded.

**Weighed, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| A table with a row for each day | A list of holidays alone, and code that works out the rest | Whoever reads it counts sessions with one query |
| No column that numbers the sessions | A running number | The two queries are short over some 11,000 rows |
| Early closes of the newest capture | Every early close that any capture ever listed | One capture is the calendar. **Cost:** a year that the provider stops listing becomes unknown again |
| A check that fails on an early close that cannot be read | Loading it in bronze as a time | Its form on real answers was not known when this was decided. Those [seen since](../data-quality.md#the-whole-span-comes-in-one-answer) are hours and minutes |

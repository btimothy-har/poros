---
status: active
areas: [core/poros/warehouse/identity, core/poros/warehouse/management, airflow]
amends: [43, 44, 45]
---

## 61. Every plain share is admitted each day, and a flag calls a person only for a member

Settled on 1 January 2027. The owner decided to pull admission and universe apart: every plain share gets a security ID by itself,
and the universes stay small. **Admitted means that we know who it is. A universe says what is priced, scored and tradable.** How it works is in
[identity](../identity.md#the-daily-admission).

- **This replaces "only selected securities get an ID"** of decision
  [44](044-the-universe-is-a-table-of-named-universes.md). Research can then be about any listed company, and nothing else grows.
- **`AMEX` joins the exchanges of decision [43](043-which-codes-may-be-admitted.md).** It is the exchange now called NYSE American, for
  smaller companies, and the provider lists it under two names, of which the check had only `NYSE MKT`. The other checks stay, and an ETF is still
  admitted only by name, by a person.
- **A code that fails is counted by reason, and is no error.** When somebody picked the names, a refusal was news. In a whole market some always fail.
- **The alert "A flag is open" asks for flags on members only,** in place of all, as decision
  [45](045-daily-follows-the-admitted-securities.md) had it. Any other flag still stands and holds its rows back.
- **`daily` has a task `admit`, between `observe` and `copy`,** so it has five tasks that work, and the alert for a day without a good run asks for five.

The agent who built it settled the rest:

- **The daily run admits at most 100 securities.** When there are more it admits none and fails, until somebody has looked and runs it by hand. So
  the first admission of the whole market never starts by itself. The ceiling stays afterwards, because IDs are for good and a list can be wrong.
- **One run is one change file,** with all its securities, in the order of their codes. So a run that is stopped leaves all of it or nothing, and the same lists give
  the same IDs. The format of the files is as it was.

**Weighed, and why not:**

| Instead of | Another way | Why not |
| --- | --- | --- |
| The ceiling | A setting that switches the daily admission on | It guards the first run alone, and the server's file has one more line to get right |
| The ceiling | Ending well when there are too many | Nobody would notice that nothing is admitted any more |
| One file for a run | One for each security, as before | A run that is stopped halfway would have given some of the IDs, and the next day's list could order the rest differently |
| The command counting the members | The register knowing universes | `universe` builds on `identity`, and never the other way |

**Cost:** until the first wide run by hand, `daily` ends as failed each day, although all but `admit` do their work. When a company gets a new
ticker and a new FIGI at once, the rule flags the old security, and the new code is admitted as another one the same day. So
joining the two is more work for a person than before. A company whose FIGI is gone keeps its ticker in the register until a person closes it, which
now holds for the whole market. Until then, a member that is renamed to such a ticker is flagged and not followed, which alerts a person, and a new listing under it gets
no ID, which is only counted. And a flag on a security that is in no universe can stand for long, because nobody is
called.

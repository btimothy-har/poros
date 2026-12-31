---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/providers, airflow]
amends: [22, 23, 24, 38]
amended_by: [42, 54]
---

## 40. Who is who is captured every day

The whole market's symbol list, symbol changes and ID mapping are landed once a day by `daily`, raw only. The owner, on
30 December 2026: "the design should be able to generalise outside the 500 names, imo", and to landing these three daily
with no table, no IDs and no rule: "yes go for 1/2".

- **Why now:** a ticker is not a company, and the provider only says who holds it today. A day that is not captured can
  never be had, and following a security from code to code (decision 41) needs the mapping of one day after another.
- **What this changes in decision 24:** it fetched no symbol lists and no symbol changes in v1, since the bars record
  which codes traded. They do not record who a code was. Nothing else of it changes: these three stop at landing.
- **In decision 23:** capture was single requests, each for a date or a ticker. Now a dataset can have no past, and one
  answer can be many pages. The list is still fixed, and a failure still fails the run, but it no longer stops all of
  it: neither the prices nor today's state keep the other from landing.
- **In decision 22:** a capture of many pages is many files under one manifest, of version 2. Captures of one response
  keep their layout and version 1.
- **In decision 38:** `daily` has six datasets and a cap of 200 requests. `backfill` is as it was.
- **All pages or nothing.** The pages wait in memory until the last one is there, and each is checked against the total
  that it names.

**Weighed, and why not:**

- **Writing each page as it arrives:** a failed try would leave pages that nothing ever reads, since the next try starts
  at the first page.
- **A manifest for each page:** then something else would have to say which pages make a whole.
- **A second task in `daily`:** the alert for a day without a good run would be content with whichever of the two went
  well.
- **Following the answer's link to the next page:** an address can hold the key.

**Cost:** a daily run takes about a quarter of an hour, where it took half a minute, and a retry can repeat the whole
mapping. Landing grows by about 113 files a day, and a reader has to look at `manifest_version`.

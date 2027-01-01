---
status: active
areas: [core/poros/warehouse/capture, core/poros/warehouse/providers, airflow]
amends: [23, 38, 40]
amended_by: [69]
---

## 54. The whole market's news is captured every day, with its full text

Settled on 31 December 2026. The owner asked for daily news capture to be built, with a
backfill for 2026, and thought that the full text should be stored. The Foreman, the agent who runs the work, set the frame, and the agent who did it chose what follows. How it works
is in [landing](../landing.md#news).

`news` is EODHD's `/news` without a ticker, one calendar day a capture. It stops at landing: nothing reads it yet.

- **A dataset goes by its own days.** Prices go by weekdays and news by calendar days, since news does not keep to sessions.
  `--last 10` and `--before-last 10` count the days of the dataset. So `daily` and `backfill` share one number, and no day is due
  in both.
- **Today so far is a capture of the same dataset and day.** A seat that decides in the morning needs the night's news, and only
  a capture made then shows what was known. The day lands again, whole, once it is over.
- **A past day counts as landed only when its first request was made after the day had ended in New York.** The manifest says
  when that was. So this morning's capture never makes tomorrow's run skip the day.
- **The pages are asked for in the order of entry,** so that what arrives meanwhile is added at the end. Newest first, each new
  article would push the others down, and one at the edge of a page would come twice.
- **A day that fills all ten pages fails,** since the provider serves no more than 10,000 articles of one answer, and nothing
  shows that there are no more. It does not stop the other days: otherwise it would block every older day of a backfill for good.
- **A day is only begun while ten requests are left.** The provider does not say how many pages a day has, so the cap would
  otherwise cut one in the middle, and the requests before it would be wasted.
- **Today's news comes before the ID mapping, and past news after it.** The mapping cannot be had tomorrow, so past news may never
  use up its requests.

**What this changes:** the fixed list of decision 23 has one more request, which names no ticker. In
decision 38 both jobs went by weekdays alone. In decision 40 a dataset had either a past or a today, and each page named a total.

**Weighed, and why not:**

- **The calendar days that the last 10 weekdays span,** 12 to 14 of them. One window for all, but a second rule for where it ends,
  and more requests at a first start.
- **A number of days of its own for news.** One more setting that two DAGs have to agree on.
- **A second dataset for today so far.** Two folders for one thing, and a dataset keeps one endpoint
  (decision [30](030-data-starts-around-2005-and-a-dataset-keeps-one-endpoint.md)).
- **Telling a whole day by the arrival in the file's name.** Wrong for a capture that runs past midnight.
- **A request for each member of the universe.** About 500 a day in place of 2 to 4, and only for today's members.

**Cost:**

- **After an outage of more than 10 calendar days,** news needs a backfill, where prices need one after 10 weekdays.
- **Most articles land twice,** once in today so far and once in the whole day. A reader has to know them again, without an ID.
- **An article that enters after its day was fetched whole is missed.** Whether that happens is
  [not checked](../data-quality.md#not-checked-yet).
- **Up to nine requests of a backfill's number are left over.**
- **The articles may not be passed on,** by the provider's terms. So none is ever in this repository.

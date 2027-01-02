# Data quality

What we have seen of EODHD's data, and what we have not checked. The samples are small, so **nothing here says that the data is complete or right.** So far the old splits and dividends that were looked for were all there, in a small sample of big names, compared with EODHD's own per-ticker histories. Smaller companies are not checked, and of all that is here, only FIGIs have been compared with a source outside EODHD.

## Adding to this page

Add what you learn in the same pull request. A finding goes under its dataset, or under [all datasets](#all-datasets), in this form:

```markdown
### What was seen, in one sentence

- **Seen:** the date of the check, and from how many sessions or names. Call a small sample small.
- **Detail:** the counts, codes and sessions. Leave the line out if there is nothing to add.
- **Means:** what it means for Poros. A consequence to keep in mind, not a decision.
```

- **No real value of a security:** no price, amount or volume. Say what was compared with what, and whether it matched.
- **A later check that changes a finding** changes it where it stands, and adds its date.
- **A doubt** goes under [not checked yet](#not-checked-yet). Once it is checked, it moves up as a finding.

The samples named below:

- **28 Dec 2026:** real captures of two sessions of bars (2005-01-03 and 2026-12-24) and three days of splits.
- **30 Dec 2026:** 18 real whole-market captures for sessions from 2005 to 2022, and ten per-ticker reference histories. All small.
- **30 Dec 2026, 144 sessions of bars:** 9 from 2005 to 2026, and 135 from June to December 2026, with 6.8 million rows.
- **30 Dec 2026, splits and dividends:** 15 captures of splits with 91 rows, for sessions from 2005 to 2026, and 7 of dividends with 1,383 rows, from 2005 to 2020. Small samples.
- **30 Dec 2026, who is who:** the whole US ID mapping, one symbol list, and the symbol changes of June 2022, 2025 and 2026. One snapshot, not a series.
- **1 Jan 2027, earnings calendar:** one request, for 2027-01-01 to 2027-03-31.
- **1 Jan 2027, exchange details:** five requests for `US`, looked at for their shapes and counts alone.
- **31 Dec 2026, news:** 12 requests without a ticker or with one, mostly for 28 and 29 Dec 2026. A very small sample. No text, title or link of an article is ever on this page.
- **Three whole ID mappings:** of 28 October, 15 November and 30 December 2026. The first two are from the archive of Argus, the repository before this one.
- **2 Jan 2027, dividends against the provider's own adjustment:** read on the server, counts only. The members' dividends in USD since 2015 whose `dividend` equals `unadjustedValue` and that have one amount in all captures: 14,363 events, 427 of them with more than 3 decimals.
- **1 Jan 2027, the first night of 0.9.0 on the server:** its first `daily`, the builds of all seven models, and one run of `poros adjusted`. Counts, days and sizes only.
- **2 Jan 2027, the run under 0.9.1:** one more run of `poros adjusted` on the server, then the build of the prices. For one member, its two series answers, a night apart, were read side by side. Also the provider's adjusted close over its close, in all 1.9 million price rows. Counts, days and ratios only.

## Flaws that the owner accepted

The owner decided on 1 Jan 2027 to live with these. They are about the past, and only forward results count: a backtest or
a replay proves mechanics, never edge. No one-off comparison with a second source is made.

| Flaw | Why it can be lived with |
| --- | --- |
| An old `close` under today's ticker [may be adjusted for a later spin-off](#close-is-not-always-the-traded-close) | It touches old days. A score starts from prices taken as the days pass |
| Old rows are [tied to a security by today's ticker](#a-renamed-company-is-under-todays-code-in-old-days-and-can-be-there-twice), so an old day can hold another company, or [one that did not exist yet](#a-row-can-stand-for-a-security-that-did-not-exist-that-day) | A new day is captured as it happens, under the code of that day |
| Only today's 500 members of the S&P 500 have history, so companies that left are missing | It flatters a replay, which is never read as edge |
| `volume` is [adjusted for later splits](#prices-are-json-numbers-and-volume-is-adjusted-for-later-splits) and has decimals | An old volume is not what was traded that day. It is read as a size, not as an exact count |
| No price was compared with a second source | Silver's checks catch a price that is plainly broken. A wrong one that looks right is the accepted risk |
| Splits have no history: the server had [10 captures of them](#a-few-rows-lack-a-currency-or-have-a-date-before-1970) after the first load of the whole history | A split from now on is captured on its day |

## All datasets

### The whole-market files reach back to 2005

- **Seen:** 28 Dec 2026, one session of bars.
- **Detail:** 2005-01-03 is served: 19,139 rows, 2.9 MB, 0.43 MB in gzip. For comparison, 2026-12-24 has 49,218 rows, 7.4 MB, 1.0 MB in gzip.
- **Means:** history can come through the daily request (decision [30](decisions/030-data-starts-around-2005-and-a-dataset-keeps-one-endpoint.md)). It says nothing about how complete an old file is.

### A whole-market request costs 100 call units

- **Seen:** 28 and 30 Dec 2026, for bars, splits and dividends.
- **Detail:** a per-ticker split or dividend history costs 1 unit. The symbol list, the symbol changes and a page of the ID mapping cost about 1 each, as far as the counter showed while a backfill was spending beside them. A request for [news](#news) costs 5.
- **Means:** filling history spends the allowance by the session, not by the name.

### Every value of the datasets that 0.9.0 loads could be read

- **Seen:** 1 Jan 2027, on the server, the first load of the news, the symbol changes, the earnings calendar, the economic events and the exchange details.
- **Detail:** [`untyped`](bronze.md#a-value-that-cannot-be-typed) is empty in every new raw table.
- **Means:** the loaders, written from a few real answers, fit all that had landed until then.

## Bars

### Members lack 4 sessions since 2005

- **Seen:** 1 Jan 2027, on the server under release 0.8.0, after the daily run, counts only: 1,886,462 rows of `market_data.daily_prices`, 504 securities, from 2005-01-03 to 2026-12-31.
- **Detail:** 4 gaps, all of one security: 2 in 2006, 1 in 2020 and 1 in 2023. None after a security's last row. **The same under 0.9.0,** later that night, by the calendar: `market_data.price_gaps` has 4 rows, all of one security, the newest 1,301 days old. For the first count SPY's days were taken as the sessions, by this query, whose row of year 0 is the whole history:

  ```sql
  WITH
  sessions AS (
      SELECT DISTINCT date AS day FROM market_data.daily_prices
      WHERE security_id IN (SELECT security_id FROM reference.universe_members WHERE universe = 'benchmarks')
  ),
  members AS (
      SELECT security_id, day_since, day_until FROM reference.universe_members
      WHERE universe IN ('sp-500', 'benchmarks')
  ),
  spans AS (
      SELECT security_id, min(date) AS first_day, max(date) AS last_row
      FROM market_data.daily_prices GROUP BY security_id
  ),
  expected AS (
      SELECT DISTINCT spans.security_id AS security_id, sessions.day AS day, sessions.day > spans.last_row AS at_the_end
      FROM spans
      CROSS JOIN sessions
      JOIN members ON members.security_id = spans.security_id
      WHERE sessions.day >= spans.first_day
          AND members.day_since <= sessions.day AND sessions.day < members.day_until
          AND (sessions.day <= spans.last_row OR spans.security_id IN (
              SELECT security_id FROM members
              WHERE day_since <= (SELECT max(day) FROM sessions) AND (SELECT max(day) FROM sessions) < day_until
          ))
  )
  SELECT
      toYear(day) AS year,
      count() AS gaps,
      countIf(at_the_end) AS after_the_last_row,
      uniqExact(security_id) AS securities,
      uniqExact(day) AS sessions_with_a_gap
  FROM expected
  WHERE (security_id, day) NOT IN (SELECT security_id, date FROM market_data.daily_prices)
  GROUP BY year WITH ROLLUP
  ORDER BY year
  FORMAT PrettyCompactMonoBlock
  ```

- **Means:** a member's history is all but whole between its first row and its last. A gap of SPY itself cannot be seen by the query, and [there is none](#the-calendar-agrees-with-spys-prices-on-every-day). From here on [`market_data.price_gaps`](silver.md#market_dataprice_gaps) counts them by the calendar.

### A reused ticker removes the old company from old days

- **Seen:** 28 Dec 2026, two sessions; 30 Dec 2026, a few names looked for in sessions from 2005 to 2022.
- **Detail:** a name delisted since is in an old day under its last code, unless the ticker was reused later. Missing from every old bars file looked at: Sprint (S), the old Dell, the old GM, Wachovia (WB) and Sun (JAVA). There: Lehman, Merrill, Yahoo, Kodak and Motorola (MOT). Freddie Mac is there as FMCC, not FRE. Neither file of 28 Dec has an `_old` code.
- **Means:** for the universe, an old day's file is not the list of all that traded then, so a universe or a replay built from it leaves out some companies that are gone. For silver, a missing row does not show that a company did not trade, and a code alone does not say which company it was.

### A renamed company is under today's code in old days, and can be there twice

- **Seen:** 28 Dec 2026, two sessions; 30 Dec 2026, a few names.
- **Detail:** it is under today's code, and sometimes under its old code as well. On 2012-06-15 both RTX and UTX are there, with different closes. META, BKNG and GOOGL are there under today's code before their renames, and FB and PCLN are not.
- **Means:** for the universe, one company can show up as two codes, and an old day can hold a member under a code it did not have then. For silver, which keeps one row for each security and session, two rows can stand for one security and disagree.

### `close` is not always the traded close

- **Seen:** 30 Dec 2026, one name: RTX beside UTX on 2012-06-15.
- **Detail:** the row under today's code looks adjusted for later spin-offs. That is a reading of the two rows, and how often it happens is not known.
- **Means:** a `close` in an old day may carry what happened after that day, which matters wherever a seat or a score needs the price as it was.
- **2 Jan 2027:** the provider was seen to [rewrite the old closes of a member](#the-provider-changes-old-days-between-two-fetches-the-close-too) from one night to the next.

### Old closes matched the known ones, where compared

- **Seen:** 30 Dec 2026, four closes of three names, a very small sample.
- **Detail:** AAPL on 2008-09-12, SPY on 2016-06-15 and 2019-06-14, and MSFT on 2012-06-15, each compared with a close known from memory, not with a second source.
- **Means:** old files are not plainly wrong for big names. It does not show this for other names or sessions.

### A row can stand for a security that did not exist that day

- **Seen:** 30 Dec 2026, one name.
- **Detail:** on 2012-06-15 there is a row for GOOG, though that share class first traded in April 2014. Its close is all but the same as GOOGL's.
- **Means:** for the universe and for silver, a row in an old day does not show that the security was trading then.

### Old days have fewer rows

- **Seen:** 28 and 30 Dec 2026, one session in each of six years.
- **Detail:**

  | Session | Rows |
  | --- | --- |
  | 2005-01-03 | 19,139 |
  | 2008-09-12 | 26,100 |
  | 2012-06-15 | 33,531 |
  | 2016-06-15 | 45,424 |
  | 2019-06-14 | 46,441 |
  | 2026-12-24 | 49,218 |

- **Means:** a row count is only to be judged against sessions near it in time. Whether the smaller files have gaps is not known.

### Many rows have no volume, and a few have no positive close

- **Seen:** 30 Dec 2026, the bars files looked at.
- **Detail:** more than half the rows of every file have volume 0 or none. No close, or one of 0 or less, is in 2 rows in 2005 and 453 in 2026. In the 144 sessions of 30 Dec 2026, none of the six numbers was null.
- **Means:** a row is not proof of a trade or of a usable price.

### A row has nine fields, and no name or type

- **Seen:** 28 Dec 2026, two sessions; 30 Dec 2026, 144 sessions.
- **Detail:** code, exchange short name, date, open, high, low, close, adjusted close, volume. In all of the 144 sessions every row had exactly these nine and carried the date that was asked for, code, exchange and date were never null or empty, and the longest code had 12 characters.
- **Means:** a loader can refuse a field it does not know. The file cannot say what kind of security a code is.

### Prices are JSON numbers, and volume is adjusted for later splits

- **Seen:** 28 Dec 2026, two sessions.
- **Detail:** prices are not strings. Volume is adjusted as of the day of the fetch, and can have decimals.
- **Means:** prices have to be parsed as exact decimals from the numbers. The same session fetched on two days can differ in volume, [and in its prices](#the-provider-changes-old-days-between-two-fetches-the-close-too), and an old volume carries later splits.

### The numbers are short, and never have an exponent

- **Seen:** 30 Dec 2026, 144 sessions.
- **Detail:** prices have at most 6 digits before the point and 4 after, and volume at most 10 and 2. None came as a string.
- **Means:** all of them fit bronze's `Decimal(38, 18)` with much room.

### `adjusted_close` can be negative

- **Seen:** 30 Dec 2026, 144 sessions.
- **Detail:** 17 rows, all in sessions from June to December 2026.
- **Means:** bronze keeps them as they are, and so does silver's `provider_adjusted_close`. [Our own](silver.md#the-adjusted-close) starts from it only for old rows, and a check refuses one that is not above zero.

### `adjusted_close` is right only up to the day it was fetched

- **Seen:** 1 Jan 2027, by what the column is: the provider adjusts at the moment of the answer, and a row that we hold does not change.
- **Detail:** after a split or a dividend, rows fetched before it and after it no longer line up in that column, and nothing in them says so.
- **Means:** **fixed in silver** since decision [74](decisions/074-the-adjusted-close-is-our-own.md): `adjusted_close` there is ours and is made new each day, and the provider's is beside it. What stays:
  - **An event that the provider posts late.** A day's splits and dividends are asked for once, on the day after or soon after, and `--missing` does not ask again. One that the provider adds to a day later is missing from ours until somebody captures that day again with `--session`.
  - **A day whose splits or dividends were never captured,** as after more than 10 weekdays without a daily run. Nothing in ClickHouse tells such a day from one without an event.
  - **What is neither a split nor a dividend,** such as a spin-off. Whether the provider sends one as either is not known.
  - **An error in the provider's value** on the day of the fetch, which an old row starts from. [One was seen over a spin-off](#the-providers-adjusted-close-can-go-the-wrong-way-over-a-spin-off).

### The provider's adjusted close can go the wrong way over a spin-off

- **Seen:** 2 Jan 2027, one member and one day in 2015, in the [series](landing.md#the-price-series-of-one-security) that the provider gave on 1 Jan. Our rows, fetched on 30 Dec, hold the same.
- **Detail:** the company spun off a part of itself that day. The close, as traded, fell by about 13% from the day before, and the adjusted close by about 24%. So the adjustment went the wrong way, and the adjusted series shows a large loss on a day when a holder lost nothing. In our rows the adjusted close before that day is too high by 30 to 43%.
- **Means:** returns across such a day are wrong in `provider_adjusted_close`, and in [our `adjusted_close`](silver.md#the-adjusted-close) of an old row, which starts from it. **Nothing is corrected yet,** and how a correction gets in is not decided.

### The provider changes old days between two fetches, the close too

- **Seen:** 2 Jan 2027, the same member, its series of 1 and of 2 Jan held against each other.
- **Detail:** in the second, the adjusted close is all but continuous over the day of the spin-off, within 0.4%. The provider reached that by scaling its **close** before the day by about 0.77, the square of the wrong step. So the close of those days is no longer as traded: of 2,674 closes only 39 still have whole cents. Open, high, low and volume changed too.
- **Means:** a fetch is what the provider said that day, of the adjusted close and of every other number of an old day. Two fetches of one day can differ, and a later one need not be nearer to what was traded. Our rows hold the first state.

### A comparison with the provider cannot find an error that both have

- **Seen:** 1 and 2 Jan 2027, the same member, in two runs of [`poros adjusted`](silver.md#the-comparison-with-the-providers-own-series).
- **Detail:** on 1 Jan it agreed on every day, while ours and the provider's were both wrong. On 2 Jan, after the provider had changed its series, it differed on 1,626 of 4,486 days, all before that day in 2015, by up to 43%.
- **Means:** an agreement says that we and the provider reckon alike. It is no evidence that a number is right, and a member that agrees today can differ tomorrow.

### The adjusted close over the close falls where no reverse split explains it

- **Seen:** 2 Jan 2027, all 1.9 million price rows, `provider_adjusted_close` over `close` from one session to the next.
- **Detail:** splits and dividends alone never make that ratio fall, unless shares were merged (a reverse split). It falls by more than 2% on 15 days, in 15 securities. Ten are taken for reverse splits. Nine are falls by a round fraction: a half, a third, a fifth, an eighth, a tenth or a twentieth. The tenth is a fall to about a quarter, which is no round fraction, and its size fits a reverse split with a spin-off on the same day, adjusted the right way. Five are not, each on one day between 2007 and 2026, the member above among them. Another of the five is the security with [the one differing day in 2020](#the-comparison-left-three-securities-in-doubt), and the fall is on the day after it. Six more days fall by 0.5 to 2%.
- **Means:** the test needs no answer from the provider, so it can find what the comparison cannot. It says where to look, and not that the value is wrong. A check of this kind is not built.
- **Not checked:**
  - What the whole-market daily request gives now for the old days that changed.
  - Of the five, the four besides the member above: whether each is a spin-off, and whether the provider has changed those days.
  - The six smaller falls.
  - Whether the ten are reverse splits. That is read from the size of the fall alone, and none was held against a list of splits.
  - Securities that are not members.

### The provider applies some dividends days after their ex-day

- **Seen:** 1 Jan 2027, on the server, counts only: members with an ex-day in the last days of December 2026. A very small sample.
- **Detail:** whether the provider's `adjusted_close` of a session before the ex-day was adjusted for that dividend:

  | The row's session | Fetched, New York time | Adjusted already |
  | --- | --- | --- |
  | The day before the ex-day | 08:00 on the ex-day | 1 of 2 |
  | The day before the ex-day | 06:26 on the ex-day | 8 of 18 |
  | Two days before the ex-day | 08:00 on the day before it | 0 of 18 |
  | Before the ex-day | 22:18 on the ex-day | 2 of 2 |

- **Later the same day,** in the whole table of prices: of 17 members with an ex-day from 23 to 29 Dec, the provider's value of 21 Dec, fetched by 30 Dec, held the dividend for 16. For one, with its ex-day on 24 Dec, it did not, six days after. The provider has taken it up since: its own series held it on that day when [the comparison](#the-comparison-left-three-securities-in-doubt) asked, on 1 Jan.
- **Ours and the provider's reckon alike:** for 501 of 504 members, the adjusted close over the close of 21 Dec, from the provider's value, and of 22 Dec, from the close, agree to better than 1 in 100,000. Of the three others, one is the dividend above, one a dividend of the day of the fetch, and one has its ex-day on 22 Dec, where the two have to differ.
- **Means:** the moment of a fetch does not say what the value holds, for an event of that day or of some days before. So a fresh row of ours starts from its own close, and for the history [each such event is in doubt](silver.md#an-event-in-doubt) until it is settled. No member had a split in these days, so how the provider times one was not seen.

### The comparison left three securities in doubt

- **Seen:** 1 Jan 2027, on the server, one run of [`poros adjusted`](silver.md#the-comparison-with-the-providers-own-series) over the 80 securities with an event since 15 Dec 2026.
- **Detail:** it settled 59 events. Before it, 180,453 rows of 62 securities said `provider_in_doubt`, and after the next build 13,639 rows of 3. No adjusted close was missing or at zero. The three, each with one event:
  - **The benchmark's:** the provider's step at the ex-day differs from our factor by less than one part in a million, which was more than the command allowed for rounding. The provider's value holds the event. **Explained and settled on 2 Jan 2027:** the step is that of [the dividend rounded to 3 decimals](#the-provider-can-adjust-by-a-fresh-dividend-rounded-to-3-decimals), to nine digits, and the command allows for it since.
  - **A step on another day:** the provider's series steps one session before the day that its own dividend feed gives.
  - **No one moment fits:** of the days that were fetched within one minute on 30 Dec, the one before the weekend held the event and the one after it did not. The provider's own series holds it on that day now, so ours differs there by 0.20%.
- **One more difference,** of a security that is not in doubt: one day in 2020, by 0.10%. The bulk value of that day is unlike its neighbours'.
- **Means:** the provider's whole-market answers of two days, fetched in the same minute, need not hold the same events. And its dividend feed and its adjusted series can disagree on the day. **What becomes of the three,** as the owner decided on 2 Jan 2027: the benchmark's event is left to the next run of the command, which has settled it since, as below. The other two stay in doubt as they are, and no answer is written by hand. Their old rows say `provider_in_doubt`.
- **The next run, 2 Jan 2027,** under 0.9.1, over the same 80 securities: 60 events settled. The benchmark's is one, and it agrees on every day. After the build 8,114 rows of 2 securities say `provider_in_doubt`, and no row lacks an adjusted close. Three securities differ and not two: the third agreed the evening before, and [the provider had changed its series since](#a-comparison-with-the-provider-cannot-find-an-error-that-both-have).

### The provider can adjust by a fresh dividend rounded to 3 decimals

- **Seen:** 2 Jan 2027, [14,363 dividends of the members](#adding-to-this-page) since 2015. The provider's step at the ex-day was held against the one that the full amount makes, and the one that the amount rounded to 3 decimals makes.
- **Detail:** the events with more than 3 decimals where the two can be told apart:

  | Ex-day | Events | Fit the full amount | Fit the rounded one | Fit neither |
  | --- | --- | --- | --- | --- |
  | 2015 to September 2026 | 350 | 350 | 0 | 0 |
  | October to December 2026 | 14 | 6 | 3 | 5 |

  The benchmark's event of December 2026 fits the rounded amount, and its 5 earlier ones that can tell fit the full one. The method holds: of the 13,936 events with 3 decimals or fewer, 13,922 fit.
- **Means:** the provider's adjustment of a fresh dividend looks provisional, and comes to the full amount within about three months. That is read from events of different ages, and no single one was watched as it changed. So our own arithmetic stays on the full amount, and [the comparison](silver.md#a-fresh-dividend-rounded-to-3-decimals) allows for the rounded one. The 5 that fit neither are not explained.

### A holiday is not empty, but had no row of a member

- **Seen:** 28 Dec 2026, one holiday; 31 Dec 2026, the 1,041 sessions from 6 Dec 2022 to 28 Dec 2026 that the server had loaded, for the 503 codes of the S&P 500 list.
- **Detail:** 25 Dec 2026 had 3,675 rows, against about 49,000 on a trading day. On 28 of the 1,041 sessions fewer than 400 of the 503 codes had a row, and on each of those none had one. Most of these files hold 1 or 2 rows, and that of 25 Dec 2026 had 3,065 when it was counted again.
- **Means:** a file with rows does not show that the market traded. Silver's prices are not left out by a calendar, and in these years get no row for a holiday. Counted later that day over all loaded days since 3 Jan 2005, for 504 codes: 54 days have no row of a member, and no day has some but under 90% of its year's usual number.

### The members' prices held together since 2005

- **Seen:** 31 Dec 2026, 925 sessions from 14 Apr 2023 to 28 Dec 2026, for the 503 codes of the S&P 500 list and SPY: 461,454 rows.
- **Detail:** no open, high, low or close was missing, zero or negative. No high was below the low, the open or the close, and no low above the open or the close. No adjusted close was missing or zero. No code was twice in one capture. The volume was never missing or negative, zero in 2 rows, and had decimals in 3,149. About 493 to 501 of the 503 codes have a row on a session, fewer in the older years. From 6 Dec 2022 on, each of the 503 codes' rows had its session as its date.
- **The whole history:** 31 Dec 2026, over the rows of today's 504 codes, 2,504,993 rows in 5,532 sessions from 3 Jan 2005. No open, high, low or close was missing, zero or negative, no high was below the low, the open or the close, no low above the open or the close, no volume negative, and no code twice in one capture. The volume was zero in 79 rows and had decimals in 47,147. Counted by code and not by security ID, so in an old year a code can stand for [another company or one that did not exist yet](#a-row-can-stand-for-a-security-that-did-not-exist-that-day).
- **Means:** none of [silver's checks](silver.md#what-is-checked) found anything, by code. A zero volume and one with decimals are real.

## Splits

### Known old splits were all there, with the right ratio

- **Seen:** 30 Dec 2026, eight splits of six companies on seven sessions from 2005 to 2022, a small sample of big names.
- **Detail:** AAPL (three), C, KO, NFLX, TSLA and GOOGL, compared with EODHD's per-ticker history. The ratios are also the publicly known ones. The ratio is text, such as `2.000000/1.000000`.
- **Means:** the worry that split history is spotty did not show in this sample. It is not evidence for smaller companies.

### A day holds a handful of rows

- **Seen:** 28 and 30 Dec 2026, a few days.
- **Detail:** the fields are `code`, `date`, `exchange` and `split`. A day had 5 to 15 rows, and a day without a split is `[]`.
- **Means:** an empty list is an answer, not a failure.

### Every row has four texts, and about a quarter of the days sampled are empty

- **Seen:** 30 Dec 2026, 15 captures of splits.
- **Detail:** every row had exactly `code`, `date`, `exchange` and `split`, all text, none null or empty. `split` was always digits, a point, six digits, a slash, and the same again, with at most 5 digits before a point. `date` was always the session. 4 of the 15 captures were `[]`.
- **Means:** bronze keeps the ratio as text. An empty capture is read again by each load, since it leaves no row.

## Dividends

### Amounts are short texts, never null

- **Seen:** 30 Dec 2026, 7 captures with 1,383 rows, and one session of December 2026 with 2,152 rows.
- **Detail:** none of the 3,535 rows lacked `dividend`, `unadjustedValue`, `code`, `exchange`, `date` or `currency`. In the 1,383, every row had exactly the ten fields of [landing](landing.md#a-dividend), `dividend` had at most 5 digits before the point and 5 after, `unadjustedValue` 3 and 10, none was negative, `currency` had 3 letters and `date` was the session. Each date that was there had the form `YYYY-MM-DD`. Whether each is a real day was not checked.
- **On 1 Jan 2027,** in the 4,191 rows on the server for the days since 22 Dec 2026, `date` was the session in each.
- **Means:** the amounts fit bronze's `Decimal(38, 18)` with much room, and the session asked for is the ex-day.

### Known old payments were all there

- **Seen:** 30 Dec 2026, ten payments of three companies from 2005 to 2020, a small sample of big names.
- **Detail:** MSFT three (2005, 2008, 2011), XOM three (2014, 2017, 2019) and AAPL four (2014, 2017, 2019, 2020), compared with EODHD's per-ticker dividend history. `dividend` is the split-adjusted amount and `unadjustedValue` the amount as paid, and both matched.
- **Means:** what was paid at the time is `unadjustedValue`. This shows that two endpoints of the provider agree, not that either is right against an outside source, nor that old days are complete.

### Old days have far fewer rows

- **Seen:** 30 Dec 2026, a few sessions.
- **Detail:**

  | Session | Rows |
  | --- | --- |
  | 2005-02-15 | 84 |
  | 2008-11-18 | 84 |
  | 2011-11-15 | 134 |
  | 2014-02-06 | 143 |
  | 2017-11-10 | 201 |
  | 2019-05-10 | 439 |
  | 2020-08-07 | 298 |
  | 2026-12-15 | 2,152 |

- **Means:** not known whether the old market paid fewer or rows are missing.

### Dates and period are often null, far less in old days

- **Seen:** 30 Dec 2026, one session of December 2026, and 7 captures of 2005 to 2020 with 1,383 rows.
- **Detail:** in the session of December 2026, `declarationDate` and `period` were null in about four rows of five, `recordDate` and `paymentDate` in about half. In the 1,383 rows, `declarationDate` was null in 282, `recordDate` in 67, `paymentDate` in 66 and `period` in 73. `period` was `Quarterly`, `Monthly`, `Other`, `Semiannual`, `Annual`, and `SemiAnnual` in 10 rows.
- **Means:** nothing can count on any of the four being there, and one period can be written two ways.

### A few rows lack a currency or have a date before 1970

- **Seen:** 31 Dec 2026, the first load of the whole history on the server: 5,737 captures of dividends, and 10 of splits.
- **Detail:** 31 captures of dividends, with 18,129 rows, were refused by the loader of 0.5.0. In them, `currency` was null in 9 rows. 41 dates had the form `YYYY-MM-DD` and a year before 1970, 8 of them before 1900, in `declarationDate`, `recordDate` and once `paymentDate`. The 77 rows of splits loaded without a refusal.
- **Means:** a dividend's currency and dates can't be counted on. Since decision [58](decisions/058-an-odd-value-of-a-split-or-a-dividend-is-left-out.md) such a row is loaded without the value. A date that is wrong but falls after 1970 is not caught.

## Symbol list

### It names what is listed today, and mostly without an ISIN

- **Seen:** 30 Dec 2026, one list.
- **Detail:** 50,190 codes, each with a name, country, exchange, currency and type. The types: 20,556 FUND, 17,549 Common Stock, 5,978 ETF, 4,716 Mutual Fund, and the rest others. Of 5,570 common stocks on NYSE and NASDAQ, 1,221 have an ISIN. Of 30 big names, none has one.
- **Means:** an ISIN cannot be what tells securities apart. A reused ticker carries its new holder's name: S is SentinelOne.

### One exchange has two names

- **Seen:** 1 Jan 2027, one list.
- **Detail:** the exchange now called NYSE American is `AMEX` for 237 common stocks, and `NYSE MKT` for 17.
- **Means:** a check that names an exchange needs both.

### A common stock on a main exchange can be a warrant or a temporary ticker

- **Seen:** 1 Jan 2027, the three newcomers that were admitted that day. A very small sample.
- **Detail:** all three were typed `Common Stock`. One had the ticker of a company that had just been renamed, with a fifth letter `W`, as a warrant has. Another had a fifth letter `D`, as a ticker has for a while after a corporate action.
- **Means:** [an admission](identity.md#admitting-a-security) gives such a code a security ID, so admitted is not the same as a plain share. A universe has to be chosen by more than type and exchange.

## ID mapping

### It repeats rows, always with the same values

- **Seen:** 30 Dec 2026, the whole US mapping.
- **Detail:** 110,805 rows for 100,836 symbols, live and delisted. 6,502 symbols come more than once.
- **Means:** rows cannot be counted as symbols.

### FIGI is there for most symbols, and unique both ways

- **Seen:** 30 Dec 2026, the whole US mapping.
- **Detail:** of the 100,836 symbols, 69,891 have a FIGI, 38,309 a CIK, 26,234 an LEI, 5,619 an ISIN and 483 a CUSIP. No symbol has two FIGIs, and no FIGI is on two symbols. GOOGL and GOOG have different FIGIs and the same CIK. Of 2,064 symbols with `_old`, 116 have a FIGI.
- **Means:** FIGI looks like the key of a share class, and CIK that of a company. Most `_old` codes have no FIGI.

### Nearly all real stocks have a FIGI

- **Seen:** 30 Dec 2026, the mapping against that day's symbol list.
- **Detail:**

  | Kind | Codes | With FIGI | With CIK |
  | --- | --- | --- | --- |
  | Common stock, NYSE and NASDAQ | 5,570 | 98.1% | 82.6% |
  | Common stock, other exchanges | 307 | 97.7% | 67.8% |
  | Common stock, OTC | 11,672 | 96.5% | 50.6% |
  | ETF | 5,978 | 99.4% | 1.9% |
  | Funds | 25,272 | 96.4% | 0.1% |
  | Preferred, warrant, unit, notes | 1,391 | 54.4% | 49.9% |

  Of the 500 NYSE and NASDAQ common stocks with the most money traded on 2026-12-24, all have a FIGI and 495 a CIK.
- **Means:** coverage is good where Poros trades, and poor for warrants, units and the like.

### A mapping can have an empty text where another has null

- **Seen:** 30 Dec 2026, in the three whole mappings, by kind of value.
- **Detail:** the empty texts:

  | Mapping | Rows | Empty `figi` | Empty `cik` | Empty `cusip` |
  | --- | --- | --- | --- | --- |
  | 28 Oct 2026 | 110,367 | 0 | 1 | 5 |
  | 15 Nov 2026 | 110,503 | 0 | 0 | 3 |
  | 30 Dec 2026 | 110,805 | 0 | 0 | 0 |

  No field was ever missing, every symbol ended in `.US`, no value had spaces around it, and none was of another kind than text or null.
- **Means:** an empty text is read as none ([identity](identity.md#observing)), so that one row doesn't cost a whole day's mapping. For a FIGI, the worst that follows is a flag on one security.

### A FIGI can be out of date

- **Seen:** 30 Dec 2026, the 500 most traded common stocks, compared with OpenFIGI's public service.
- **Detail:** 497 belong to the same ticker there. For RKLB, LH and OKE, EODHD's FIGI is one that OpenFIGI shows under a retired placeholder: the company got a new one without a rename.
- **Means:** a FIGI that stays the same does not prove that nothing changed, and one that changes does not prove another company.

## Symbol changes

### After a rename the new code usually has the FIGI, but not always

- **Seen:** 30 Dec 2026, the 336 renames of 2026 against that day's mapping. The 291 of 2025 look the same.
- **Detail:** for 252 the new code has a FIGI, and the old code is still there without one. For 35 the new code has one and the old code is gone. For 21 the new code has none, for 21 the two codes have different ones, and 7 new codes are not in the mapping. Of 303 FIGIs of new codes, OpenFIGI has 298 under the same ticker.
- **Means:** the new code has a FIGI in about 85% of renames. One snapshot does not show that it is the old code's. Over two months it had moved to the new code in 42 of 62 renames (decision [41](decisions/041-poros-issues-its-own-security-ids.md)). The rest need a person.

### Known renames are there

- **Seen:** 30 Dec 2026, June 2022, a very small sample.
- **Detail:** 13 rows, FB to META among them, effective 2022-06-09.
- **Means:** nothing about how complete the history is.

## Earnings calendar

### A window of three months came in one answer

- **Seen:** 1 Jan 2027, one request.
- **Detail:** one JSON object with `type`, `description`, `from`, `to` and `earnings`, without pages: 23,603 rows, 4.3 MB, 160 KB in gzip. 2,971 rows have a code that ends in `.US`.
- **Means:** nothing shows that this was all of the window. The [capture](landing.md#the-earnings-calendar) asks for 150 days, [which came whole](#the-window-of-150-days-came-whole).

### The window of 150 days came whole

- **Seen:** 1 Jan 2027, the answer to the server's own capture, its shape and counts alone.
- **Detail:** one object with `type`, `description`, `from`, `to` and `earnings`, from 2026-12-02 to 2027-05-01, 188 KB in gzip: 26,865 rows, 3,370 of them with a code that ends in `.US`, each with exactly nine keys. `actual`, `estimate`, `difference` and `percent` are JSON numbers or null, and `actual` is there in 690 rows, `estimate` in 16,781. `before_after_market` is `BeforeMarket`, `AfterMarket` or null, the last in 1,296. `currency` is null in all but 148 rows.
- **In the model,** built that night from this capture: 3,084 rows for 2,994 of our securities, with report days from 2 Dec 2026 to 21 Apr 2027.
- **Means:** the window that the capture asks for is answered in one.

### A row often has no estimate and no time of day

- **Seen:** 1 Jan 2027, the same answer.
- **Detail:** `before_after_market` and `estimate` are missing on many rows. The provider's page says that `difference` is 0 when the estimate is missing, and names no field for a confirmed day.
- **Means:** a `difference` of 0 does not show that the estimate was met, and a report day may still move.

## Economic events

Seen in two real answers for the United States, 1 Jan 2027, with `limit=1000`. Both answered with a plain list of objects,
about 240 KB and 200 KB. Only their shape and counts were looked at, and the hours of a few releases. Then, the same day, in the
first capture on the server, by counts.

### A month has a few hundred releases, most without an estimate

- **Seen:** 1 Jan 2027, December 2026.
- **Detail:** 636 rows of 288 different names, much of it small, such as weekly export sales and bill auctions. `actual` was there in 620, `estimate` in 133. Numbers are JSON numbers, whole or with a point, or null.
- **Means:** a release without an estimate is the usual one, and the name alone does not say what matters.

### The window of the capture has more than one page, and the second one works

- **Seen:** 1 Jan 2027, the server's first capture, from 30 days back to 60 ahead.
- **Detail:** 1,154 rows with 302 names, and each `id` once. `actual` is there in 601, `estimate` in 143.
- **Means:** an answer of more than 1,000 rows goes on at `offset`, as the provider's page says. The window is well below the 2,000 rows at which [the capture fails](landing.md#economic-events).

### The schedule ends about six weeks ahead

- **Seen:** 1 Jan 2027, a year ahead asked for.
- **Detail:** 534 rows for January 2027, 5 for February, and none later.
- **Means:** what is due is known about a month ahead. A date that is further off is not in the calendar yet, which does not say that nothing is due.

### A release's date names no time zone

- **Seen:** 1 Jan 2027, the same answers.
- **Detail:** `date` is a day and a time of day, as `YYYY-MM-DD HH:MM:SS`. Releases whose hour is public, at 08:30 and at 16:30 in New York, were written five hours later. In winter that is UTC. In the model on the server the consumer price releases stand at 08:30 in New York, also seen in winter only.
- **Means:** UTC fits what was seen, and [the model](silver.md#the-time-zone-is-assumed) takes it to be that. A day in summer was not seen: there UTC is four hours later, and a clock that stays at five would be an hour off.

## Exchange details

### The calendar reaches far, its early closes do not

- **Seen:** 1 Jan 2027, five requests with windows of up to 12 years.
- **Detail:** holidays from 2005 to at least 2035, 9 to 12 rows a year, one-off closures among them, and some rows on a weekend beside the row of the day observed. Early closes only for 2026 to 2028, five rows. Without a window the answer has about six months each way. The hours in UTC are fixed, and so wrong in summer.
- **Means:** when a session before 2026 closed early is not known. [`market_data.trading_days`](silver.md#market_datatrading_days) says so in `close_known`, and works the UTC close out itself.

### The whole span comes in one answer

- **Seen:** 1 Jan 2027, one request for 2005-01-01 to 2035-12-31, its shape and counts alone.
- **Detail:** HTTP 200, 25 KB. `ExchangeHolidays` is an object of 315 rows keyed `0` to `314` in order, 9 to 12 in each of the 31 years, and no year has fewer than 8 on a weekday. `ExchangeEarlyCloseDays` has 5 rows: 2 in 2026, 1 in 2027, 2 in 2028. `EarlyClose` is a text of hours and minutes, without seconds. Every `Type` is `official`, and every `Date` is year-month-day.
- **Means:** the [capture](landing.md#the-exchange-details) gets its 31 years in one request, no real year is below the 7 weekday holidays that the model asks for, and the model reads `EarlyClose`.

### The calendar agrees with SPY's prices on every day

- **Seen:** 1 Jan 2027, the first build of `market_data.trading_days` on the server, over all days from 2005 to 2026.
- **Detail:** no session without a price of SPY, and no price of SPY on a closed day. The table reaches from 2005 to 2035, with 250 to 253 sessions in each year and 5 early closes.
- **Means:** the calendar can be taken for the sessions of the whole history. Both are the provider's word.

## News

### A year has about 800,000 articles

- **Seen:** 1 Jan 2027, on the server, all the news that had landed, from January 2026 on.
- **Detail:** 798,770 rows in bronze and 798,651 articles in the model. Every month has some. 621,516 name a company of ours, and 7 have no text.
- **Means:** about 22 in 100 get no security. Whether the others got the right one [was not looked at](silver.md#which-securities-an-article-gets).

### The whole market's news can be asked for without a ticker, by day

- **Seen:** 31 Dec 2026, 12 requests.
- **Detail:** `/news` answers without a ticker or a tag, also with `from`, `to`, `limit`, `offset` and `direction`. One request was charged 5 units.

  | Day | Articles | Pages of 1,000 |
  | --- | --- | --- |
  | Monday, 28 Dec 2026 | 865 | 1 |
  | Tuesday, 29 Dec 2026 | 1,192 | 2 |

- **Means:** a day is far below the 10,000 articles that the provider's documentation gives as the most of one answer. Both days are between Christmas and New Year, and no other was counted.

### Both orders give the same articles

- **Seen:** 31 Dec 2026, 29 Dec 2026 alone.
- **Detail:** newest first and in the order of entry (`direction=1`), the day had the same 1,192 articles. The two first pages of 1,000 had 808 in common, which is the fewest that two pages of 1,000 out of 1,192 can have.
- **Means:** the two orders run opposite ways, as far as one day shows, so in the order of entry the newest comes last. The capture [counts on that](landing.md#news).

### It had what the requests for single tickers had

- **Seen:** 31 Dec 2026, one day of four companies, a very small sample.
- **Detail:** AAPL's 14 articles and XOM's 4 were all in the whole market's. ZBRA and AOS had none that day. Of the 1,192 articles, 568 name a member of the S&P 500, and 280 of the 503 members are named at least once.
- **Means:** nothing was seen to be left out. It does not show that the feed is complete.

### The text is long, and there is no ID

- **Seen:** 31 Dec 2026, the articles of 29 Dec 2026.
- **Detail:** each has `content`, `date`, `link`, `sentiment`, `symbols`, `tags` and `title`. `content` has about 3,500 characters in the middle and up to 59,000. 1,000 articles are about 4.6 MB, and 1.4 MB in gzip.
- **Means:** a day is about 1.6 MB in landing, and somewhat more with today so far. Two captures of one day can only be compared by what the articles say.

### A day's articles carry times of one day in UTC

- **Seen:** 31 Dec 2026, one day.
- **Detail:** `date` comes with `+00:00`, and the day's articles ran from 00:00:00 to 23:51.
- **Means:** `from` and `to` look like days in UTC. **That is not documented and not proven,** and nothing in Poros depends on it.

### A third of the times are to the minute or coarser

- **Seen:** 31 Dec 2026, the articles of 29 Dec 2026.
- **Detail:** 393 of 1,192 have zero seconds, and one is at midnight exactly.
- **Means:** `date` alone cannot say whether an article was known at a moment. The moment of the capture can.

### News mostly keeps the ticker of its day

- **Seen:** 1 Jan 2027, on the server, counts only: the 35 symbol changes landed, effective 30 Nov to 29 Dec 2026, in
  47,783 articles published since 20 Nov, all fetched on 1 Jan 2027, so after every one of those changes. A small sample.
- **Detail:**

  | The article names | Published before the change | On or after it |
  | --- | --- | --- |
  | the old ticker | 25 | 4 |
  | the new ticker | 3 | 6 |

- **Means:** the provider's news keeps the ticker of the day it was published, mostly, and does not rewrite it to today's,
  as [its bars do](#a-renamed-company-is-under-todays-code-in-old-days-and-can-be-there-twice). So the model ties an
  article [by the code at its own moment](silver.md#which-securities-an-article-gets), and where the register did not
  see that moment, an article can go to the wrong company.

### There is news in 2020, and next to none far back

- **Seen:** 31 Dec 2026, one company.
- **Detail:** AAPL has 3 articles on 30 Dec 2020. Before 2016 it has a single one, of 2012, with a text of 45 characters.
- **Means:** old days can be empty. Where the news becomes dense was not looked for.

## Fundamentals

### An answer is today's state, and says nothing of what was known earlier

- **Seen:** the provider's pages, and seven real answers, 1 Jan 2027. A very small sample.
- **Detail:** one JSON object of named sections, some of them deep, with periods as keys. A request costs 10 call units, whatever part is asked for.
- **Means:** a past period in an answer is what the provider says of it now, and not what was known then. **Only the archive says what was known earlier, and only for the moments when [somebody asked](landing.md#fundamentals).** For a day when nobody did, it cannot be had.

### A company's answer is about 1 MB, nearly all of it in one section

- **Seen:** 1 Jan 2027, one large company and one fund.
- **Detail:** the company's had 990 kB, 92 kB in gzip, and 13 sections, of which `Financials` is about 940,000 characters. The fund's had 106 kB and 3 sections, `General`, `Technicals` and `ETF_Data`, the last with 26 parts.
- **Means:** no seat can read an answer whole. The largest section of each came as [the list of its own parts](thinking.md#looking-up-a-company).

### Many numbers are JSON numbers, and not texts

- **Seen:** 1 Jan 2027, the same two answers.
- **Detail:** by a rough count, about 1,100 places in the company's and about 600 in the fund's. Most other values are texts.
- **Means:** whoever reads an answer has to keep these from becoming floats. A lookup gives each as a text.

## What silver takes for granted

The checks of [`market_data.daily_prices`](silver.md#what-is-checked) fail the build where one of these is not so. **What the checks test was seen to hold from 2005 to 2026,** counted by code and not by security ID. When one breaks on real rows, that is a finding for this page and a question for Brian, and no reason to loosen the check quietly.

- **A member has an open, a high, a low and a close above zero on each day it has a row,** also on a day without a trade.
- **The high is the highest of the four, and the low the lowest.** A price that the provider adjusted alone, without the others, would break this.
- **A capture has a member's code once,** and no member has two codes at one moment.
- **The newest capture is the best one.** No check tells when a later answer is worse than the one before.
- **The provider's adjusted close of a member is above zero in every old row,** since ours starts from it there. In the whole table of 1 Jan 2027 no adjusted close of ours was missing or zero, so none of these was either.
- **A member's dividend is in USD,** and a day has one split at most.

## Not checked yet

- **Whether silver's checks hold counted by security ID over the whole history.** So far it was counted [by code](#the-members-prices-held-together-since-2005).
- **How late the provider adds a symbol change.** Each capture asks for 30 days, which is a guess.
- **Whether the ID mapping changes while its pages are fetched.** In the one whole mapping seen, all 111 pages named the same total.
- **Whether small companies' old splits and dividends are as complete as the big names'.**
- **Whether the fewer dividend rows of old days are a thinner market or gaps.**
- **What an empty dividends day looks like.** [Landing](landing.md#a-dividend) assumes `[]`, as for splits.
- **Economic events:** whether `date` is UTC [in summer too](#a-releases-date-names-no-time-zone); the values of `importance`, `status`, `category`, `unit` and `scale`, and
  whether the last two are texts; the unit of `updated_at`; how far back the provider goes; whether a release keeps its `id`
  when it is moved or renamed; in what order the pages of an answer come; what a request costs.
- **How soon after the close a session's file is complete.**
- **Whether splits and dividends agree with a source outside EODHD.** Only FIGIs have been compared with one, [OpenFIGI](#a-figi-can-be-out-of-date). That no price was is [accepted](#flaws-that-the-owner-accepted).
- **How often the provider's own adjustment of the history is wrong.** Ours starts from it. [It was seen wrong over one spin-off](#the-providers-adjusted-close-can-go-the-wrong-way-over-a-spin-off), and [other falls are not checked](#the-adjusted-close-over-the-close-falls-where-no-reverse-split-explains-it).
- **Whether a dividend on the day of a split is paid on a new share or an old one.** [Ours](silver.md#the-adjusted-close) takes it as paid on a new one.
- **How late the provider adds a split or a dividend to a day.**
- **How long the provider takes at most to apply a dividend,** and whether its own series ever leaves out one that its list has. [Silver](silver.md#an-event-in-doubt) takes one from more than 14 days before a fetch as applied.
- **Whether an article changes, is taken out, or enters after its day.** It takes the same day captured twice, some days apart. A day is fetched whole the morning after, and not again.
- **How many articles a busy day has,** such as one in the season of quarterly reports.
- **Whether the provider counts a request for fundamentals that failed,** such as one for a code that it does not know. Poros counts it.
- **Which time zone the days of `/news` are in.** What was seen suggests UTC.
- **Whether a link is one article.** The [news model](silver.md#one-article-once) takes it so. Two articles under one link would be one row, and an article whose link changes would be two.
- **Whether the provider changes an article's text or tickers after it was published.** The model keeps the first that was captured.

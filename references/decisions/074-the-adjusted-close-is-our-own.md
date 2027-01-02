---
status: active
areas: [dbt, core/poros/warehouse/raw, airflow]
amends: [51]
---

## 74. The adjusted close is our own, from the row's close or from the provider's value

Settled on 1 January 2027. The provider's adjusted close is right as of the day a row was fetched and goes stale after it. The
owner decided that Poros computes its own, and that the provider's stays on every row as it was sent. The Foreman, the agent
who runs the work, set the two bases from what real rows showed. The agent who built it chose the rule between them, the
names and what follows. How it works is in [silver](../silver.md#the-adjusted-close).

- **`adjusted_close` is ours, and the provider's is `provider_adjusted_close`.** Whoever asks for the adjusted close should get
  the one to use without knowing that there are two.
- **A row that was first fetched within 7 days of its day starts from its own close,** and gets every split and dividend after
  its day. Nothing of the provider's adjustment is in it.
- **An older row starts from the provider's value,** and gets what came after its fetch. We hold no splits from before the last days of December
  2026, so nothing else can be had for it.
- **Each row says which base it has.** An old row is in doubt while there is an event of the 14 days up to its fetch of which nobody has
  found out whether the provider's value held it.
- **An event that cannot be used fails the build.** It is not skipped.
- **A command that somebody runs compares ours with the provider's own series of a security,** and settles the events in doubt. Its
  answer is a row in ClickHouse, which the model reads, and says since when the provider's value held the event.

**What this changes in decision [51](051-silver-is-built-whole-and-checked.md):** one price in silver is now computed. The
others are still the provider's, and the rest of that decision holds.

**Why 7 days, and why from the rows.** Its own close is a right base only when we hold every event after the row's day. The
daily run fetches bars, splits and dividends together, for the last 10 weekdays. So a day that it fetched in time has all later
days' events beside it, and a day that only a backfill fetched is older than that. How long after its day a row arrived
therefore tells the two apart, with no date in the code, and it will still be so after a later backfill. 7 days is inside those
10 weekdays with room to spare: a daily run that fails for most of a week makes no history, and on the night when the history was fetched,
the days that count as fresh are all ones whose later events we have.

**Why 14 days of doubt.** The first rule took every event from before the day of the fetch as held. On real rows that was wrong for one
member of 17: six days after its ex-day, the dividend was not in the provider's value, and the whole history of that member lacked it
without saying so. How long the provider can take is not known. 14 days are as far as the daily run looks back, so they
are also the days whose splits, dividends and bars we have together.

**Added on 1 January 2027, after [the comparison](../data-quality.md#the-comparison-left-three-securities-in-doubt) ran on the server:** not the whole
history of that member lacked the dividend. The rows up to 18 December held it, and only that of 21 December did not, although the rows of both days
were fetched within one minute. Nothing changes in the decision, and its reason is stronger: the provider's answers for two days need not hold the same events.

**Added on 2 January 2027:** the provider can first adjust by [a fresh dividend rounded to 3 decimals](../data-quality.md#the-provider-can-adjust-by-a-fresh-dividend-rounded-to-3-decimals). The owner
decided that the command allows for that, and that our own arithmetic stays on the full amount. Rounding our prices or the dividend was weighed and dropped, because the
provider itself comes to the full amount.

**Added on 2 January 2027, after the comparison ran under 0.9.1:** our rows keep what the provider said on the day of the fetch, and the comparison
[cannot find an error that the provider shares](../data-quality.md#a-comparison-with-the-provider-cannot-find-an-error-that-both-have). One member agreed on every day while both were wrong [over a spin-off](../data-quality.md#the-providers-adjusted-close-can-go-the-wrong-way-over-a-spin-off).
Nothing is corrected yet, a check of our own is not built, and how a correction gets in is not decided.

**Weighed, and why not:**

- **Telling from our own fresh rows whether the provider had taken an event up,** and trusting that. They were fetched at another moment than
  the old rows, so it would be one more guess. The provider's own series answers it.
- **Doubt for every event that we ever held.** A dividend of 2010 is not late any more, and nobody would look at a mark that is on every row.

- **The provider's value as the base of every row.** On the morning of an ex-day it has applied some dividends and not others
  ([data quality](../data-quality.md#the-provider-applies-some-dividends-days-after-their-ex-day)),
  so every ex-day of a member would leave a row in doubt, for good.
- **A date in the code from which rows are fresh.** It would be wrong after the next backfill, and nobody would see it.
- **Looking in bronze for the days whose events we hold.** A day without a split leaves no row there, so it looks like a day that was
  never captured.
- **Fresh only when fetched the next morning.** One missed run would put rows on the provider's value, and in doubt.
- **Fetching each member's adjusted history again after an event.** It costs requests for good, and the numbers would
  still be the provider's word alone.
- **Filling the history of splits,** so that every row could start from its own close. It is a large spend, about 100 call units for each of
  some 5,500 days. The owner decided not to, for now. **What would change that:** a comparison with the provider's own series that shows its
  adjustment to be wrong often enough that we no longer want to start from it.

**Cost:**

- **The history is as right as the provider's adjustment of it,** and an event that it took up later than 14 days after its ex-day is missing
  without a word.
- **Where the provider's own series never takes up an event that its list has,** nothing settles it. The command reports the difference
  and a person decides.
- **An event that the provider posts late is missing** until its day is captured again.
- **An outage of more than 10 weekdays** leaves days whose splits and dividends somebody has to capture by hand.
- **One odd split of one member fails the build of all prices,** until the row is put right or the rule is.
- **It says what is known today.** A replay must not read it.

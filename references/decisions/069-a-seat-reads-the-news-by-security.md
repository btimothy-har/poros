---
status: active
areas: [dbt, core/poros/warehouse/raw, airflow]
amends: [54]
amended_by: [71]
---

## 69. A seat reads the news by security, in one model

**Since [71](071-the-news-has-one-row-for-each-article.md) the model has one row for each article,** with the IDs it could match,
none left out and no `tied_by`. What is said here of loading, of the first capture and of older articles' matching holds.

Settled on 1 January 2027. The owner settled that news is an input of research, not something to trade on by itself, that
the full text is stored, that the whole market's news is landed and only what a seat reads is modelled, and that a seat finds
a security by its ID. The Foreman, the agent who runs the work, set the shape and chose how old articles are tied. The agent
who built it chose the rest, and the Foreman agreed. How it works is in [silver](../silver.md#market_datanews).

- **Bronze has every article of every capture,** and `market_data.news` one row for an article and an admitted security.
- **One article is one link, and the first capture wins.** A row then says what was had at its first-captured moment.
- **An article that names nobody we know has no row.** A seat searches by security, and every row has one.
- **An article is tied by the code at the moment it was published.** The provider's news mostly keeps the ticker of that day.
- **An article from before the register knew the code** goes to its first holder, with a bar under the code by then and no
  symbol change that names it. The row says so in `tied_by`.
- **News and symbol changes have a load of their own in `daily`,** whose job is `daily-news`, so the alert for a day without
  a good run needs no new query. The signals are given also when it failed, so a refused capture does not freeze the model.

**Weighed, and why not:**

- **Tying older articles to nobody.** Never wrong, and 2026 could not be read by security.
- **Tying them to today's holder, not the first.** The two differ only when the ticker changed hands after the register
  began, and then the first is the nearer.
- **The newest capture wins.** It would have the provider's corrections, and a replay would see them before they were made.
- **Telling an article by its title.** A title that is edited would make a second article.
- **The text once, in a table of its own.** Less disk, and two tables to join for every read.

**The way to close the gap, not built:** tie an older article only as far back as symbol changes are landed, when none since
its day names the code. That needs one request for the symbol changes since 31 December 2025, run once by hand on the server,
and an option on `poros capture` for an earlier start. Until that request had run, the months before December 2026 would be
tied to nobody. It would still trust the provider's list of changes to be complete, which is not checked.

**Cost:**

- **An article from before 30 December 2026 can be on the wrong company,** after a rename into a ticker that somebody else had.
- **A renamed company's articles from before its rename are tied to nobody.**
- **A later correction by the provider is in bronze and not in the model.**
- **The text is there once for each security that an article names,** and in bronze once for each capture.

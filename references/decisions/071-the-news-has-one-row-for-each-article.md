---
status: active
areas: [dbt, seats]
amends: [69]
---

## 71. The news has one row for each article, and a search by word

Settled on 1 January 2027, before [69](069-a-seat-reads-the-news-by-security.md)'s shape was released. The owner decided
that the news is kept article by article, that news of the market or of the economy is kept and names nobody, that matching
to our companies is best effort, and that a seat can search the text. The Foreman, the agent who runs the work, set the
columns. The agent who built it chose the sort and the means of the search. How it works is in
[silver](../silver.md#market_datanews).

- **`market_data.news` has one row for each article that can be placed in time,** and its text once.
- **It keeps `symbols` as the provider gave them, and beside them `security_ids`,** which can be empty. A ticker changes
  hands, and everything else in Poros goes by ID.
- **No column says how a row was matched, or why it has no ID.** The weaker match is every article published before the
  register began, which silver says.
- **Sorted by the moment of publication.** Every read is over some days.
- **Search is a plain `ILIKE` on the title and the text, without an index.** It is read as a search for a word or a phrase
  in any case, and not as tolerance for typing mistakes or as search by meaning.

**Weighed, and why not:**

- **A row for each article and security.** The text is there once for each company named, and an article that names none has
  no natural row.
- **Putting market news on SPY or an index.** It would say that the article names what it does not.
- **A text index.** It finds a whole word much faster, but a search of a year is under a second without it
  ([dbt](../dbt.md#market_datanews)), and it finds no part of a word.

**Cost:**

- **A seat cannot tell from a row how sure its match is,** but by the day it was published.
- **A company's news is read from all articles of the days,** not from its own rows alone.
- **A search that finds little reads every text of its days,** and grows with the news.

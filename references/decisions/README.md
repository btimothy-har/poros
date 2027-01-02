# Decisions

A decision is a choice about how Poros behaves or is built that had a real alternative, that the code does not explain
by itself, and that somebody would undo or propose again without knowing the reason. Its file says what was chosen, what
else was weighed, why, and what it costs.

Not a decision, and where it goes instead:

- **A rule for working here:** in [AGENTS.md](../../AGENTS.md).
- **How something works:** the code says it first, and `references/` has its core elements.
- **What a word or a name means:** in the [glossary](../glossary.md).
- **What is not settled:** in no file here. It is an open question in the [roadmap](../../docs/roadmap.md).

Brian, the project's owner, made all of these. They were settled between 16 December 2026 and 1 January 2027 and written down
afterwards, from a list that often gave no reason. **Where a record has no reason, alternative or cost, none was written
down.** Ask Brian, and do not guess one.

## What a status tells you

- **`active`:** in force. Follow it, or say why it should change first. One with `amended_by` still holds, but for what
  the later one changed, so read that one too.
- **`superseded`:** another one took its place, named in `superseded_by`. Do not follow it, and do not propose it again
  without a new reason.
- **`retired`:** reversed with nothing in its place. Do not follow it, and do not propose it again without a new reason.

## The front matter

```yaml
---
status: active
areas: [core/poros/warehouse/raw]  # the folders that the decision binds
supersedes: [18]                   # this one replaced these as a whole
superseded_by: 22                  # only on a superseded one
amends: [16]                  # takes back or changes a part of these
amended_by: [24]
---
```

`status` is always there. A field with nothing to say is left out, and so is `areas` when the decision binds the whole
repository or a part that has no folder yet. Links go both ways.

## Writing one

1. Take the number after the highest one. The file is `NNN-short-title.md`, the number padded to three digits.
2. Start with the front matter, then `## N. Title`, then what was settled and why, in short, with the date.
3. Add it to the index below, by hand.

A change to what a decision says goes into its own file, when it is the same decision said better or brought up to
date. When a choice is reversed, the old file keeps its words, under one line that says what took its place:

- **Superseding:** write the new one with `supersedes`, and give the old one `status: superseded` and `superseded_by`.
- **Changing a part:** give the new one `amends` and the old one `amended_by`. The old one stays `active`.
- **Retiring:** give it `status: retired`, and one line under the title that says why and when.

## Active

### The whole repository

- 5. [Poros is a fresh repository](005-a-fresh-repository.md)
- 11. [What never enters the repository](011-what-never-enters-the-repository.md)
- 13. [Data stays thin](013-data-stays-thin.md)
- 14. [The name is Poros](014-the-name-is-poros.md)
- 15. [The licence is AGPL-3.0-only](015-agpl-3-0-only.md)
- 20. [Poros is built in public](020-poros-is-built-in-public.md)
- 29. [A slice of work ships as a minor version](029-a-slice-ships-as-a-minor-version.md)
- 35. [A program is named for its job, and a tool's set-up for the tool](035-a-program-is-named-for-its-job.md)
- 53. [Poros is to be a fully autonomous engine, built in three stages](053-poros-is-to-be-an-autonomous-engine.md)

### The data side

- 6. [ClickHouse, dbt, Airflow and a small Postgres](006-clickhouse-dbt-airflow-and-a-small-postgres.md)
- 16. [History is fetched fresh](016-history-is-fetched-fresh.md)
- 17. [EODHD is the data provider](017-eodhd-is-the-data-provider.md)
- 21. [The warehouse has four layers](021-the-warehouse-has-four-layers.md)
- 22. [Landing is compressed files, each with a manifest](022-landing-is-files-with-manifests.md): `core/poros/warehouse/capture`, `core/poros/warehouse/raw`
- 23. [Capture is a fixed list of requests](023-capture-is-a-fixed-list-of-requests.md): `core/poros/warehouse/capture`, `core/poros/warehouse/providers`
- 24. [Raw is wide, and models are narrow](024-raw-is-wide-and-models-are-narrow.md): `core/poros/warehouse/capture`, `core/poros/warehouse/raw`
- 25. [Silver starts from an allow-list, not a filter](025-silver-starts-from-an-allow-list.md)
- 26. [The v1 universe is a frozen snapshot of the S&P 500](026-the-v1-universe-is-a-frozen-snapshot-of-the-sp-500.md): `core/poros/warehouse/identity`
- 27. [The trading calendar comes from EODHD's exchange details](027-the-trading-calendar-comes-from-eodhd.md)
- 30. [Data starts around 2005, and a dataset keeps one endpoint](030-data-starts-around-2005-and-a-dataset-keeps-one-endpoint.md): `core/poros/warehouse/capture`, `core/poros/warehouse/providers`
- 37. [Dividends are captured from now on, and their history waits](037-dividends-are-captured-from-now-on.md): `core/poros/warehouse/capture`
- 39. [Python loads bronze, exactly and whole](039-python-loads-bronze-exactly-and-whole.md): `core/poros/warehouse/raw`
- 40. [Who is who is captured every day](040-who-is-who-is-captured-every-day.md): `core/poros/warehouse/capture`, `core/poros/warehouse/providers`, `airflow`
- 41. [Poros issues its own security IDs, and follows a security by its FIGI](041-poros-issues-its-own-security-ids.md): `core/poros/warehouse/identity`
- 42. [The daily run loads bronze in a task of its own](042-daily-loads-bronze-in-a-task-of-its-own.md): `airflow`, `core/poros/warehouse/management`
- 43. [Only plain shares on a main exchange are admitted, and an ETF by name](043-which-codes-may-be-admitted.md): `core/poros/warehouse/identity`
- 44. [The universe is a table of named universes, and the S&P 500 is the first](044-the-universe-is-a-table-of-named-universes.md): `core/poros/warehouse/universe`
- 45. [The daily run follows the admitted securities, before the load](045-daily-follows-the-admitted-securities.md): `airflow`, `core/poros/warehouse/management`
- 46. [Bronze drops an insert that comes twice](046-bronze-drops-an-insert-that-comes-twice.md): `core/poros/warehouse/raw`
- 47. [The spine is copied into ClickHouse every day](047-the-spine-is-copied-into-clickhouse.md): `airflow`, `core/poros/warehouse/universe`, `core/poros/warehouse/raw`
- 48. [dbt-oss builds the models, on trial](048-dbt-oss-on-trial.md): `dbt`
- 49. [A database and a table are named for what they hold](049-a-database-is-named-for-what-it-holds.md): `core/poros/warehouse/raw`, `core/poros/warehouse/universe`, `dbt`
- 50. [The daily run builds the models, and the build reports from inside dbt's image](050-the-build-reports-from-inside-dbts-image.md): `dbt`, `airflow`, `.github/workflows`, `.github/deploy`
- 51. [Silver says what the provider said, is built whole, and is checked and not repaired](051-silver-is-built-whole-and-checked.md): `dbt`
- 52. [Loading and modelling are apart, and each model has a DAG of its own](052-each-model-has-a-dag-of-its-own.md): `airflow`, `dbt`, `.github/deploy`
- 54. [The whole market's news is captured every day, with its full text](054-the-whole-markets-news-is-captured-every-day.md): `core/poros/warehouse/capture`, `core/poros/warehouse/providers`, `airflow`
- 55. [Silver holds the members of the universes that it is told, and SPY is in one of benchmarks](055-silver-holds-the-members-of-named-universes.md): `dbt`, `core/poros/warehouse/universe`
- 58. [An odd value of a split or a dividend is left out, and its row is loaded](058-an-odd-value-of-a-split-or-a-dividend-is-left-out.md): `core/poros/warehouse/raw`
- 62. [Every plain share is admitted each day, and a flag calls a person only for a member](062-every-plain-share-is-admitted-each-day.md): `core/poros/warehouse/identity`, `core/poros/warehouse/management`, `airflow`
- 64. [A seat finds a security in one model of the admitted securities](064-a-seat-finds-a-security-in-one-model.md): `dbt`, `core/poros/warehouse/raw`, `core/poros/warehouse/universe`, `airflow`
- 72. [The trading calendar is one table of days, checked against SPY](072-the-calendar-is-one-table-of-days.md): `core/poros/warehouse/capture`, `core/poros/warehouse/raw`, `dbt`, `airflow`
- 73. [One model says when each of our companies reports](073-one-model-says-when-our-companies-report.md): `dbt`, `core/poros/warehouse/raw`, `airflow`
- 74. [The adjusted close is our own, from the row's close or from the provider's value](074-the-adjusted-close-is-our-own.md): `dbt`, `core/poros/warehouse/raw`, `airflow`
- 75. [The economic releases are captured, and one model says what is released when](075-one-model-says-what-is-released-when.md): `dbt`, `core/poros/warehouse/capture`, `core/poros/warehouse/raw`, `airflow`

### The two sides and the server

- 7. [Python for the data side, Rust for the trading side](007-python-for-data-and-rust-for-trading.md)
- 8. [Django stays and defines every Postgres table, and Rust goes through its API](008-django-defines-every-table.md): `core/poros/project`, `core/poros/warehouse`
- 9. [A private server of its own, in Singapore](009-a-server-of-its-own-in-singapore.md)
- 31. [Separate containers in one compose file](031-separate-containers-in-one-compose-file.md): `airflow`
- 32. [Logs and alerts go to Pydantic Logfire](032-logs-and-alerts-go-to-logfire.md): `core/poros/warehouse/management`
- 34. [A deploy is a workflow started by hand, for a tag](034-a-deploy-is-a-workflow-started-by-hand.md): `.github/workflows`, `.github/deploy`
- 36. [The server has one env file, and the daily run's schedule and limits are code](036-one-env-file-and-the-daily-run-in-code.md): `.github/workflows`, `.github/deploy`, `airflow`
- 38. [The history has its own job, started by hand](038-the-history-has-its-own-job.md): `airflow`
- 56. [The engine's types come from one committed description of Django's API](056-the-engines-types-come-from-one-description.md): `core/poros/trading`, `trade`, `clickhouse`
- 70. [One systemd unit starts and stops the whole stack](070-one-unit-starts-the-whole-stack.md): `systemd`, `.github/deploy`

### The trading side

- 1. [A seat exists only if its decisions can be scored on their own](001-a-seat-exists-only-if-it-can-be-scored.md)
- 2. [Code sizes each entry, and no seat gives a size](002-code-sizes-each-entry.md)
- 3. [No entry without an exit](003-no-entry-without-an-exit.md)
- 4. [Daily and long only](004-daily-and-long-only.md)
- 10. [Models are plain calls through OpenRouter, with a cap](010-models-through-openrouter-with-a-cap.md)
- 28. [Daily bars are the truth, with no nightly intraday](028-daily-bars-are-the-truth.md)
- 57. [A plan is written once, and only the engine says what became of it](057-a-plan-is-written-once.md): `core/poros/trading`
- 59. [The thinking side is an agent in a sandbox, behind the plans' door](059-the-thinking-side-is-an-agent-in-a-sandbox.md): `core/poros/thinking`, `sandbox`, `clickhouse`
- 60. [A seat is a file, and each change of it is a recorded version](060-a-seat-is-a-file-with-recorded-versions.md): `core/poros/thinking`, `sandbox`
- 61. [A seat keeps notes through Django, and the program's own memory is off](061-a-seat-keeps-notes-through-django.md): `core/poros/thinking`, `sandbox`
- 63. [Fundamentals are looked up when a seat asks, and not captured](063-fundamentals-are-looked-up-not-captured.md): `core/poros/thinking`, `core/poros/warehouse/capture`, `core/poros/warehouse/providers`, `sandbox`
- 65. [A thesis has dated claims, and another seat rules on each](065-a-thesis-has-claims-that-another-seat-rules-on.md): `core/poros/thinking`, `sandbox`
- 66. [The seats' files are in the repository, and a deploy brings them](066-the-seats-files-are-in-the-repository.md): `seats`, `core/poros/thinking`, `.github/deploy`
- 67. [What wakes a seat is in its file, and the waker finds it in the stores](067-what-wakes-a-seat-is-in-its-file.md): `core/poros/thinking`, `seats`, `clickhouse`
- 68. [The pages are read-only, behind a login, and a service of their own](068-the-pages-are-read-only-and-behind-a-login.md): `core/poros/thinking`, `core/poros/project`
- 69. [A seat reads the news by security, in one model](069-a-seat-reads-the-news-by-security.md): `dbt`, `core/poros/warehouse/raw`, `airflow`
- 76. [A seat's tools come from an MCP server in Django](076-a-seats-tools-come-from-an-mcp-server-in-django.md): `core/poros/thinking`, `sandbox`, `dbt`
- 77. [A prompt says what a seat is for, and the information is the tools'](077-a-prompt-says-what-a-seat-is-for.md): `seats`, `core/poros/thinking`, `sandbox`, `dbt`
- 71. [The news has one row for each article, and a search by word](071-the-news-has-one-row-for-each-article.md): `dbt`, `seats`

## Superseded

- 12. [Seat prompts are files in the repository](012-seat-prompts-are-files-in-the-repository.md)
- 18. [Each capture has a row in Postgres](018-captures-are-rows-in-postgres.md)
- 19. [The v1 list is SPY and about 50 names](019-the-v1-list-is-spy-and-about-50-names.md)
- 33. [A top-level folder is named for the part it holds](033-a-top-level-folder-is-named-for-its-part.md)

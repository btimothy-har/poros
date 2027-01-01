# Universes

A universe is a named set of securities, and each member is in it between two market dates. It answers one question: who is in universe X on day D? The code is in `core/poros/warehouse/universe`. Why it is like this is in decision [44](decisions/044-the-universe-is-a-table-of-named-universes.md).

- **Any number of universes stand side by side,** and a security can be in several. The code knows none of them by name: a file brings its own.
- **Admitted is not the same as being a member.** Admitted means that we know who it is: the [register](identity.md) gave the security an ID and follows it through renames. That happens [by itself](identity.md#the-daily-admission) for every plain share, and the register never learns of a universe. **A universe says what is priced, scored and tradable.** It stays as small as its lists, and most admitted securities are in none.
- **A member is a security ID, not a code,** so a renamed company stays in.

All codes and IDs in the examples are invented.

## The commands

```sh
uv run --project core --env-file .env poros universe codes sp-500-2026-12-28 > codes.txt          # the codes of a file
uv run --project core --env-file .env poros identity admit --file codes.txt --etf SPY             # give them IDs
uv run --project core --env-file .env poros universe load sp-500-2026-12-28                       # put them in the universe
```

The argument is a path, or the name of a file in `core/poros/warehouse/universe/lists`, which is in the image too. They are started by hand, and no DAG runs them. The fourth, `poros universe copy`, is [the daily copy to ClickHouse](spine.md#the-copy). On the server a list's shares mostly have their IDs already, and only an ETF has to be admitted by name. `admit` takes its codes from what `codes` prints, so there is no second copy of the list, and has [checks of its own](identity.md#the-command).

`load` prints each member that starts, ends or is taken back, and each sector that changed, and then the counts.

### When codes are refused

**A code is looked up as of now,** because a security gets its ID only after the day of the list. One that names no sure security is listed with its reason, the others are loaded, and the command ends with an error:

| The reason | What to do |
| --- | --- |
| No security has it | Admit it, which also says why the daily run did not. If the message names one that had it, that one was renamed, or its code was closed: write the code of today in the file |
| It is in doubt: a flag is open | Settle [the flag](identity.md#when-the-alert-comes) |
| Another security had it after the day of the list | The list may mean that one. Find out which, and load a file of a later day |

Then load the same file again.

**While a code is refused, nobody ends.** It may be the new name of a member that looks as if it were gone. The command names those members, and the first load without a refusal ends them, still on the file's day.

**A name that can never get an ID is not selected:** take its row out of the file and keep the file's day. There is no switch to load past it.

### The costs

- **The first list answers for past days only for the names that are still in it.** A company that left before the list's day is missing from every earlier day, so a replay on it flatters the past.
- **A later file counts from its own day, although it may be loaded some days after.** A file of 1 March that is loaded on 5 March changes the answer for 2 March. And a name starts on the file's day, which may be some days after it was really added.

What was known at a moment can be told afterwards from [when each row was written](#the-tables). No reader goes by it.

## The file

```text
# universe: tens
# day: 2026-06-10
# source: where the list is from, and when it was read
code,name,sector,added
AAA,"Triple A, Inc.",Energy,2010-02-16
```

| Part | Meaning |
| --- | --- |
| `universe` | The universe's name. A new name makes a new universe |
| `day` | The day that the list is of |
| `source` | Where it is from. Other lines like it may follow |
| `code` | As the provider writes it in the bars, such as `BBB-B` |
| `name` | For people. It is not stored |
| `sector` | As text. The code has no list of sectors, so a misspelt one is a new one. A file of securities that have none, such as funds, leaves the whole column out: `code,name,added` |
| `added` | The day on which it was added to what the list follows |

**Nothing is loaded** when a part is missing, a code is there twice, nobody is listed, `added` is after `day`, `day` is in the future, or the universe has a file of a later day already.

### The first list

`sp-500-2026-12-28.csv` has the 503 names of the S&P 500 as of 28 December 2026. It is from Wikipedia's [List of S&P 500 companies](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies) as read on 30 December 2026, which had the same 503 tickers as the SPY fund's published holdings of 28 December 2026. The file is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), as its source is, and not under the repository's licence. It holds no FIGI, CIK or other identifier, and none is added.

### Benchmarks

`benchmarks-2026-12-31.csv` puts SPY alone in the universe `benchmarks`, so that [silver](silver.md) has its prices. SPY is never a member of `sp-500`. The file has no sector column, so no sector is written. SPY is `added` on 29 January 1993, the day it first traded, so it is a member on every day that it could have a price.

On a server that runs a version with the file, load it once, after SPY has been admitted:

```sh
poros universe load benchmarks-2026-12-31
```

It runs in [the `poros` container](deploying.md#the-stack). The next `daily` copies the member to ClickHouse, and the build after it puts SPY's prices into silver. Until then the table builds as before, without SPY.

## How the days follow

**A universe's first file starts each member on its `added` day. A later file changes the universe from its own day on:** who is new starts there, and who is gone ends there. So a later file never changes the answer for a day before its own.

Three files, of 10 June, 10 July and 10 August 2026:

| Security | Listed in | Member rows |
| --- | --- | --- |
| 1 | All three, added 2010-02-16 | From 2010-02-16, still |
| 2 | The first, added 2015-06-01, and the third | From 2015-06-01 until 2026-07-10, and from 2026-08-10, still |
| 3 | The second, added 2026-06-25, and the third | From 2026-07-10, still |

- **The same file again changes nothing.**
- **A sector holds from the day of the file that says it,** not from `added`, because a list tells it only for its own day. It holds until the security's next row. Before the first file there is none.
- **A sector is the security's, not the universe's.** When the files of two universes disagree, the one of the later day holds from that day on, and for the same day the one loaded last.

## Correcting a mistake

**Correct the file, keep its day, and load it again:**

| What was wrong | What the load does |
| --- | --- |
| A member in the first file, or its `added` | The row gets an `until` equal to its `since`, which means that it never held. A right `added` starts a new row |
| A member that a later file started | The same |
| A member that a later file ended | A new row starts on the file's day, so no day is missing |
| A sector | It is changed in place, when it is from that file's day. The old one is not kept |

**Once a later file is loaded, an older one is refused.** Then a person takes a wrong row back in `poros shell`, by its `id`:

```python
from django.db.models import F
from django.utils import timezone
from poros.warehouse.universe.models import Member

Member.objects.filter(id=12).update(until=F("since"), until_written_at=timezone.now())
```

Correct the file too, or a later load of it into an empty database makes the same mistake.

## Reading

```python
from poros.warehouse.universe.reading import members

members("sp-500", day)  # the security IDs, as a set
```

It raises an error for a universe that does not exist, so that a misspelt name does not look like an empty one. The same in SQL, without that check:

```sql
SELECT security_id
FROM universe_member
WHERE universe_id = :universe
  AND since <= :day AND (until IS NULL OR :day < until)
```

The sector of each security on a day:

```sql
SELECT DISTINCT ON (security_id) security_id, sector
FROM universe_sector
WHERE since <= :day
ORDER BY security_id, since DESC
```

A member whose code is in doubt is still a member. It is its new prices that [belong to nobody](identity.md#flags) until the flag is settled.

**In ClickHouse,** a model reads the members and sectors from [the spine](spine.md), which `daily` copies there.

## The tables

They are Django models in `universe/models.py`, in Poros's Postgres database. `since` is included and `until` is not, and an empty `until` means that it still holds. Both are market dates, unlike the register's, which are moments of capture.

| Table | Columns | The database refuses |
| --- | --- | --- |
| `universe_universe` | `name`; `first_day` and `last_day`, the days of its first and newest file | An empty name. A `last_day` before the `first_day` |
| `universe_member` | `id`; `universe_id`, the name; `security_id`; `since`; `until`; `written_at`; `until_written_at` | An `until` before its `since`. A security twice in one universe on one day. An `until` without the moment it was written |
| `universe_sector` | `id`; `security_id`; `sector`; `since`; `written_at` | An empty sector. Two sectors of one security from the same day |

- **`written_at` and `until_written_at` are when Poros wrote the start and the end.** They are only a record of what was known when, and `members` does not read by them.
- **No row can be deleted, and no table truncated.** Triggers refuse it. The migration cannot be undone either.
- **If the database is lost,** restore its backup. Without one, [rebuild the register](identity.md#rebuilding) and load each universe's files in the order of their days. A code that was renamed since is refused until the file has the new one, and what was taken back by hand, and when each row was first written, is gone.

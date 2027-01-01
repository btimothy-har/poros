# Identity

A ticker is not a company: tickers are renamed and reused. So Poros gives each security a number of its own, its security ID, and keeps a register of which of the provider's codes belonged to which security, and when. The code is in `core/poros/warehouse/identity`. Why it is like this is in decision [41](decisions/041-poros-issues-its-own-security-ids.md).

- **A security is one share class.** Two classes of one company are two securities, with two FIGIs and one CIK.
- **A FIGI names a share class, a CIK the company.** The provider's ID mapping has both. The rule goes by the FIGI alone. The CIK is only recorded, and only a person changes it.
- **Nothing here knows of an index or a universe.** Admitted means only that we know who it is. On the server every plain share is [admitted by itself](#the-daily-admission).

All codes, FIGIs and CIKs on this page are invented.

## The commands

```sh
uv run --project core --env-file .env poros identity admit OLDX --file codes.txt --etf FUND   # give IDs, from the newest mapping
uv run --project core --env-file .env poros identity admit --all --look                        # what would be admitted of the whole symbol list
uv run --project core --env-file .env poros identity observe                                  # follow and flag, by every new mapping
uv run --project core --env-file .env poros identity flags                                    # what a person has to look at
uv run --project core --env-file .env poros identity rebuild                                  # fill an empty database from the files
```

They read the ID mapping and the symbol list from [landing](landing.md#who-is-who) and ask the provider for nothing. The sections below have each one: [admit](#the-command), [observe](#observing), [flags](#when-the-alert-comes) and [rebuild](#rebuilding). On the server the DAG `daily` runs `observe` every day after the capture, and then `admit --all` ([deploying](deploying.md#the-daily-observe)). The others are only started by hand.

**What admit, observe and flags print holds real FIGIs.** Don't paste it into a pull request or an issue: this repository is public.

## Moments of capture

**A code belongs to a security between two moments of capture, not between two market dates.** The provider moves a company's whole past under its code of today, so what a code means depends on when the file was fetched, and not on the day that a row is about.

Security 7 was `OLDX`. A capture that arrived on 10 March 2026 at 01:00 UTC showed it as `NEWX`:

| Bronze row: `code` | `session` | `arrived_at` | Belongs to |
| --- | --- | --- | --- |
| `OLDX` | 2015-06-01 | 2026-03-09 01:00 | 7. It was fetched before the change |
| `NEWX` | 2015-06-01 | 2026-03-11 01:00 | 7. The session is years before the rename, but the file was fetched after it |
| `OLDX` | 2015-06-01 | 2026-03-11 01:00 | Nobody, or whoever was admitted under `OLDX` since |

So resolve a bronze row by its `arrived_at`, never by its `session` or `date`:

```python
from poros.warehouse.identity.register import resolve

resolve("NEWX", arrived_at)  # 7, or None
```

`resolve` returns the security that holds the code at that moment, and None when there is none. **It also returns None while the code is in doubt:** at a moment when a flag stood on the security that no person has closed ([flags](#flags)). It never reaches back before the moment from which a security holds its code.

`code_of(7, moment)` asks the other way round: the code that a security held at that moment, or None, also while it is in doubt. A seat's [lookup](thinking.md#looking-up-a-company) uses it.

**A reader in ClickHouse joins to [the spine](spine.md#the-query),** a daily copy in which the moments in doubt are cut out already.

**A reader in Postgres has to resolve in the same way,** flags included:

```sql
SELECT code.security_id
FROM identity_code AS code
WHERE code.code = :code
  AND code.since <= :arrived_at AND (code.until IS NULL OR :arrived_at < code.until)
  AND NOT EXISTS (
    SELECT FROM identity_flag AS flag
    WHERE flag.security_id = code.security_id AND flag.closed_by_id IS NULL
      AND flag.since <= :arrived_at AND (flag.until IS NULL OR :arrived_at < flag.until)
  )
```

The register is as fine as its observations. If a rename happens between two of them, rows fetched after it and before the second one are still resolved by the first.

## The tables

They are Django models in `identity/models.py`, in Poros's Postgres database. `since` is included and `until` is not, and an empty `until` means that it still holds. Both are moments of capture.

| Table | Columns | The database refuses |
| --- | --- | --- |
| `identity_security` | `id`; `admitted_at` | Any update. An ID below 1 |
| `identity_key`: the FIGIs and CIKs that a security has and had | `security_id`; `kind`, `figi` or `cik`; `value`; `since`; `until` | A FIGI on two securities, whatever the moments. Two FIGIs, or two CIKs, on one security at one moment |
| `identity_code`: the codes that a security has and had | `security_id`; `code`; `since`; `until` | A code on two securities at one moment. Two codes on one security at one moment |
| `identity_flag`: what a person has to look at | `id`; `security_id`; `reason`; `details`; `since`; `until`; `closed_by_id`, the change in which a person closed it | Two flags that stand on one security |
| `identity_change`: every change, as in its file | `number`; `sha256` of the file; `kind`; `at`; `reason`; `effects` | Any update |

- **No row of any of them can be deleted, and none can be truncated.** Triggers refuse it. The migration cannot be undone either.
- **An `until` before its `since` is refused. One equal to it is allowed,** and means that it never held. That is how something opened by mistake is taken back.
- **One code at a moment is a limit of v1.** It is right for one provider and the US market, which is all there is.

## Admitting a security

### The command

`poros identity admit` takes provider codes as arguments, from `--file` with one a line, or both. A code is written as in the bars, such as `BBB-B`. The mapping adds `.US`, and nobody types that.

It reads the newest landed `id-mapping` and the newest `symbols` of the same day. **A code is admitted when it passes every check** (decision [43](decisions/043-which-codes-may-be-admitted.md)):

1. The symbol list has it as `Common Stock`, on `NYSE`, `NASDAQ`, `NYSE ARCA`, `NYSE MKT`, `AMEX` or `BATS`. `AMEX` and `NYSE MKT` are [one exchange](data-quality.md#one-exchange-has-two-names). An `ETF` on one of those is admitted only when it is named with `--etf CODE`, which can be repeated.
2. The mapping shows it with exactly one FIGI, and shows that FIGI on no other code.
3. The register does not refuse it ([below](#the-function)).

An empty type or exchange in the symbol list is none too, so that code alone is refused.

The CIK is recorded when the mapping has one. When it has none, or its rows name two, the security is admitted without.

- **A code that fails is listed with its reason,** the others are admitted, and the command ends with an error.
- **It can be run again.** A code that a security already holds with that FIGI is left as it is, and nothing is checked or written for it.
- **With `--look` it says what it would admit, with the IDs,** and changes nothing.
- **The moment of admission is the arrival of the mapping.** `--since MOMENT --reason TEXT` gives all codes of the run an earlier start, for bars that were fetched before. The moment needs a time zone: a date and a time ending in `Z` for UTC, or with an offset, as in `<moment>`.

**Nothing at all is admitted when:**

| What is so | Why, and what to do |
| --- | --- |
| An older mapping is not observed yet | After an admission from the newest it would be refused for good, and a rename in it missed. Run `poros identity observe` first |
| The newest mapping is older than something the register knows, and was not observed | A rename in between would be missed. Wait for the next mapping |
| No symbol list has landed for the day of the newest mapping | The type and exchange cannot be checked. Capture `symbols` on that same day, or wait for the next |
| A file cannot be read as it should be | The message names it |

The same holds for `--all`, and the run then fails. The newest mapping itself may be unobserved. When a ticker was reused, observe first all the same: until the register has followed the old company away, it refuses the code.

### The daily admission

`poros identity admit --all` takes every code of the symbol list in place of named ones (decision [62](decisions/062-every-plain-share-is-admitted-each-day.md)). On the server `daily` runs it after `observe`, with `--at-most 100`.

- **The checks are the same. A code that fails one is counted by reason and is no error.** The run prints the counts and [reports them](observability.md#by-admit). To see why one code is refused, name it: `poros identity admit CODE --look`.
- **The IDs follow the order of the codes,** so the same lists give the same IDs on any machine.
- **No ETF gets in this way.** One is named with `--etf`, in a run of its own.
- **With `--at-most N`, nobody is admitted when there are more than N,** and the command fails. IDs are for good, so somebody has to look first. Without it there is no ceiling.

**The first admission of the whole market is by hand,** and so is one after the ceiling was hit:

```sh
poros identity admit --all --since <moment> --reason "…" --look   # the codes, and the counts by reason
poros identity admit --all --since <moment> --reason "…"          # the same codes, for good
```

`--since` is for bars that were fetched before. **It is only true for a code that was the same security's from that moment to the mapping.** A ticker that changed hands in between would get the rows that were fetched under it for the company before, for good. So admit such codes first, by name and without `--since`: the wide run leaves a code alone that a security holds with that FIGI, its start too. How to find them is in [the order of the first wide run](deploying.md#the-daily-admission). The daily run never gives one, so its codes start at the moment of their mapping.

On a Mac, a list of 60,800 invented codes of which 5,800 could be admitted took half a second to look at and 7 seconds to admit, and its file had 3.4 MB. The next day, with five new ones, took under a second.

### The function

```python
from poros.warehouse.identity.register import admit

admit("OLDX", figi="FIGI-A", cik="CIK-A", at=moment)  # returns the new ID
```

`at` is the moment of the capture that showed the code with this FIGI. **The next ID is the highest one plus one,** taken under a lock. There is no other counter. `admit_all` does the same for many as one change, and says for each its ID or why it has none.

- **An earlier start:** the code starts at `at`, unless the caller gives an earlier `since` with a `reason`. It means "this code was this security's from then on". Without it, bars that were fetched before the admission resolve to nobody.
- **Without a FIGI,** a security is admitted only with `without_figi=True`, because the rule cannot follow it.
- **Refused, with the reason:** the FIGI is or was a security's; another security holds the code at some moment from its start on; a moment in the future.

## The rule

`identity/rule.py`, without Django. It takes the securities as the register holds them and one observation: for each code in the whole market its FIGI or none, as of one moment of capture. Rows that repeat the same values count once.

**An observation has to be whole.** Landing sees to that: a mapping lands with all its pages or not at all. A FIGI that is missing from half a mapping looks as if it were gone. An empty one is refused.

For each security, it says one of these. In the examples, security 7 has the FIGI `FIGI-A` and the code `OLDX`.

| The observation shows | Outcome |
| --- | --- |
| `OLDX` with `FIGI-A` | Nothing |
| `NEWX` with `FIGI-A`, and `OLDX` without a FIGI, with another one, or not there | **Followed:** `OLDX` is closed at that moment, and `NEWX` opened. The ID stays |
| Anything else | A flag, and no key or code changes |

Following is the only thing that the rule does by itself. Two securities can swap codes in one observation. **A security whose code a person closed** has none. The rule says nothing about it while its FIGI is gone or still on that last code, and follows the FIGI to any other.

**A reused ticker** comes out right without a rule of its own. When `OLDX` shows `FIGI-B` and `FIGI-A` is on `OLDX_old`, security 7 is followed there, and `FIGI-B` can be admitted under `OLDX` from that moment. When `FIGI-A` is nowhere, security 7 is flagged and keeps `OLDX` until a person closes it, and only then can `FIGI-B` be admitted there.

**A flag on a security in no universe can hold up another one.** As long as security 7 keeps `OLDX`, a member that is renamed to `OLDX` is not followed there. It is flagged with `code_held_by_another`, which does alert. And a new listing under `OLDX` is refused each day, as `code_of_another_security` in the run's counts. Closing `OLDX` of security 7 settles both.

**The rule does not look for a FIGI that a security used to have.** That FIGI stays the security's, so no other can be admitted with it.

### Flags

| Reason | An example | What a person can do |
| --- | --- | --- |
| `code_shows_another_figi` | `OLDX` shows `FIGI-B`, and `FIGI-A` is nowhere. Or the security has no FIGI, and its code now shows one | The same company with a new FIGI: give it `FIGI-B`. Another company: close `OLDX` |
| `figi_gone` | `FIGI-A` is nowhere, and `OLDX` is without a FIGI or not there | Delisted: close `OLDX`. Renamed: close it and open the new code. The provider lost the FIGI: close the flag |
| `figi_on_two_codes` | `OLDX` and `NEWX` both show `FIGI-A` | Renamed: close `OLDX` and open `NEWX`. Not renamed: close the flag |
| `code_has_two_figis` | `OLDX`, or the code that `FIGI-A` is on now, has rows that disagree | Wait for the next observation, or close the code or the flag |
| `code_held_by_another` | `FIGI-A` is on `NEWX`, which security 8 holds and is not leaving | Look at security 8, which is flagged too. Once its code is closed, the next observation follows |
| `code_opened_at_this_moment` | `FIGI-A` is on `NEWX`, but `OLDX` was opened at the very moment of this observation | The admission or the decision does not agree with its own capture. Close `OLDX` if it was wrong |
| `code_gone` | Security 9 was admitted without a FIGI, and its code is not there | As for `figi_gone` |

**When a renamed company also got a new FIGI, [the daily admission](#the-daily-admission) has made the new code a security of its own,** and the two functions refuse it. For a member, close the old code, and [load a list](universe.md#the-file) with the new one: the universe goes on with the new security.

- **What a flag records** in `details`: `code` and `figi`, the security's own; `code_shows`, the FIGIs that its code shows now, or null when the code is not there; `figi_on`, the codes that its FIGI is on now; and `other_security`, the one that holds the new code, or that the new FIGI belongs to. `str(flag)` says it in a sentence.
- **A flag stands from one moment to another, like a code.** It ends by itself at the first observation in which it is no longer so. While it stands, it is not raised again, not even after a person has closed it. If the same trouble comes back later, that is a new flag.
- **When what is seen changes, so does the flag:** the old one ends, and a new one is raised.
- **A flag is open until a person closes it,** also when it has ended.
- **An open flag is no note for later.** While it stands, all new rows of its security are held back, so somebody has to look at it the same day.

**Every reason puts the code in doubt,** so `resolve` returns None for the moments from the flag's `since` to its `until`, until a person closes it. A code is trusted while the observation shows the security's own FIGI on it and nowhere else, or while a person has said so:

| Reason | Why it doubts the code |
| --- | --- |
| `code_shows_another_figi` | What the code shows is another security, as far as anybody can tell |
| `code_has_two_figis` | One of the two is another security |
| `figi_gone` | Nothing shows that the code is still this security's. A ticker can be reused by one without a FIGI |
| `figi_on_two_codes` | One of the two codes is out of date, and nothing says which |
| `code_held_by_another` | The FIGI has left the security's code |
| `code_opened_at_this_moment` | The same: the FIGI is on another code |
| `code_gone` | The code was the only thing known of this security |

It costs prices that are missing until somebody looks, and that is the better mistake. From the moment that a flag ended, it blocks nothing. For the moments while it stood, it still does: if `OLDX` showed `FIGI-B` for two days before `FIGI-A` turned up on `OLDX_old`, the rows of those two days are not security 7's.

### Observing

`poros identity observe` gives the register every landed mapping that is newer than the last one it observed, oldest first. It prints what was followed and what was flagged, each flag in its sentence, and [reports the run](observability.md#by-observe) to Logfire.

- **It starts at the first admission.** Mappings from before it are left out, and while no security is admitted nothing is observed and no file is written.
- **A mapping that cannot be read, or that the register refuses, is named and passed over.** The later ones are still observed, and the command ends with an error. Once a newer one is observed, it is not tried again.
- **A field that is missing, or neither text nor null, makes a mapping unreadable.** Read as empty, it would flag every security.
- **An empty text for a FIGI or a CIK is read as none,** like null, and the run says how many there were. Real mappings have [a few](data-quality.md#a-mapping-can-have-an-empty-text-where-another-has-null).
- **It costs well under a second for each mapping,** nearly all of it for reading the pages: 0.2 seconds on a Mac, for 111 invented pages with 110,805 rows. With nothing new it reads no page.

It is a thin layer over this function:

```python
from poros.warehouse.identity.register import observe
from poros.warehouse.identity.rule import Observation

observe(Observation.of(moment, [("NEWX", "FIGI-A"), ("OLDX", None)]))
```

- **The same observation again changes nothing.**
- **One older than the newest moment in the register is refused.** It could follow a rename backwards.
- **One in which nothing changed is still recorded,** so that the register knows the last moment it saw.

## When the alert comes

[The alert](observability.md#a-flag-is-open) says that a flag is open on a member of a universe, and not on which security. A flag on any other security calls nobody, holds its rows back all the same, and is in the list below too. The alert comes every day until the flag is closed. **New prices of that security are held back until somebody decides,** so do this the same day:

1. **See what it is about:** `poros identity flags` lists each open flag, and says whether its security is in a universe today:

   ```text
   flag 3: security 7, code OLDX, code_shows_another_figi, since 2026-03-10T01:00:00.000000Z and still stands, a member of sp-500
     Security 7: OLDX shows FIGI-B, and FIGI-A is on no code
   ```

2. **Find out what happened to the company:** renamed, delisted, reorganised, or a mistake of the provider's. The FIGIs can be looked up at [OpenFIGI](https://www.openfigi.com/), and the company's news says the rest.
3. **Decide,** by [the table of reasons](#flags). In `poros shell`, with the flag's own moment:

   ```python
   from poros.warehouse.identity.models import Flag
   from poros.warehouse.identity.register import give_figi

   flag = Flag.objects.get(id=3)
   give_figi(7, "FIGI-B", at=flag.since, reason="the same company, reorganised", flags=[3])
   ```

4. **Look again:** `poros identity flags` no longer has it.

A flag that has ended by itself says `until` when, and is listed until somebody closes it.

**Don't date a decision "now".** The register refuses every mapping older than the newest moment it knows, so a mapping that is landed and not yet observed would be passed over.

## What a person decides

Functions in `identity/register.py`, each with a `reason` that is kept in the change:

| Function | Does |
| --- | --- |
| `give_figi(security_id, figi, at=, reason=, flags=)` | Ends the security's FIGI and gives it this one. The old one stays its own for good |
| `give_cik(security_id, cik, at=, reason=, flags=)` | The same for the CIK |
| `close_code(security_id, code, at=, reason=, flags=)` | Ends the code at that moment. A code that has ended already can be made to end earlier, never later |
| `open_code(security_id, code, at=, reason=, flags=)` | Opens a code. The one that the security has must be closed first |
| `close_flag(flag_id, reason=)` | Closes a flag with no other change: "looked at, and it is fine" |

`flags` are the IDs of the flags that the decision settles, and `()` when there are none. They are named so that nobody settles one without having seen it.

**`at` decides which rows it is true for.** After the decision, the flag no longer blocks and the codes alone answer. For the reused ticker above, `close_code(7, "OLDX", at=flag.since, …)` leaves the rows fetched since the flag to nobody. For a new FIGI of the same company, `give_figi(7, "FIGI-B", at=flag.since, …)` gives them to security 7.

Each function refuses what does not fit, with the reason, and then nothing is changed. A moment in the future is always refused.

## The files

**The files are the register, and the tables are what they add up to.** Every run of `admit`, every observation and every decision is one file. Up to 0.7.0 each admitted security had a file of its own:

```text
identity/                       under POROS_ARCHIVE_DIR
  000000001.change.json
  000000002.change.json
```

The folder is flat and the ending is its own, so the listing of the provider's captures ([landing](landing.md)) does not find these files. No dataset may be called `identity`.

```json
{
  "format": 1,
  "number": 2,
  "previous_sha256": "…",
  "poros_version": "0.4.0",
  "written_at": "2026-03-10T01:05:00.000000Z",
  "kind": "observation",
  "at": "2026-03-10T01:00:00.000000Z",
  "reason": null,
  "effects": [
    {"effect": "code_closed", "security_id": 7, "code": "OLDX", "until": "2026-03-10T01:00:00.000000Z"},
    {"effect": "code_opened", "security_id": 7, "code": "NEWX", "since": "2026-03-10T01:00:00.000000Z"}
  ]
}
```

| Field | Meaning |
| --- | --- |
| `format` | Version of this format, an integer |
| `number` | Its place in the order, from 1, without a gap. The same as in the name, which has nine digits |
| `previous_sha256` | SHA-256 of the file before it, in lower-case hex. Null in the first |
| `poros_version` | Version of the `poros` package that wrote it |
| `written_at` | When it was written, UTC |
| `kind` | `admission`, `observation` or `decision` |
| `at` | The moment of capture that it is about, UTC. Null when only a flag is closed |
| `reason` | What the person or the caller gave, or null |
| `effects` | What changed, in order. Empty for an observation in which nothing did |

| Effect | Its fields, beside `effect` |
| --- | --- |
| `security_admitted` | `security_id`, `at` |
| `key_given`, `key_ended` | `security_id`, `kind`, `value`, and `since` or `until` |
| `code_opened`, `code_closed` | `security_id`, `code`, and `since` or `until` |
| `flag_raised` | `flag_id`, `security_id`, `reason`, `details`, `since` |
| `flag_ended` | `flag_id`, `until` |
| `flag_closed` | `flag_id` |

**An effect is a fact, not a request.** A rebuild applies the effects and never runs the rule, so a later change to the rule cannot change an old ID.

### When a file is written

1. The database takes a lock, so there is one writer at a time, and applies any file that it lacks.
2. It takes the change without committing it, so its constraints have had their say.
3. The file is written: complete on disk under a temporary name first, and then linked to its number. A number that is taken is an error, so a file is never half there and never written twice.
4. The database commits.

| What went wrong | What follows |
| --- | --- |
| The process stopped before step 3 was over | Nothing changed. A `.tmp` file may be left, and nobody reads it |
| It stopped between steps 3 and 4 | **The file counts.** The next change applies it first. The caller saw an error, and may find that the change was made |
| The database was restored from an older backup | The same: it lacks some files, and the next change applies them first. No ID is handed out twice, as long as [the newest files are there](#when-the-newest-files-are-lost) |
| The database knows more than the files, or the last file it knows is another one | Every change is refused. The folder is the wrong one, or files were lost |
| A file is missing in between, or was altered | Every change and every rebuild is refused, and the file is named. An altered file that the database already holds is found by a rebuild, or when it is the last one |

#### When the newest files are lost

**It cannot be seen when the database does not know them either.** The files that remain are an unbroken chain, so a rebuild, or a database restored from a backup older than the lost files, is taken as complete. **The IDs issued in the lost files would then be handed out again.** An empty folder with an empty database is the same case, and looks like a first start. So:

- **Restore the whole folder,** from the newest copy there is, before a rebuild and before the first change on a restored database.
- **Compare before going on:** the rebuild prints the number of the last file. When an older database, a log or a table elsewhere knows a higher number or a higher security ID, files are missing. Stop there, and make no change.
- **If the lost files cannot be found, ask Brian.** Nothing here can make up for them.

### Rebuilding

Into a database that is migrated and empty, with `POROS_ARCHIVE_DIR` set to the archive:

```sh
uv run --project core --env-file .env poros identity rebuild
```

It applies every file in order, all or nothing, and prints the number of the last one, how many securities there are and the highest ID. It gives the same IDs, because they are in the files, and the next ID is again the highest plus one. It is refused when the database holds a security or a change, and when there is no file.

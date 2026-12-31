---
status: active
areas: [core/poros/warehouse/identity]
---

## 41. Poros issues its own security IDs, and follows a security by its FIGI

Settled on 30 December 2026, after a look at what stopped the repository before this one, Argus. How it works is in
[identity](../identity.md).

- **A security ID is a plain number that counts up.** It is tied to nothing of the provider and never issued again.
- **A security is one share class,** and any code with a FIGI can be admitted. The owner asked for a design that
  generalises beyond the 500 names. The owner would still keep to standard shares, without over-the-counter ones, warrants,
  units and preferred shares, which is a check for whoever admits a name, not for the register.
- **A code belongs to a security between two moments of capture,** not between two market dates. The provider moves a
  company's whole past under its code of today, so a code's meaning depends on when a file was fetched.
- **One rule acts by itself: the same FIGI under another code.** Everything else is flagged for a person and changes
  nothing.
- **While a flag is open, its security's new rows belong to nobody.** Argus's lesson: "A missed join is acceptable, a
  wrong join is not."
- **The register is files in the archive,** one for each change, and the tables in Postgres are what they add up to.
  Argus wrote of its own: "database backups are its only protection, and restoring an older backup can hand out an ID
  twice".

**Why the FIGI.** The owner asked for the FIGI rule to be tested, and its coverage of the US market
found out. On 30 December 2026:

- The provider's ID mapping had a FIGI for 98% of the 5,570 common stocks on NYSE and NASDAQ. No code had two, and none
  was on two codes.
- Of 62 renames in two months, the FIGI had moved to the new ticker in 42, and in none had it ended on another company's.
- 101 of about 69,000 FIGIs went missing in those two months, and 21 changed under the same code. Those go to a person.

The owner then agreed to the plan for identity, to be built when work on it could start.

**Weighed, and why not:**

- **An ID made from the provider's identifiers:** Argus tried it and took it out as unstable.
- **ISIN or CUSIP:** null for all six big names that were asked for. Argus also found a shared ISIN "wrong too often to
  join on".
- **The provider's list of symbol changes:** following FIGIs sees about three times as many changes.
- **The register as a file in this repository, changed by pull request:** nothing could then be admitted or followed
  without one, and real FIGIs would be public.
- **Postgres alone:** a backup would be its only protection, as in Argus.
- **Letting a doubtful code resolve, with a warning in the docs:** every later reader would have to remember it.

**Cost:** a person has to look at a flag the same day, or a security's prices stay missing. About one rename in five is
not seen by the rule. If the newest files are lost and no database knows them, their IDs would be issued again. And the
tables, the files' format and the names in them are fixed once the first ID is issued.

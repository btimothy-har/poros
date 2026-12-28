# What comes over from Argus

Argus is the repository that Poros replaces. Working code is taken only where an M1 ticket needs it, and all of it comes
from `btimothy-har/argus` at commit `00a9a9d`. Read that repository and never change it.

| Piece | Verdict | What changes |
| --- | --- | --- |
| `reference/identity.py`, `reference/registry.py` | Copy as they are | Nothing. They import no Django, and their tests passed without it installed |
| `providers/eodhd/` client and redaction, `capture/archive.py`, `capture/eodhd*.py` | Written anew, with ideas taken | Capture is a fixed list of plain requests ([23](decisions/023-capture-is-a-fixed-list-of-requests.md)), and landing has manifests ([22](decisions/022-landing-is-files-with-manifests.md)) |
| Model `Capture` | Left behind | Manifests take its place ([22](decisions/022-landing-is-files-with-manifests.md)) |
| Model `ReferenceSecurityIdentity` | Port, with its constraints | Its final shape goes into a new migration. No other old model comes along |
| `raw/` parsers | Keep the field mappings | ClickHouse reads the landed files ([22](decisions/022-landing-is-files-with-manifests.md)). Whether Python parses any rows is not settled |
| `reference/build.py`, `inputs.py` | Port the registry half | The transaction and the table lock stay, and the five derived tables go. It built IDs for the whole market, and M1 issues one when a name is admitted ([26](decisions/026-the-v1-universe-is-a-frozen-snapshot-of-the-sp-500.md)) |
| Tests | Move with their code | Those for the ID rules carry over. Those for the registry build and the raw tables are rewritten around ClickHouse |

**Left behind:** `server/` (a smaller settings module replaces it), the old migration files, the identifier mapping,
`reference/securities.py` and the trading-state tables (Phase 2, when the universe varies by date), anything before the
October restart, and the old development IDs. The ID rules expect a fresh start, and nothing stored depends on the old
numbers.

## What fetching data fresh loses

Poros fetches its history again and exports none from Argus (decision [16](decisions/016-history-is-fetched-fresh.md)).
The past comes through the same daily requests as the present (decision
[30](decisions/030-data-starts-around-2005-and-a-dataset-keeps-one-endpoint.md)). What can't be fetched again:

- EODHD's exact answers from October and November, with any figures it has revised since. Only forward results count, so
  nothing scores on them.
- Any history that EODHD stops serving. The old Argus folder would then be the only copy, so it stays where it is.

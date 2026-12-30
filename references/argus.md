# What comes over from Argus

Argus is the repository that Poros replaces. Working code is taken only where an M1 ticket needs it, and all of it comes
from `btimothy-har/argus` at commit `00a9a9d`. Read that repository and never change it.

| Piece | Verdict | What changes |
| --- | --- | --- |
| `reference/identity.py`, `reference/registry.py` | Left behind | They join by ISIN and name. Poros follows the FIGI, and has a register of its own ([41](decisions/041-poros-issues-its-own-security-ids.md)) |
| `providers/eodhd/` client and redaction, `capture/archive.py`, `capture/eodhd*.py` | Written anew, with ideas taken | Capture is a fixed list of plain requests ([23](decisions/023-capture-is-a-fixed-list-of-requests.md)), and landing has manifests ([22](decisions/022-landing-is-files-with-manifests.md)) |
| Model `Capture` | Left behind | Manifests take its place ([22](decisions/022-landing-is-files-with-manifests.md)) |
| Model `ReferenceSecurityIdentity` | Left behind | The same |
| `raw/` parsers | Keep the field mappings | ClickHouse reads the landed files ([22](decisions/022-landing-is-files-with-manifests.md)). Whether Python parses any rows is not settled |
| `reference/build.py`, `inputs.py` | Left behind, with one idea taken: the next ID is the highest plus one, under a table lock | The same |
| Tests | Written anew | Those for the raw tables are around ClickHouse, those for the IDs around the register |

**Left behind:** `server/` (a smaller settings module replaces it), the old migration files, the identifier mapping,
`reference/securities.py` and the trading-state tables (Phase 2, when the universe varies by date), anything before the
October restart, and the old development IDs. Nothing stored depends on
the old numbers.

## What fetching data fresh loses

Poros fetches its history again and exports none from Argus (decision [16](decisions/016-history-is-fetched-fresh.md)).
The past comes through the same daily requests as the present (decision
[30](decisions/030-data-starts-around-2005-and-a-dataset-keeps-one-endpoint.md)). What can't be fetched again:

- EODHD's exact answers from October and November, with any figures it has revised since. Only forward results count, so
  nothing scores on them.
- Any history that EODHD stops serving. The old Argus folder would then be the only copy, so it stays where it is.

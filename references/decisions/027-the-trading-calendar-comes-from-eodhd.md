---
status: active
---

## 27. The trading calendar comes from EODHD's exchange details

Without a calendar, an empty answer on a holiday and one from an outage look the same.

- **Weighed:** a Python calendar library, to be used if EODHD had no calendar.
- **Why:** EODHD serves it on the current plan, checked on 28 December 2026: holidays with date and name, early-close
  days, working days and opening hours. It then goes through the same layers as all other data.
- **Cost:** the provider's calendar is trusted, and how far back it reaches was not tested.

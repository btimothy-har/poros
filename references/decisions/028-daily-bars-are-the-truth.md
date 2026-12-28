---
status: active
amends: [4]
---

## 28. Daily bars are the truth, with no nightly intraday

When a day holds both the stop and the target, the stop counts first and the exit is marked ambiguous. Minute bars may
be fetched for that one name and day, to say which was really hit first. This is the one exception to decision 4. The
details belong to the trading side and are not settled.

- **Weighed:** a nightly pull of minute bars for the universe, and daily bars rebuilt from them.
- **Why:** EODHD says its 1-minute bars for NYSE and NASDAQ go back to 2004, so they can be fetched later. They come one
  ticker at a time, about 503 requests a night against one. Daily bars rebuilt from them would not match the official
  ones, whose open and close are auction prices.
- **Cost:** counting the stop first errs against the book, and an exit stays ambiguous until somebody fetches the
  minute bars. The count of such exits shows whether a nightly pull is ever worth it.

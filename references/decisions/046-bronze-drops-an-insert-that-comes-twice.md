---
status: active
areas: [core/poros/warehouse/raw]
amends: [39]
---

## 46. Bronze drops an insert that comes twice

Settled on 30 December 2026, by the agent who did the work and the Foreman, the agent who runs it.

The client in the lock file, clickhouse-connect 1.14.0, treats every insert as safe to send again. It was tried against
ClickHouse 26.8.78.4, with a proxy that let the server take an insert of 1,000 invented rows and then lost the answer:

| What the client got back | Inserts the server took | Rows | The call |
| --- | --- | --- | --- |
| The answer | 1 | 1,000 | returned |
| Connection closed | 2 | 2,000 | returned as if fine |
| Connection reset | 2 | 2,000 | returned |
| Closed after the progress headers only | 2 | 2,000 | returned |
| Nothing until the client's timeout | 1 | 1,000 | raised |
| A 503 | 1 | 1,000 | raised |
| Closed every time | 2 | 2,000 | raised |

- **Each bronze table has a deduplication window** (`non_replicated_deduplication_window`, 100). ClickHouse keeps a hash
  of each of the last inserts' rows, and drops an insert whose hash it has. The replay comes a tenth of a second after the
  first, and only one load runs at a time, so 100 is far more than it needs.
- **No token.** The default hash covers the rows, and a replay has the same ones. Two captures never do, since every row
  carries its capture.
- **It is a setting, so nothing is rebuilt.** On a table with rows, the `ALTER` left its parts as they were and made no
  mutation. The rows already there are not remembered.

**Weighed, and why not:**

- **Keeping the client from sending again:** nothing turns it off for `insert`. `raw_insert` is not sent again, but the
  loader would then have to build the insert's bytes itself, on the path that keeps numbers exact.
- **A token from the capture, and a window large enough to keep every capture:** it would refuse the same capture by any
  path, also a legitimate load after its rows were deleted. Only the client's replay is known to happen.

**Cost:** a table remembers rows that were deleted by hand, and refuses them without a word
([what to do](../bronze.md#after-a-delete-by-hand)). And the three `ALTER` statements run at every load.

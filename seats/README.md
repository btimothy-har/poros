# The seats' files

One file, `<seat>.yaml`, for each seat: its model, its effort, whether it resumes, what wakes it, and its prompt. What a file may
say is in [the thinking side](../references/thinking.md#a-seat).

| Seat | Does |
| --- | --- |
| [`researcher`](researcher.yaml) | Writes theses with dated claims, once the day's prices are in |
| [`judge`](judge.yaml) | Rules on one claim that is due, with a fresh head for each |

Every file here but this one has to be a seat's file that the harness can read, or `make check` fails, and an example
would be taken for a seat.

**This repository is public, and what is pushed cannot be taken back.** A seat's file holds no key, no limit, no
budget, no sizing number, no market data and nothing that a seat wrote.

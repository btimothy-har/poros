# The words

## The loop

| Word | Meaning |
| --- | --- |
| Engine | What Poros as a whole is to be: it trades and invests on its own, on paper. In stage 2 and on the pages about the joint, the Rust program `poros-trade`, which executes |
| Stage | One of the [three steps](../docs/roadmap.md#the-three-stages) in which the engine is built |
| Session | One day on which the US market trades. The loop runs once for each. [`market_data.trading_days`](silver.md#market_datatrading_days) says which days are |
| Loop | What happens for one session, from capture to the scorecard: [architecture](architecture.md#the-loop) |
| Conversation | What the agent remembers across its turns. Claude Code calls it a session |
| Seat | A decision-making role in the loop whose decisions can be scored on their own: Regime, Trader, Position manager and Researcher |
| Regime | The seat that says trade, reduce or stand down |
| Risk scale | Regime's number from 0 to 1, which sizing multiplies by |
| Stand down | To decide that it is not the right time to trade. It is scored like any other decision |
| Researcher | The seat that writes theses and plans. It is built first, in stage 1 |
| Thesis | What a seat believes of one company, with what would prove it wrong and one to ten claims: [the thinking side](thinking.md#theses-claims-and-verdicts). It is never edited, and a later one replaces it. From stage 3 a trade needs a live one of the Researcher's. In a plan, `thesis` is so far only a text with the reason for the trade |
| Claim | A statement of a thesis that can be checked from its own words, with the day it is due and the probability that it comes true |
| Verdict | What another seat than the writer found of a claim once it was due: it came true, it did not, or it cannot be told. A claim gets one, for good |
| Conviction | What a seat may state about a trade, and the sizing code reads. It is not a size |
| Scorecard | The code that compares the book with SPY and says whether there is an edge |
| Book | All that Poros holds on paper: positions and cash |
| Event log | The append-only record of every step of the loop. The ledger can be rebuilt from it |
| Plan | What a seat writes for one position: [the joint](joint.md#a-plan). It is never edited, and a new version replaces it. It never has a size |
| Event | One thing that happened to a plan, as the engine told it |
| Ledger | The account of cash and positions |
| Replay | The loop run again over past sessions. It proves mechanics, never edge |
| Forward | Decided before the outcome was known. Only forward results count |

## The data

| Word | Meaning |
| --- | --- |
| Capture | One request to a provider and the response to it, landed. When the answer comes in pages, all of them together are one capture. A second fetch is a new capture. Also the folder that does it |
| Today's state | What the provider only tells as it is now, and never as it was: the symbol list, the symbol changes, the earnings calendar, the economic events, the ID mapping and a company's fundamentals |
| Lookup | A seat's question about one company, answered from the archive or by the provider: [the thinking side](thinking.md#looking-up-a-company) |
| Landing | The first layer: each response as received, in compressed files. Once written, a file never changes |
| Archive | The folder that landing is in, `POROS_ARCHIVE_DIR` |
| Manifest | The small file of each capture that says what it is. Without one, a landed response does not count |
| Bronze | The second layer: what landing holds, typed, with nothing removed. The database `eodhd_raw` |
| Reference | The database in ClickHouse for what models join to and no provider sends: the copy of codes, members and sectors |
| Raw tables | The tables in the database `eodhd_raw` that the loaders fill, as against the dbt models built from them |
| Silver | The third layer, in the database `market_data`: one clean row for each security and session, for the universe's members and SPY. So far it has [the members' daily prices](silver.md) |
| Clean | Checked, and not repaired: a row that cannot be right fails the build |
| Gold | The fourth layer: only what a seat or the scorecard reads |
| Model | In the data, a SQL transformation of dbt's. In a seat, a language model |
| Universe | A named set of securities, which says what is priced, scored and tradable, each with the days on which it is in: [universes](universe.md). The first is a snapshot of the S&P 500 |
| Spine | Our word for the three tables of the database `reference`, which say which security a bronze row belongs to, and who is in which universe on a day. A daily copy of what Postgres holds: [the spine](spine.md) |
| Member | A security that is in a universe on a day |
| Member file | A list of the members of one universe on one day, by the provider's codes |
| Admitted | A security is admitted when its code has passed the checks. It gets its security ID then, which means that we know who it is. It is in no universe by that. Every plain share is admitted by itself each day |
| Security | One share class. Two classes of one company are two securities |
| Security ID | Poros's own lasting number for a security. The provider's codes can be reused, and this never is |
| Register | The record of all security IDs, and of which codes and FIGIs each had and when: [identity](identity.md) |
| Code | The provider's name for a security in its files, mostly the ticker. It can be renamed and reused |
| FIGI | A public identifier of one share class. It stays when the ticker changes |
| CIK | The number that the US securities regulator gives a company. Its share classes have the same one |
| Moment of capture | When a response arrived. What a code means depends on it, and not on the session |
| Observation | What the provider's ID mapping showed for the whole market at one moment of capture |
| Followed | A security is followed when its FIGI is seen under another code, and that code becomes its own |
| Flag | What the register asks a person to look at. While it is open, the security's code is in doubt. Only one on a member sends an alert |
| Intraday | Within a session: anything finer than daily bars |

## Names

| Name | What it is |
| --- | --- |
| EODHD | The provider of market data |
| SPY | An exchange-traded fund that tracks the S&P 500. The benchmark, never traded |
| IBKR | Interactive Brokers, only ever a broker and not in v1 |
| `poros-trade` | The Rust program in `trade`. The pages on the joint call it "the engine" |
| Airflow, DAG | The scheduler, and its word for a graph of tasks |
| Hopper | The separate tool that holds the tickets, one for each unit of work |
| drydock | The separate tool that supplies the bare server |
| Argus | The repository before Poros, with its history: [what may be taken from it](argus.md) |

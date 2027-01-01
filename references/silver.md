# Silver

Silver says what is true of a security on a day, as well as the provider told us. "Silver" is the word for this layer. Its
database in ClickHouse is `market_data`, and dbt builds it from [bronze](bronze.md) and [the reference tables](spine.md): see [dbt](dbt.md). It has two tables: [`daily_prices`](#market_datadaily_prices) and [`securities`](#market_datasecurities).
Why it is like this is in decision [51](decisions/051-silver-is-built-whole-and-checked.md).

**Read it only when its last build has passed.** The checks run when the new table is already in place, so after a build that
failed them the bad rows are there to be read. The build's result says so, and nothing in the table does.
On the server that is the last run of the DAG [`market_data.daily_prices`](deploying.md#the-models-dags), and its signal comes only after a
build that passed.

## `market_data.daily_prices`

One row for each security and day that it has a price while it is a member of a universe that the model builds.

| Column | Type | Is |
| --- | --- | --- |
| `security_id` | `Int64` | [Poros's own number](identity.md) for the security, which never changes hands |
| `date` | `Date` | The day that the prices are about |
| `open`, `high`, `low`, `close` | `Nullable(Decimal(38, 18))` | The prices as the provider sent them |
| `volume` | `Nullable(Decimal(38, 18))` | The volume as sent. The provider adjusts it for later splits, so it can have decimals. It can be zero |
| `adjusted_close` | `Nullable(Decimal(38, 18))` | The provider's own adjusted close as sent. **No check covers it,** and [it can be negative](data-quality.md#adjusted_close-can-be-negative) |
| `arrived_at` | `DateTime64(6, 'UTC')` | When the capture arrived that the row is from. For the history that is long after the day |

**Nothing is ours but the ID and the choice of the row.** No price is adjusted for a split or a dividend, no missing day is
filled in, and nothing is rounded.

### Which rows are in it

- **The members of every universe that the variable `universes` in `dbt_project.yml` names,** on the days they are members.
  Those are `sp-500` and `benchmarks`, whose one member is SPY ([universes](universe.md#benchmarks)).
- **One row for a security and day,** also when the security is in two of them.
- **A row does not say which universe it is from, and not every security here may be traded.** For that, ask
  [`reference.universe_members`](spine.md#the-tables) for the universe by its name.
- **Only where the code was surely the member's** when the capture arrived, [as the spine tells it](spine.md#the-query).
- **Of a day that was captured more than once, the newest capture's row.** That goes by security: when the newest capture
  lacks the member, or arrived while its code was in doubt, the row of the capture before stays.
- **Every build starts from nothing.** When the register takes a code or a member back, its rows are gone with the next build.
- **A missing row does not say why.** The market was closed, the member was not listed yet, its code was in doubt, or the
  provider had none.

### What is checked

A row that breaks one of these fails the build, by the name of the check. Nothing is dropped or changed to pass. What the
checks take for granted about the provider is in [data quality](data-quality.md#what-silver-takes-for-granted).

| Check | Says |
| --- | --- |
| `one_row_for_each_security_and_day` | No security has two rows for a day. Two in one capture both come through, so that this finds them |
| `security_id_is_there` | The ID is there and is not 0 |
| `open_is_there_and_above_zero`, and the same for `high`, `low` and `close` | The price is not missing, zero or negative |
| `high_is_not_below_low`, `…_open`, `…_close` | The high is the highest |
| `low_is_not_above_open`, `…_close` | The low is the lowest |
| `volume_is_not_negative` | A missing volume, zero and decimals pass |

## `market_data.securities`

One row for each admitted security, **as it is today**: what a seat reads to get from a ticker to an ID, and from an ID to a
name. The seat's and the engine's users may read it. Why it is like this is in decision
[64](decisions/064-a-seat-finds-a-security-in-one-model.md).

**It is no record of an earlier day.** No replay may read it as the past: a code, a name and a universe here are those of
today, and may not have been so on the day that is replayed.

```sql
SELECT security_id, code, name, code_in_doubt FROM market_data.securities WHERE code = 'AAA';
SELECT code, name, universes FROM market_data.securities WHERE security_id = 7;
```

| Column | Type | Is |
| --- | --- | --- |
| `security_id` | `Int64` | [Poros's own number](identity.md), which a plan and a [lookup](thinking.md#looking-up-a-company) take |
| `code` | `String` | The code that it holds, also while in doubt. Empty when it holds none, as after a person closed it |
| `code_in_doubt` | `Bool` | A [flag](identity.md#flags) stands on it. A lookup by its ID is refused |
| `listed` | `Bool` | The symbol list of the row has its code |
| `name`, `type`, `exchange` | `String` | As that list has them. Empty when not listed, and while in doubt, because what the list has under the code may then be another company's |
| `universes` | `Array(String)` | The universes that it is a member of today, in New York |
| `list_arrived_at` | `Nullable(DateTime64(6, 'UTC'))` | When the symbol list arrived that the row is built from. Null without one |
| `register_known_at` | `Nullable(DateTime64(6, 'UTC'))` | The newest moment of capture that the register knew |

- **A security that is gone** is `listed = 0`. While its flag is open it is also `code_in_doubt`, and once a person closed its code, `code` is empty.
- **The list is the newest of the day that the register knows, or before,** as [an admission](identity.md#the-command) pairs them. So a newer list is never read beside an older register, and when the day's ID mapping failed, the names are a day old.
- **A code that is twice in a list** gives one row, and one of the two is taken.
- **It is built from the last copy of the register,** so a person's decision counts in it after the next copy and build.

### What is checked

| Check | Says |
| --- | --- |
| `one_row_for_each_security` | No security has two rows |
| `security_id_is_there` | The ID is there and is not 0 |
| `no_code_is_on_two_securities` | No code is on two rows |
| `a_code_in_doubt_has_no_name` | `name`, `type` and `exchange` are empty while in doubt |

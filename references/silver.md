# Silver

Silver says what is true of a security on a day, as well as the provider told us. "Silver" is the word for this layer. Its
database in ClickHouse is `market_data`, and dbt builds it from [bronze](bronze.md) and [the reference tables](spine.md): see [dbt](dbt.md). It has one table so far.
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

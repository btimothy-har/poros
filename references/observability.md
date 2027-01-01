# Observability

`poros capture`, `poros load`, `poros identity observe`, `poros identity admit --all`, `poros universe copy` and the builds of the models send records of their runs to [Pydantic Logfire](https://pydantic.dev/docs/logfire/), and three alerts there watch the server's (decision [32](decisions/032-logs-and-alerts-go-to-logfire.md)). Nothing else in Poros reports anything yet.

| Setting | Meaning |
| --- | --- |
| `LOGFIRE_TOKEN` | A write token of the Logfire project. Without one, nothing is sent and nothing fails |
| `LOGFIRE_ENVIRONMENT` | Where the records come from: `dev`, `staging` or `prod`, and `dev` unless set. **The server's is `prod`,** the only one that the alerts look at |

## What is sent

### By capture

Each record is sent when its run or capture ends, however it ends. A process that is killed sends none for what was still running, which the second alert is for.

| Field | In `capture run` | In `capture` |
| --- | --- | --- |
| `job` | `daily` or `backfill`, or `by hand` for a run that no DAG started | The same |
| `missing` | Whether it was `--missing`, or else one session | |
| `landed` | How many captures landed | |
| `still_missing` | Sessions still missing for each dataset, as in `{"bars": 0, "splits": 1, "dividends": 1}`. Only with `--missing`, and only of the sessions that the job looks after: the last 10 weekdays for `daily`, the older ones for `backfill`. For `news` they are calendar days, and `daily` counts today too. For `symbols`, `symbol-changes`, `earnings-calendar`, `economic-events`, `exchange-details` and `id-mapping` it is today alone, so 0 or 1, and they are left out for `backfill` | |
| `dataset`, `session` | | What was asked for |
| `bytes` | | Size of the response, once it has landed, or of all pages together |
| `pages` | | Only of `id-mapping` and `news`, once it has landed: how many pages it had. It is one record, not one for each page |
| `seconds` | How long it took | How long it took |
| `result` | `ok` or `failed` | `ok` or `failed` |
| `error` | Only on a failure, see below | Only on a failure, see below |

`error` is the message that the command prints, such as `bars for 2027-01-04: HTTP 403`. A run in which several parts failed has all their messages, with `; ` between them. For an error that is not the command's own, such as a full disk, it is only the error's type.

### By load

`poros load` ([bronze](bronze.md#loading)) sends one record for each run, `load run`:

| Field | Holds |
| --- | --- |
| `job` | `daily`, `daily-news` for the load of news, symbol changes, the earnings calendar and the economic events, `daily-calendar` for the load of the trading calendar, or `by hand` for a run that no DAG started |
| `captures` | How many captures it added for each dataset, as in `{"bars": 1, "splits": 0, "dividends": 1}`. One without rows is not counted |
| `rows` | How many rows it added for each dataset |
| `untyped` | How many [values it did not type](bronze.md#a-value-that-cannot-be-typed) in the rows it added, for each dataset. Always 0 for bars. They don't make the run fail |
| `seconds`, `result` | As for capture |
| `error` | Only on a failure: what was not loaded, see below |

- **A capture that cannot be loaded** is in `error` by its file, as in `1 captures not loaded: bars/2027-01-04/20270105T013000.123456Z.response.gz`. Ten are named for each dataset, and the others counted. The reason can hold the provider's words, so it is only in the task's log.
- **When ClickHouse fails,** `error` names the dataset and the kind of error, as in `bars not loaded: ClickHouse failed (OperationalError)`, with ClickHouse's own code when it gave one. OperationalError without a code mostly means that it cannot be reached.

### By observe

`poros identity observe` ([identity](identity.md#observing)) sends one record for each run, `observe run`:

| Field | Holds |
| --- | --- |
| `job` | What was given as `--job`, or `by hand` |
| `observed` | How many mappings the register took |
| `arrived_at` | The moment of the newest of them. Not there when there was none |
| `followed` | How many times a security was followed to another code |
| `flags_raised` | How many flags this run raised |
| `flags_open` | How many flags are open after it, older ones included, on any security |
| `flags_open_on_members` | How many of those are on a security that is in a universe today, in New York. The alert reads this one |
| `seconds`, `result`, `error` | As for capture. `error` names the mappings that could not be observed, and why |

They are counts only: **no FIGI and no CIK is ever sent.** `poros identity flags` says which security it is.

### By admit

`poros identity admit --all` ([identity](identity.md#the-daily-admission)) sends one record for each run, `admit run`. A run with named codes or with `--look` sends none:

| Field | Holds |
| --- | --- |
| `job` | What was given as `--job`, or `by hand` |
| `admitted` | How many securities got an ID |
| `already_there` | How many codes a security had already, with that FIGI |
| `refused` | How many codes failed each check, as in `{"another_type": 2, "no_figi": 1}`. They don't make the run fail |
| `seconds`, `result`, `error` | As for capture. `error` says why nobody could be admitted, or that there were more than `--at-most`. The three counts are not there then |

The reasons are `another_type`, `another_exchange`, `not_in_mapping`, `no_figi`, `two_figis`, `figi_on_two_codes`, `figi_of_another_security` and `code_of_another_security`. **No code, FIGI or CIK is sent.**

### By copy

`poros universe copy` ([the spine](spine.md#the-copy)) sends one record for each run, `copy run`:

| Field | Holds |
| --- | --- |
| `job` | `daily`, or `by hand` for a run that no DAG started |
| `rows` | How many rows each table has now, as in `{"security_codes": 1, "universe_members": 1, "security_sectors": 1}`. Not there on a failure |
| `seconds`, `result` | As for capture |
| `error` | Only on a failure: the store and the kind of error, as in `not copied: Postgres failed (OperationalError)`. For ClickHouse with its own code when it gave one, as for load |

### By build

A build of a model by its DAG ([deploying](deploying.md#the-models-dags)) sends one record for each try, `build run`. dbt has no way to do so, and its image has no Poros in it, so [`dbt/reported_build.py`](../dbt/reported_build.py) starts dbt and sends it:

| Field | Holds |
| --- | --- |
| `job` | The DAG, such as `market_data.daily_prices`, also when somebody started it by hand. `by hand` when the script itself is started without a DAG's name. `make dbt` and a `dbt` that is started by hand send nothing |
| `model` | The model's name in the project, such as `daily_prices` |
| `models` | How many models the whole project has, which [the second alert](#no-good-daily-run-in-26-hours) reads. Not there when dbt failed before it had read them |
| `good` | Whether the model was built, and how many of its tests passed, as in `{"model": 1, "test": 12}` |
| `seconds`, `result` | As for capture. `failed` also when only a test of dbt's failed |
| `error` | Only on a failure: how dbt ended, and whether the model or which of its tests failed, as in `dbt build ended with 1: one_row_for_each_security_and_day (fail)`. Ten are named, and the others counted. When ClickHouse gave a code it is there with its name, as in `daily_prices (error, ClickHouse's code 159 TIMEOUT_EXCEEDED)` for a query that ran into [its limit](deploying.md#the-models-dags). The rest of ClickHouse's message can hold a row, so it is only in the task's log |

**A build of a model that dbt does not know is a failed one,** with `dbt built no model of this name`. dbt itself would end well.

### By turn

`poros waker run` ([thinking](thinking.md)) sends one record for each turn of the agent, `turn run`:

| Field | Holds |
| --- | --- |
| `job` | `waker` |
| `turn` | The turn's number, which `poros waker show` takes |
| `seat`, `seat_version` | The seat's name, and the number of the version that it ran with. Never its prompt |
| `steps` | How many steps the agent's program counted. Not there when it did not get to say |
| `seconds`, `result` | As for capture |
| `error` | Only on a failure: why, as in `it ran past its limit of 60 seconds`. Never anything that the agent or its program wrote |

**No message of the agent's and no text of an update is sent.** They are in Postgres alone.

### With every record

Logfire's SDK adds the environment, the version of Poros (but not for a build, whose image does not know it), the line of code that sent the record, and the machine: its name and ID, operating system, Python and process ID.

**When Logfire cannot be reached,** a command runs and ends as it would have. The record is lost after a second attempt, and the command warns on stderr. Enough lost records make the second alert fire although all is well.

## What is never sent

**The key, an address, a header, or anything the provider said.** EODHD takes its key in the address, so:

- **The stores' addresses and their own messages are left out too,** of the records and of what `poros load` and `poros universe copy` print. The logger of `urllib3`, which its client uses, stays at ERROR, because its warnings hold the address.
- **No automatic tracing is switched on,** of HTTP or of anything else. Never call one of Logfire's `instrument_` functions for `httpx`.
- **No exception is attached to a record.** That is why the records are logs and not Logfire's spans, which attach an exception with its traceback and its causes.
- **Logfire's scrubbing is not relied on.** It stays on, except that it would blank out every value named `session`.

`core/tests/test_capture_records.py` checks this for capture over every byte that would have been sent, `core/tests/test_load_records.py` for load, `core/tests/test_identity_command.py` checks that observe and admit send no FIGI and no CIK, `core/tests/test_universe_copy.py` checks both for copy, and `core/tests/test_dbt.py` checks the build.

## The alerts

They run over Logfire's `records` table. The tests run these queries as they stand here.

### A run failed

| Setting | Value |
| --- | --- |
| Check every | 1 hour |
| Look at rows from | The last hour |
| Notify | On every check with rows |

```sql
SELECT trace_id, start_timestamp, span_name, attributes->>'job' AS job,
  attributes->>'model' AS model, attributes->>'error' AS error
FROM records
WHERE service_name = 'poros'
  AND deployment_environment = 'prod'
  AND span_name IN ('capture run', 'observe run', 'admit run', 'copy run', 'load run', 'build run', 'turn run')
  AND attributes->>'result' = 'failed'
```

The captures of both jobs count here, the observe runs, the admissions, the copies, the loads, the builds and the agent's turns. `span_name` says which it was, and `job` whose. **When a load names a capture,** the alert comes back every day until [somebody has looked](bronze.md#a-capture-that-cannot-be-loaded). **When it is an `observe run`,** no security was followed or flagged by the mappings that `error` names, or by any when it names none ([deploying](deploying.md#the-daily-observe)). **When it is an `admit run`,** nobody new was admitted, and `error` says why. When it is that there are too many, [somebody has to look](deploying.md#the-daily-admission). **When it is a `copy run`,** the models go on reading the last good copy ([deploying](deploying.md#the-daily-copy)). **When it is a `build run`,** `model` says which model, and `error` what failed of it. A failure of `price_gaps` by `no_security_lacks_a_session_lately` [comes back each day for up to 7 days, and may have no fix](silver.md#market_dataprice_gaps). `daily` itself can have ended well. A model whose query failed has its old rows, or [some of the new ones](dbt.md#adding-a-day-without-a-rewrite), and one whose test failed has the rows that the test found. **When the message names `symbols`, `symbol-changes`, `earnings-calendar`, `economic-events`, `exchange-details` or `id-mapping`,** and the retries of `daily` fail too, that day can only be had until midnight in New York ([landing](landing.md#todays-state)). **When it is a `turn run`,** the agent failed at one update, which is [not tried again](thinking.md#the-waker). **When a load run of the job `daily-news` failed,** some of the news, the symbol changes, the earnings calendar or the economic events was not loaded, and `error` says what. The models of these are still built from what is there. **When one of the job `daily-calendar` failed,** the same holds of the holidays and early closes and `market_data.trading_days`. **When a capture run names `news`,** the next run asks again for the days that are missing. A day with `10000 rows or more` fails each time, and [comes back](landing.md#news) until it is older than the 10 days.

### No good daily run in 26 hours

| Setting | Value |
| --- | --- |
| Check every | 12 hours |
| Look at rows from | The last 2 days |
| Notify | On every check with rows |

```sql
SELECT count(DISTINCT CASE
    WHEN span_name = 'build run' THEN NULL
    WHEN attributes->'captures'->>'symbols' IS NOT NULL THEN 'symbol load run'
    ELSE span_name
  END) AS good_steps,
  count(DISTINCT CASE WHEN attributes->>'model' != 'price_gaps' THEN attributes->>'model' END) AS good_models,
  max((attributes->>'models')::int) - 1 AS models
FROM records
WHERE service_name = 'poros'
  AND deployment_environment = 'prod'
  AND (
    (span_name IN ('capture run', 'observe run', 'admit run', 'copy run', 'load run') AND attributes->>'job' = 'daily')
    OR (span_name = 'build run' AND attributes->>'job' != 'by hand')
  )
  AND attributes->>'result' = 'ok'
  AND start_timestamp > now() - interval '26 hours'
HAVING count(DISTINCT CASE
    WHEN span_name = 'build run' THEN NULL
    WHEN attributes->'captures'->>'symbols' IS NOT NULL THEN 'symbol load run'
    ELSE span_name
  END) < 6
  OR count(DISTINCT CASE WHEN attributes->>'model' != 'price_gaps' THEN attributes->>'model' END)
    < coalesce(max((attributes->>'models')::int) - 1, 1)
```

It gives no row when `daily` had a good capture, a good observe run, a good admission, a good copy, a good load of bars, splits and dividends and a good load of the symbol lists, and every model but `price_gaps` a good build. Otherwise it gives one, also when nothing arrived at all: `good_steps` is less than 6, or `good_models` less than `models`.

- **It never has to be pasted again for a new model.** Each build says how many models the project has, and the query asks for that many, or for one when no good build arrived. So the alert finds a new model whose DAG never ran, as soon as another one was built.
- **After a model was taken out,** its last good build still counts for up to 26 hours, and can hide for that long that another model has none.
- **`price_gaps` is not counted,** so `models` is one less than the project has. Its build also fails when everything ran and [a member lacks a day](silver.md#market_dataprice_gaps), which [the alert for a failed run](#a-run-failed) says. So no alert tells of a `price_gaps` that does not run: one that is switched off, was never built, or was killed.
- **It does not say which model is missing.** Airflow's screen does, by the DAG's name.
- **The two loads of `daily` send the same record.** The query tells them apart by the datasets in `captures`.
- **The load of news, symbol changes, the earnings calendar and the economic events is not asked for, and that of the trading calendar neither.** They record their jobs as `daily-news` and `daily-calendar`, so neither can fail this alert or stand in for a load of `daily`. A failed one is found by [the alert for a failed run](#a-run-failed), every day until it is put right. The builds of their models are counted like any other.
- **It asks for each kind of record,** so that none that is good can hide another that failed (decisions [42](decisions/042-daily-loads-bronze-in-a-task-of-its-own.md), [45](decisions/045-daily-follows-the-admitted-securities.md), [47](decisions/047-the-spine-is-copied-into-clickhouse.md), [52](decisions/052-each-model-has-a-dag-of-its-own.md) and [62](decisions/062-every-plain-share-is-admitted-each-day.md)). An observe run, an admission, a copy or a build that was killed or stopped at its limit sends no record, so only this alert tells of it. A build of `price_gaps` that was killed or stopped is told by neither.
- **Until the whole market was admitted by hand once,** there is no good admission, so this alert fires.
- **The good ones need not be of one run.** When the capture fails one day and the load the next, this alert can come about two hours later than it would for a single record. The alert for a failed run fires for both.
- **Of the first six only those of `daily` count.** A backfill that ends well says nothing about the newest sessions. Of the builds those of the models' DAGs count, whoever started them.
- **A model's DAG that is switched off** is found this way too, but for that of `price_gaps`, and what to do then is in [deploying](deploying.md#the-models-dags).
- **The query counts the 26 hours itself,** and the window only has to be longer.
- **It is checked every 12 hours** because Logfire allows a window of [at most four times the interval](https://pydantic.dev/docs/logfire/observe/alerts/#plan-limits), so 26 hours need a check every 6.5 hours or less often. The email can therefore come up to 12 hours after the 26 are over, and comes again at each check until a run ends well.
- **The server has to run `daily` every day,** weekends too. After a day without a run, it fires.

### A flag is open

| Setting | Value |
| --- | --- |
| Check every | 1 hour |
| Look at rows from | The last hour |
| Notify | On every check with rows |

```sql
SELECT trace_id, start_timestamp, attributes->>'job' AS job,
  attributes->>'flags_raised' AS flags_raised,
  attributes->>'flags_open_on_members' AS flags_open_on_members
FROM records
WHERE service_name = 'poros'
  AND deployment_environment = 'prod'
  AND span_name = 'observe run'
  AND (attributes->>'flags_open_on_members')::int > 0
```

It fires within the hour after a run that left a flag open on a member of a universe, also when that run failed over another mapping. A flag on any other security never fires it, and `poros identity flags` lists it. What to do then is in [identity](identity.md#when-the-alert-comes).

- **It comes again with every day's run until a person closes the flag.** So a second email is not a second flag: `flags_raised` says how many are new with this run, and `flags_open_on_members` how many are open on members. `flags_raised` counts those on other securities too. A flag that has ended by itself counts until it is closed.
- **A run that is killed after it raised a flag sends no record.** The next run that ends does, and counts the flag.
- **A run that cannot reach the database has no count of flags,** and does not fire this alert, but the one for a failed run.

## Creating them

Once, in Logfire's web app, by the project's owner. The free plan (Personal) has room for ten alerts and sends them by email only, to members of the organization.

1. Create a project and a write token in it. The token goes into the server's env file as `LOGFIRE_TOKEN`. The environment does not: `compose.yml` itself says `prod` ([deploying](deploying.md#the-env-file)).
2. Open **Alerts**, then **New alert**, then **Custom query**.
3. Name it, paste the query, and set the three values from its table.
4. Under **Send notifications to**, pick an email channel with your address. Without a channel, an alert shows up only in Logfire.
5. Choose **Create alert**, and do the same for the other two.

**Alerts that were created from an older version's queries** need them pasted in again:

| The alert has the queries of | Paste in |
| --- | --- |
| 0.8.0, which counts `price_gaps` too | The second, or it also fires when everything ran and a member lacks a day |
| 0.6.0 or 0.7.0, without `admit run` | All three. The third at once, or it also fires for securities in no universe |
| 0.5.0, without `build run` | All three. A model that is added later needs nothing more |
| Older, without `observe run` and `copy run` | All three |

Change the second one only after the first `daily` of the version that brings the tasks has ended well, and the models have been built after it: before that it would fire, because the records it asks for are not there yet.

**To see that they work:** before the server's first good run, the second alert has to fire at its first check. After one it reads OK.

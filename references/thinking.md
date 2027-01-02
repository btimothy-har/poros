# The thinking side

How the seats get their turns, what is kept of them, and what they can reach. One harness runs any number of seats. **So far this is a trial. The real program has been run
[by hand only](#what-real-turns-have-shown),** with invented seats and with those in [`seats/`](../seats/README.md). It is off, and no deploy starts it. Why it is built like this is in the decisions
[59](decisions/059-the-thinking-side-is-an-agent-in-a-sandbox.md), [60](decisions/060-a-seat-is-a-file-with-recorded-versions.md), [61](decisions/061-a-seat-keeps-notes-through-django.md),
[63](decisions/063-fundamentals-are-looked-up-not-captured.md), [65](decisions/065-a-thesis-has-claims-that-another-seat-rules-on.md), [67](decisions/067-what-wakes-a-seat-is-in-its-file.md), [76](decisions/076-a-seats-tools-come-from-an-mcp-server-in-django.md) and [77](decisions/077-a-prompt-says-what-a-seat-is-for.md).

```text
poros waker tell ──▶ queue ──▶ the waker ── starts one container for each turn ──▶ the sandbox
   the day's prices, due claims ──▶│                                                  │ its only way out
                    each message   ▼                                                  ▼
                               Postgres                                            the gate ──▶ Django's API, for a seat's tools
                                                                                      │                └──▶ ClickHouse, to read market data
                                                                                      └──────▶ the model's host
```

## A seat

A seat is a file `<seat>.yaml` in [`seats/`](../seats/README.md), or in the folder that `POROS_SEATS_DIR` names instead. It is public, as all of the repository is (decision [66](decisions/066-the-seats-files-are-in-the-repository.md)). Its name has small letters, digits and dashes, 50 at most, and begins with a letter. **No code names
a seat.** The file needs `model`, `effort`, `resume` and `prompt`, may have `wakes_on` and `universe`, and has nothing else:

```yaml
model: the name that the program knows the model by
effort: low       # or medium, high, xhigh, max
resume: true      # false: every turn begins a new conversation
wakes_on: [day]   # or claim, or both. Left out: only a person wakes it
universe: sp-500  # Left out: its theses can be on any company
prompt: |
  The seat's instructions, as plain text.
```

- **`wakes_on` is a list** of [what wakes the seat](#what-wakes-a-seat). A seat without it, or with an empty one, hears only what `poros waker tell` leaves.
- **`universe` names a [universe](universe.md) that is loaded,** and the seat's theses are on its members alone ([how](#theses-claims-and-verdicts)). A file that names another cannot be used, so load a new universe before the seat's file names it.
- **A test reads every file in `seats/`** with the harness's own reader, so one that it could not use fails the build, and not the server.
- **Each change is a version.** Before a turn the waker reads the file. When a value differs from the seat's newest version, it records the next one, numbered from 1 for each seat. A comment is
  no value. The database refuses to change or delete a version. Going back to old values is a new version too.
- **A turn points at the version it ran with,** and a plan at the turn that submitted it, in `thinking_submission`. So each result can be traced to a version.
- **A file that cannot be used makes its seat wait:** one that is missing, is not YAML, lacks a value, or has a wrong one or an unknown key. Its updates stay in the queue, the other seats go on, and when the file is right
  again the seat goes on by itself. `poros waker seats` says why a seat waits, and so does the waker's log. A reason names a line or a key, and never quotes the file.
- **A prompt says what the seat is for and how it works,** and at its end names what it can reach. It explains no tool and no table, because [the tools](#the-tools) do that themselves, and it does not have the engine's name.
- **The prompt is in Postgres and in the file that the program reads,** and in no log and no record.

| Command | What it does |
| --- | --- |
| `poros waker tell SEAT FILE` | Leaves the seat an update, and prints the update's number. Refuses a name that has no file |
| `poros waker seats` | Each seat with its newest version, how many updates wait, and `ready` or why it waits |
| `poros waker versions SEAT` | Each version with its values, the prompt among them |
| `poros waker notes SEAT` | Each of the seat's [notes](#notes), struck ones too |
| `poros waker theses SEAT` | Each of the seat's [theses](#theses-claims-and-verdicts), replaced ones too, without the texts |
| `poros waker thesis THESIS` | One thesis with its texts, its claims and their verdicts |
| `poros waker claims` | Each claim that is due and has no verdict, of any seat: the turns it had, and whether it `waits`, `has a turn now` or was [`given up`](#a-claim-without-a-verdict) |
| `poros waker show TURN` | A turn with its seat and version, the text it was given, and its messages |

### Its folders

```text
POROS_ROOT/thinking/seats/<seat>/
  permanent/              /permanent in the sandbox, writable
  transcripts/            /transcripts, writable
  instructions/CLAUDE.md  /instructions, read-only: the prompt, written again before each turn
  instructions/update.txt the turn's text, which the program reads as its input
```

The waker makes them. A turn gets its own seat's three and nothing of another's.

## Notes

A note is a short text that a seat wrote for its later turns. **It belongs to the seat,** and to no version or conversation of it, so it outlives both.

- **It is never changed.** It can be struck, with a reason, and then stays on record. A changed mind is a struck note and a new one. Each has the turn that wrote it, and a struck one the turn that struck it. The database refuses to delete a note, and to change one but for striking it once.
- **A seat sees and strikes only its own.** The [pass](#the-pass) says which seat asks, so no call names one.
- **They are few and short:** 1,000 characters for a note and for a reason, and 50 standing notes for a seat, both constants in `core/poros/thinking/notes.py`. A write over either is refused with what to do about it, and nothing is stored or trimmed.
- **A note is stored as the seat wrote it,** as a plan's thesis is. [See what that means for the login](#the-login).

The [tools](#the-tools) are `write_note`, `list_notes`, which gives the struck ones too when asked, and `strike_note`.

### What the program is given

The waker puts the notes before the update, in the turn's own text. The update is stored as it was left, and the turn keeps the whole text, with the sandbox's secrets taken out, which `poros waker show` prints.

| Turn | Before the update |
| --- | --- |
| The first of a conversation, so every turn of a seat that does not resume, and the first of a new version | A heading `Your standing notes`, and each note with its `id` and time, or `None.` |
| A later one | One line: how many notes stand, and that the tool `list_notes` lists them |

**The text goes to the program on its input,** and not as an argument, because 50 notes and a long update can be more than Linux allows one argument. The waker writes it to `/instructions/update.txt`, and a shell opens that file as the program's input. Of that folder the program reads only `CLAUDE.md` by itself.

### The program's own memory

It is switched off, so that a seat has one memory. The managed settings set both `autoMemoryEnabled: false` and the environment variable `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. The variable wins over the setting, and set here it wins over one that a seat puts into its own settings. **This is a design and no barrier:** a seat that wants to keep text still has `/permanent`.

## Theses, claims and verdicts

What a seat believes, in a form that can be checked later. The rules are in `core/poros/thinking/theses.py`, and why they are so is in decision [65](decisions/065-a-thesis-has-claims-that-another-seat-rules-on.md).

| | Is | Has |
| --- | --- | --- |
| Thesis | What a seat believes of one company | The [security's ID](identity.md), `price_assumes`, which says what today's price assumes, `view`, what the seat believes instead and why, `wrong_if`, which says what would prove it wrong, `horizon`, the day by when the price should have come round, and 1 to 10 claims |
| Claim | A statement that somebody else can check from its own words | `statement`, `due`, a day, and `probability`, that it comes true |
| Verdict | What another seat found of one claim | `outcome`, which is `came_true`, `did_not` or `cannot_tell`, and `evidence` |

- **Nothing of it is ever changed.** The database refuses to change or delete a row of any of the three. Each has the turn that wrote it, a claim through its thesis.
- **A seat has one current thesis about a security.** A later one names it in `replaces` and takes its place. One that names none is refused while there is a current one, and the reason has the number of that.
- **The claims of a replaced thesis stay,** and are ruled on all the same.
- **A claim gets one verdict, and not from the seat that wrote it,** whatever that seat's version.
- **A thesis is taken or refused whole.** A refusal says which rule was broken, and in which claim. Nothing is trimmed.
- **A security has to be admitted. One whose code is [in doubt](identity.md#flags) is taken:** the doubt is about the provider's code, and our ID still means the same company.
- **Where the seat's file names a [universe](universe.md), the security has to be a member of it today,** by New York's day. Else the thesis is refused, also one that is to replace another about a company that has left since.
- **A thesis from before 2 January 2027 can lack `price_assumes` and `horizon`,** which were not asked for then. The list gives `null` for both, and the page says so. No old row was changed.
- **The texts are stored as the seat wrote them,** as a note is. [See what that means for the login](#the-login).

| Tool | What it does |
| --- | --- |
| `hand_in_thesis` | Hands in a thesis, as below. Gives the thesis, its `id` and those of its claims |
| `list_theses` | The seat's own current theses, oldest first, with their claims and verdicts, and the replaced ones too when asked |
| `read_claim` | One claim of any seat, as a judge needs it: the statement, the security, `written_on`, `due`, and the verdict or `null`. **It has neither the probability nor the view** |
| `rule_on_claim` | Rules on a claim, with `outcome` and `evidence`. Gives the verdict |

```json
{"security": 1, "price_assumes": "…", "view": "…", "wrong_if": "…", "horizon": "2027-06-30", "replaces": null,
 "claims": [{"statement": "…", "due": "2027-03-31", "probability": "0.65"}]}
```

### Which day counts

**A day is New York's, for writing and for ruling,** as a session's is. The rule is `day_of` and `can_be_ruled_on` in `theses.py`, and nowhere else.

- **A claim is due on a later day than the one it is written on.** So nobody writes one about a day that has begun.
- **It can be ruled on once its due day has ended,** which is from midnight in New York. By then the session of that day has closed, also on a day with an early close, so no verdict comes before the close is known (hard limit 8). No calendar is needed.
- **Poros's own prices of that day come later,** with the daily run at 08:00 in New York. The refusal does not wait for them, as a claim need not be about a price. [The waker does](#what-wakes-a-seat), before it wakes a judge.

### The caps

Constants in `theses.py`, over which a request is refused:

| What | At most |
| --- | --- |
| `price_assumes` | 5,000 characters |
| `view` | 10,000 characters |
| `wrong_if` | 2,000 characters |
| `statement` | 500 characters |
| `evidence` | 2,000 characters |
| Claims of a thesis | 10, and 1 at least |
| `due` and `horizon` | 366 days after the day of writing, and a day later than it at least |
| `probability` | Above 0 and below 1, a text with 4 digits after the point |

## The pages

What the seats did, for a person to read, in a browser. Django renders them, with no script and one stylesheet of our own, light or dark by the reader's setting. Why they are so is in decision
[68](decisions/068-the-pages-are-read-only-and-behind-a-login.md). The service `pages` serves them, [and nothing else](#their-service). The first user is [made by a command](deploying.md#the-pages).

| Page | Shows |
| --- | --- |
| `/`, the seats | Each seat that has had a turn: its versions with model, effort, resume, what wakes it, its universe and when each was recorded, each version's prompt behind a click, its 10 newest turns, and its standing notes |
| `/theses/` | All theses, newest first: seat, security, the day it was written, how many claims are open, due and ruled, and what replaced it |
| `/theses/{id}/` | The horizon, what the price assumes, the view, what would prove it wrong, each claim with its due day, probability and verdict, and the ways to the turn that wrote it, the turn that ruled, and the thesis before and after |
| `/waiting/` | The claims that are due and have no verdict, the oldest first, each with the turns it had and whether it waits, has a turn now or was [given up](#a-claim-without-a-verdict) |
| `/turns/{id}/` | What woke the turn, what it was given, how it ended, its version, its messages in order, and the plans, notes, theses, verdicts and lookups that it wrote |

- **A security** is named by its ID, and by the code it has now where Postgres has one.
- **Times are in UTC.** A claim is due once its day has ended in New York, [as for a judge](#which-day-counts).
- **A message is made readable:** the model's words, each tool call with its input, each result. One of more than 1,500 characters or 25 lines is cut, with the whole behind a click. A line of a kind or a shape that the
  page does not know is shown as it is.

**What they never show:** a turn's pass, of which Postgres has only a hash, a login or a key, and the environment. The service is not given the sandbox's secrets, the provider's key or a token.
**What a stored text might hold is masked** in every answer: what has the shape of a key or login of the model's host (`sk-ant-…`), a `Bearer` token, a key in a URL's query, or a password in a URL. **This is the second
guard, and no proof.** The first is the waker, which takes the sandbox's own secrets out of every line before it is stored. A secret that is encoded, or of another shape, is shown, and notes, theses and the other
texts that a seat writes are stored as it wrote them ([see the login](#the-login)).

**They show no prices or news of their own, no chart and no score,** and nothing on them updates by itself. A transcript does hold what a seat was given, prices and a company's figures among it.

### Their service

`pages` in `compose.yml`, in the profile `thinking`. It runs `poros.project.pages_wsgi`, whose settings and URLs are its own, so the API's paths, `/seats/…` and `/api/…`, are not there.

- **Every page needs Django's login,** and answers without one with the way to it. Django's admin is not installed.
- **Only `GET` is answered, and the login's `POST`.** So nothing there changes a record, and there is no way to log out: a login lasts 7 days.
- **Its port is published on the loopback address of the machine only,** `POROS_PAGES_PORT`, 8090 when left out. Nothing opens it to a network. It answers to the names `localhost` and `127.0.0.1` alone, and to [one more if it is set](deploying.md#the-pages).
- **The gate does not let the sandbox through to it,** and the sandbox's network does not reach it.
- **It needs `POROS_PAGES_SECRET_KEY`,** 50 characters or more, with which it signs its logins, and does not start without.

## The waker

`poros waker run`, in `core/poros/thinking/turns.py`. It gives one turn at a time over all seats, in [this order](#the-order). Only the updates of a seat that waits are passed over.

- **An update is a text for one seat.** `poros waker tell` leaves one, and the waker makes one when something [wakes a seat](#what-wakes-a-seat).
- **A turn is one run of Claude Code** in print mode, in a container that lives as long as the turn.
- **With `resume: true` the turns of one version are one conversation,** whose ID Poros chose: the first starts it, and every later one resumes it. A new version begins another. With `resume: false` every turn does.
  Claude Code calls a conversation a session, which is a trading day here.
- **When the first turn of a conversation fails, the next update begins another one,** because nobody can tell whether the program knows the ID. After a later turn that
  fails, the conversation goes on. **An update whose turn failed is not tried again,** but its text stays in the conversation, and the agent may still act on it.
- **The turn's text,** [the notes](#what-the-program-is-given) and the update, is what the program reads as its input.
- **Each line that the program writes is a message,** stored as it comes. The waker takes the sandbox's secrets out first. It finds them as they are, and not when the agent has
  encoded them.
- **A turn fails** when the program ends with another code than 0, says in its last line that it failed, writes no result, or runs past its limit. Then
  it is interrupted, and removed 10 seconds later. Each turn sends [a record](observability.md#by-turn).
- **A turn that does not reach its tools fails too, and at once.** The program says in its first line whether it reached their server, and would go on without them: a turn that
  costs money and can hand nothing in. The waker removes it there. A server that is still `pending` in that line is let be, because the program goes on trying it, by its documentation. **The update is spent, as that of any failed turn:** nothing gives it another turn.
- **There is one waker, and one turn at a time.** A second waker refuses to start, and Postgres refuses a second running turn.
- **One that is stopped ends its turn with it.** One that was killed leaves the turn open, and closes it as failed when it starts again. Podman ends such a container by itself, 20 seconds after its limit.

| Setting | Meaning |
| --- | --- |
| `POROS_WAKER` | `on`, or the waker says that it is off and ends |
| `POROS_WAKER_TURNS_A_DAY` | After so many over all seats, updates wait until midnight UTC |
| `POROS_WAKER_TURN_SECONDS`, `POROS_WAKER_TURN_STEPS` | A turn's limits. The program itself counts the steps |
| `POROS_SEATS_DIR` | Another folder of [seats' files](#a-seat) than `seats/`, on the machine that podman runs on, by its full path. [A deploy](deploying.md#the-seats-files) ignores it |
| `CLAUDE_CODE_OAUTH_TOKEN` | The login of the program. `claude setup-token` makes one |
| `POROS_SANDBOX_CLICKHOUSE_PASSWORD`, `…_SHA256` | Of the user `sandbox`, as for [the engine's](joint.md#in-the-stack). Letters and digits only. The waker reads with it when the prices are in, and the API for [the tools `query` and `tables`](#the-tools). That user can only read, and only `market_data` |
| `POROS_GATE_HOLDS_LOGIN` | `on` to keep the login out of the sandbox, [below](#the-login) |

**None of the limits has a default,** and the waker refuses to start without one and names it. The seats' folder has one: `seats/`, which in the stack is the one beside `compose.yml`. They hold for the whole harness, and no seat has limits of its own.

## What wakes a seat

The rules are in `core/poros/thinking/wakes.py`, and why they are so is in decision [67](decisions/067-what-wakes-a-seat-is-in-its-file.md). **The waker finds out by itself, from Postgres and ClickHouse.** No DAG tells it, and it asks Airflow nothing.

| In `wakes_on` | The seat is woken | The update says |
| --- | --- | --- |
| `day` | Once on a day in New York, when that day's prices are in | The day, and the newest session that has prices |
| `claim` | Once for each claim that can be ruled on, has no verdict and is not the seat's own, when the prices after its due day are in | The claim's number, and what `read_claim` gives: neither the probability nor the view |

The texts are fixed in code and the same for every seat. What to do with them is for the seat's prompt to say.

### When the prices are in

**The waker looks when the newest session in [`market_data.daily_prices`](silver.md#market_datadaily_prices) arrived** (`arrived_at`), once a minute at most.

- **For `day`,** that has to be today in New York. **For a claim,** it has to be after the end of its due day there, and that session must not be older than the due day: one that was missed can arrive late, and has not the close that the claim waits for.
- **It goes by the newest session and not by the newest arrival,** because a backfill of old sessions arrives today too, and says nothing of yesterday's close.
- **A day without new prices wakes nobody,** and is not made up for on the next. That is so when the daily run failed, and on every morning that does not follow a session: Sunday, mostly Monday, and the day after a holiday. A claim that is due on a Saturday or a Sunday mostly comes up on Tuesday.
- **What this leaves out: the news lands every day.** A seat with `day` sleeps from Saturday to Tuesday, and reads the weekend's news only after Monday's session. Another word could later wake a seat on every day that the daily run ended, without changing `day`. There is none yet.
- **It does not know whether silver's checks passed.** A build that failed them has its rows in place, and wakes the seats all the same.
- **While ClickHouse cannot be read,** the waker's log says so once, no seat is woken by its file, and what a person left still gets its turn.

### The order

1. What a person left with `poros waker tell`, in the order it came.
2. `day`, by the seats' names.
3. `claim`, the oldest due day first. With several seats that take claims, each goes to one: the one whose last claim is longest ago, and never the writer.

**Claims leave a turn for each seat with `day` that has not had its day since midnight UTC.** The day's cap starts again then, which is the evening in New York, and claims that wait would else use up the new turns before the morning's prices. So the cap has to be higher than the number of seats with `day`, or no claim ever gets a turn.

**Nothing waits in the queue for it.** The waker stores such an update together with its turn, so a claim that no turn is left for stays a due claim, and comes up on a later day. The update has the day, and the claim if it is for one, and Postgres refuses a second one for the same day. So nothing comes twice when the waker starts again.

### A claim without a verdict

A turn can end, or fail, without one. The claim then comes up again on the next day in New York, in its place by due day, **three times at most over all seats**. After that it is given up, and `poros waker claims` shows it with its turns. A person can still tell a seat of it, which does not count.

## The sandbox

The container is the boundary, and Claude Code's own permissions are not: it runs with its prompts bypassed.

| | |
| --- | --- |
| User | Not root, with no capability and no way to gain one |
| Files | Everything is read-only but `/permanent` and `/transcripts`, which are [the seat's own](#its-folders) and stay, and `/tmp`, which goes with the container |
| The machine | Nothing of it is mounted but those two and the instructions, read-only. Podman's socket is not there |
| Network | `poros-sandbox`, which has no route out and no names from outside. Only the gate is on it too |
| Secrets | Two: the pass of its turn, and the program's login. **A shell in the sandbox can read both.** While the gate holds the login, only the first |
| Settings | `sandbox/managed-settings.json`, which belongs to root: transcripts are kept for 100 years, [the program's own memory](#the-programs-own-memory) is off, and web fetch is denied. Web search is not: it runs on the side of the model's host. Beside it `managed-mcp.json` names [the one server of tools](#the-tools) |

### The pass

The waker makes one for each turn, and the sandbox has it as `POROS_API_TOKEN`. By it the API knows the seat and the turn, so a request cannot name a seat. It is refused once its turn has ended. Postgres has only its
SHA-256, and the waker takes it out of every line that it stores.

### The gate

A Squid with the rules in [`sandbox/gate/squid.conf`](../sandbox/gate/squid.conf). It lets two things through:

| To | What |
| --- | --- |
| `api:8000` | `POST /seats/plans`, which takes [a plan](joint.md#a-plan) without a `seat`, which the server fills in, and `/seats/mcp`, the one address of [the tools](#the-tools). Nothing else. **No seat writes a plan yet,** and that door is there for when one does |
| `api.anthropic.com:443` | An encrypted tunnel that the gate cannot look into. Refused while [the gate holds the login](#the-login) |

**ClickHouse is not among them.** A seat reads it with [the tool `query`](#the-tools), and Django asks it.

**A seat reads the news** in [`market_data.news`](silver.md#market_datanews): a company's by its ID, that of some days, and a search by word.

**A seat finds a security's ID by its ticker,** or the ticker and name by the ID, in [`market_data.securities`](silver.md#market_datasecurities).

**What it refuses is in `POROS_ROOT/thinking/gate/refused.log`,** with the time, the host and the port, and nothing else of the request.

**What stays open:** with the tunnel, what the agent can read can go to the model's host under any account. With the gate holding the login, only under ours.
In both, the words of a web search go on from there to a search service.

### The login

| `POROS_GATE_HOLDS_LOGIN` | Who has the login | How the program calls the model |
| --- | --- | --- |
| Not set | The waker, which hands it to the sandbox. The gate does not use it | Through a tunnel to `api.anthropic.com` |
| `on` | The gate. The waker does not need it, and the sandbox never gets it | At `http://gate:8080`. The gate drops any login that the sandbox sent, adds its own, and refuses the tunnel |

**While the sandbox holds the login, a seat can put it into a note, a thesis, a claim, a verdict, a plan or the part that it names in a lookup, and it stays in Postgres.** Nothing checks for that, because the API would have to hold the login to know it. The gate holding the login closes it, and that is the way for unattended use.

In the second way the sandbox can still use the login through the gate, but not read it, and can use no other. `compose.yml` gives the value in the env file to both services in either case. **The real program [has worked both ways](#what-real-turns-have-shown).**

## The tools

A tool is a door of a seat that the program itself knows, with a description and a type for each field, so that no prompt has to explain it. Django serves them as an MCP server (the protocol by which Claude Code gets tools from elsewhere) at one
address, `/seats/mcp`, with the pass of the turn. **They are the only doors of a seat.** The agent sees each with `mcp__poros__` in front of its name.

| Tool | Does |
| --- | --- |
| `query` | Sends one statement to ClickHouse, and gives the answer as text |
| `tables` | Lists the tables that the seat can read and what each holds, or says what the columns of one mean |
| `fundamentals` | [Looks a company up](#looking-up-a-company) |
| `list_theses`, `hand_in_thesis` | The seat's own [theses](#theses-claims-and-verdicts), and a new one with its claims |
| `list_notes`, `write_note`, `strike_note` | The seat's [notes](#notes) |
| `read_claim`, `rule_on_claim` | A claim of any seat, and the verdict on another seat's |

There is none for a plan, as no seat writes one yet. Its request, `POST /seats/plans`, is open to the sandbox as it was.

- **What a field is for and what limits it has stand on the field,** in the schema beside the rules.
- **A wrong input is refused before our code runs,** with the field's name and the reason. A refusal by our code, such as a note that is too long, comes the same way: as the tool's result, marked as an error.
- **What `tables` says is written once, beside dbt's models** in `dbt/models`. Each build puts it into ClickHouse as comments ([dbt](dbt.md#writing-a-model)), so a table says nothing of itself until its first build by a version after 0.9.1. ClickHouse shows a user only the tables that it can read.
- **A query's answer has 30,000 characters at most.** One that was cut ends with a whole row, and its first line begins with `CUT`. Claude Code puts a result of over 50,000 into a file by itself, so ours comes first. **A part of a company's answer can be longer, up to 100,000,** and then the agent finds it in such a file.
- **A query may take 30 seconds,** and three may run at once. With [the four lookups](#what-the-api-service-holds) that leaves one of the API's eight threads. Django stops waiting after that time, but ClickHouse may still work on it.
- **Who may read what is ClickHouse's to say.** Django reads no statement. It logs in as the user `sandbox`, and asks for read-only as well, so a wrong user in the service's settings could not write either.
- **A tool's call is a message like any other.** The [pages](#the-pages) show it as a shell command: its name, each field on its own, and the text of the result.

### How the agent gets them

`sandbox/managed-mcp.json` is in the image as `/etc/claude-code/managed-mcp.json`, and belongs to root. It has the server's address, and the name of the variable that holds the pass, never the pass. The waker gives no argument for it, so a
resumed conversation has the tools as a new one does.

**The real program has used them,** [in turns by hand](#what-real-turns-have-shown). It connects through the gate, and asks for no tunnel and no other path. `claude mcp list` needs no login.

What its documentation says, read on 2 January 2027. **Most of it was not tried by itself,** such as whether another server is really shut out:

| Said | Where, under `code.claude.com/docs/en/` |
| --- | --- |
| While that file is there, no server comes from the agent's own files, a plugin or an argument | `managed-mcp` |
| `${POROS_API_TOKEN}` in a header is filled from the environment. A server whose file does so has to be in `allowedMcpServers`, which `managed-settings.json` has, with `allowManagedMcpServersOnly` | `managed-mcp` |
| `alwaysLoad` gives a server's tools with their descriptions from the start. Without it the program shows only names, and looks the rest up when it wants a tool | `mcp` |
| A server of the program's own for artifacts could still load. `enableArtifact: false` in the managed settings turns it off | `cli-reference`, `network-config` |
| From 2.1.323 on it asks for the protocol's revision 2026-07-28 first, and falls back to the older ones, which ours speaks | `mcp` |
| A 403 can make it take a server for one that wants a login. So the gate lets its `GET` through too, and Django answers with the 405 that the protocol wants | `mcp` |

### Adding a tool

1. Write its input as a schema: each field with a type and a description, which is what the agent reads. A rule about a field stands there. It is beside the rules, as `NewThesis` is in `theses.py`.
2. Add it to `TOOLS` in `core/poros/thinking/tools.py`, with a description of the whole and what it runs: a function of the turn and the input that gives a text. A refusal is that function's own error.
3. Nothing else changes: not the gate, the image or the waker.
4. Test it in `core/tests/test_tools.py`.

### Trying the tools

The stand-in calls a tool for a line `call: <tool> <JSON>` in an update or its instructions, and shows in its first line what it was given, under `described`. In the stack of [a turn by hand](#a-turn-by-hand):

```sh
echo 'call: mcp__poros__query {"sql": "SELECT 1 AS one"}' | podman exec -i poros-server_waker_1 poros waker tell first -
```

**The real program can show that it connects without calling a model.** The server answers only to the pass of a running turn. So the stand-in holds one open, and the real program, in an image of its own tag that is built as [below](#a-turn-by-hand), borrows its environment.
The model's address is set to a host that the gate refuses.

```sh
echo 'run: sleep 60' | podman exec -i poros-server_waker_1 poros waker tell first -
real() {
  podman run --rm -i --network poros-sandbox \
    --env-file <(podman inspect -f '{{range .Config.Env}}{{println .}}{{end}}' poros-sandbox) \
    -e ANTHROPIC_BASE_URL=http://example.invalid -e CLAUDE_CODE_MAX_RETRIES=0 \
    --read-only --tmpfs /tmp --tmpfs /transcripts:mode=1777 localhost/poros-sandbox:claude "$@"
}
real mcp list                                                                      # poros, connected
echo hi | real -p --output-format stream-json --verbose --max-turns 1 | head -1    # the server, and its tools by name
```

If it does not connect, a new line `api:8000` in [the gate's log](#the-gate) means that it asked for a tunnel or another path, and no new line that it went past the gate.

## Looking up a company

The tool `fundamentals`. Django asks the provider, files the whole answer in [landing](landing.md#fundamentals), and gives the seat a part of it. The seat never has the
provider's address or key, and never names a code: Django takes the one that the security has now.

```json
{"security": 1, "part": ["Financials", "Income_Statement", "quarterly"], "newest": 4}
```

| Field | Is |
| --- | --- |
| `security` | [Poros's own ID](identity.md) of an admitted security |
| `part` | The keys that lead to the part, from the outside in, as the lists name them. An entry of a list goes by its place, from `"0"`. Left out, the seat gets the list of all there is |
| `newest` | Only the last so many periods, the newest first. For a part whose keys are all dates, or whose entries all have a `date`. A year or a month is a date too |

| The answer has | Is |
| --- | --- |
| `fetched_at` | When the provider's answer arrived. It is [today's state](data-quality.md#fundamentals) of that moment |
| `characters` | The size of what was asked for |
| `content` | The part |
| `parts` | In place of `content` when no part was named, or when the part has over 100,000 characters and parts of its own: each with its `name`, its `characters`, and its `periods` if it has any, as `count`, `newest` and `oldest` |

- **Every number is a text,** with the provider's own characters, also where the provider sent a JSON number. So the seat cannot tell the two apart.
- **No code knows a section by name,** so a fund's answer works like a company's.
- **An answer younger than 12 hours is not bought again.** The part is cut from the archive's capture, and no request is made. One that was asked for by another code than today's is passed over, and so is one that cannot be read.
- **A day's budget of call units is `POROS_LOOKUP_UNITS_A_DAY`.** A request costs 10, and one that failed counts too, because nobody knows whether the provider counted it. The day begins at midnight GMT, as the provider's does.
  The setting has no default: **without it only the archive answers.**
- **A failure is an answer:** a short reason, with when the provider's answer arrived if there is one that lacks the part. So it is when the security is not admitted, its code is [in doubt](identity.md#flags), the budget is used up, or the provider fails or does not know it.
- **Every lookup is a row in `thinking_lookup`,** also one that failed: the turn, the security, the part, `provider` or `archive`, the units, the capture, when, and the reason. A question that the API cannot read, or one without a valid pass, is none.
- **Lookups go one at a time,** over all seats, so that two cannot buy one answer twice or go over the budget together. Up to four are taken at once, of which three wait. **A fifth is refused,** with a reason, so that they cannot use up the API's threads.

`poros lookups` prints today's, one on a line, and the units used today. `--day 2027-01-04` prints another day's, and `--seat SEAT` one seat's, of all days unless one is named. Days are GMT's.

### What the API service holds

The service `api` in `compose.yml` serves the engine too. **For the lookup it also has the provider's key and address, the budget, and the archive, writable.** For the tools `query` and `tables` it has ClickHouse's address with the login of the user `sandbox`, who can only read, and of ClickHouse nothing more. It already had Poros's database and the engine's token.
Nothing of the agent's runs in it, and the gate lets only the tools' address and the plan's through. It answers with eight threads, of which [lookups take four at most](#looking-up-a-company), so lookups that wait for the provider do not hold up the engine.

## What is checked, and where

| What | Where |
| --- | --- |
| The seats' files and versions, the queue, turns, messages, limits and failures, with the stand-in as a plain process | `core/tests/test_waker.py` |
| What wakes a seat and what does not, the order, and a claim that gets no verdict | `core/tests/test_wakes.py` |
| Who may submit a plan, as which seat, and with which pass | `core/tests/test_seats_api.py` |
| Notes: whose they are, the limits, and what the database refuses | `core/tests/test_notes.py` |
| Theses, claims and verdicts: what is taken and refused, who sees what, which day counts, and what the database refuses | `core/tests/test_theses.py` |
| The tools: what the agent is given of them, what a call does, and what is refused | `core/tests/test_tools.py` |
| What a lookup gives, files, buys and records, and how it fails | `core/tests/test_lookups.py` |
| What each page shows, who sees it, and what their service does not answer | `core/tests/test_pages.py` |
| All that the sandbox can and cannot reach, another seat's files and the pages among it, from inside real turns | `sandbox/tests/reach.sh`, in CI's job `sandbox` |

`reach.sh` brings up the stack's own services but Airflow, and takes one and a half to two and a half minutes after the images are built, as [the waker looks at the prices](#when-the-prices-are-in) once a minute. It needs `podman-compose`, and that no other
stack runs on the machine. `KEEP_IMAGES=1` leaves the images, and `SKIP_BUILD=1` uses them the next time.

**The job runs on Ubuntu 26.04, because the podman of 24.04 can leave a running container without names.** On 2 January 2027 a turn in it did not reach its tools: after the gate and the waker were made again, the API got no answer when it
looked up `postgres`, waited 20 seconds and answered 500. The same restart was then repeated in CI, with two turns after each:

| Runner | Podman, and its name server | Turns | Did not reach the tools | Waited 5 to 23 seconds |
| --- | --- | --- | --- | --- |
| Ubuntu 24.04 | 4.9.3, aardvark-dns 1.4.0 | 112 | 19 | 29 |
| Ubuntu 26.04 | 5.7.0, aardvark-dns 1.16.0 | 112 | 0 | 0 |

What goes wrong inside the old one was not found. The server's podman is newer than both ([deploying](deploying.md)), but the restart was not tried there.

On a Mac whose podman names a registry login helper that is missing, set `REGISTRY_AUTH_FILE` as the `Makefile` does for `make stores`.

**No test and no CI job runs the real program.** [`sandbox/stand_in/claude`](../sandbox/stand_in/claude) takes its place: it takes the same arguments and input, shows in its first line the effort, the instructions and the text that it got, keeps a transcript, and carries out commands and calls of tools that its instructions or an update name.

## A turn by hand

With [the stack's env file](deploying.md#on-a-mac), which has the settings above, a file `first.yaml` in a folder of your own that `POROS_SEATS_DIR` names, and `stack` as defined there:

```sh
stack --profile commands --profile thinking --profile thinking-image build
stack up --detach --wait
stack --profile commands run --rm poros migrate
POROS_WAKER=on stack --profile thinking up --detach
echo 'run: env' | podman exec -i poros-server_waker_1 poros waker tell first -     # prints 1. The stand-in carries out `run:`
podman exec poros-server_waker_1 poros waker show 1
podman logs poros-server_waker_1
stack --profile thinking down
```

**A database with updates or turns from before there were seats stops `migrate`,** because they belong to no seat. It changes nothing, and names the tables to empty.

**With the real program,** which calls a model and so waits for the owner's yes: set `CLAUDE_CODE_OAUTH_TOKEN`, name another image and build it from the other target, then start as above.

```sh
export POROS_SANDBOX_IMAGE=localhost/poros-sandbox:claude POROS_SANDBOX_TARGET=claude
stack --profile thinking-image build sandbox
```

## What real turns have shown

The first eight were run before there were seats, with one fixed conversation.

Seven were run by hand on a Mac on 31 December 2026, with version 2.1.352, invented prices and invented instructions. Six worked, all with the login in the sandbox. The seventh was the one
with the login at the gate, and it failed. After the gate was put right, another was run that day with the same version and the login at the gate, and it worked.

- **The lines:** `is_error`, `subtype` and `num_turns` are in the `result` line as the waker reads them. A failed call to the model gives the `subtype` `success` with `is_error` true, and an
  interrupt gives `error_during_execution`. There is one type that the documentation does not name, `rate_limit_event`.
- **Resuming** keeps the ID, also after a turn that failed and one that was interrupted.
- **A failed update's text stays in the conversation.** The waker does not try the update again, but the agent may still act on it in a later turn, and once did.
- **It runs** with the read-only file system, without a capability, and with `HOME` in `/tmp`.
- **`api.anthropic.com` is the only host it needs,** web search included. The program asked for no other.
- **The managed settings are in force:** its first line lists `WebSearch` and no `WebFetch`. It lists many more tools than the stand-in does, among them some for tasks, schedules and other agents.
- **It reads `/instructions/CLAUDE.md`.**
- **Transcripts** are in `/transcripts/projects`, and are left there. The program keeps other files of its own in `/transcripts` too.
- **It keeps a memory of its own** unless told not to, in a folder `memory` beside the transcripts. These turns were run before it was [switched off](#the-programs-own-memory).
- **Left to itself it picks its model.** The first seven turns were run so. A seat's version says which now.
- **The shell of its Bash tool does not get the login,** but can read it from another process of the container.

- **With the login at the gate** the turn ended well. It read a price and made a web search, no process in the sandbox held the login, and the tunnel was refused.

**With seats,** more turns were run by hand on a Mac on 1 January 2027, with version 2.1.352 and invented seats and instructions. Those before there were notes showed:

- **A seat's definition works:** the program takes the model of the file and `--effort`, of which its first line says `per_turn_effort_active`.
- **A seat that resumes and one that does not** both work, and a plan is taken with the turn's pass.

Three turns of two seats were then run with notes, and all ended well:

- **It takes the turn's text on its input,** as `poros waker show` prints it under `given`.
- **Its own memory is off:** the first line of each turn lists no `memory_paths`, and no folder `memory` was made.
- **A conversation begins with the notes.** A seat that does not resume wrote a note in one turn, and in its next one quoted it before running anything, struck it and got an empty list.
- **Of `/instructions`,** which held `CLAUDE.md` and `update.txt`, it took its instructions from the first: each seat knew what only its own prompt says.

Three turns of two seats looked companies up that day, with the real provider. Of nine lookups three were requests, one for each security, and the archive served the rest or the lookup was refused before a request:

- **The parts of a large company's answer can be read.** The list came first. A small part came as content, four quarters of a deep one as about 4,800 characters, and the largest as the list of its own parts. What the answers hold is in [data quality](data-quality.md#fundamentals).
- **A failure is an answer:** a code that the provider does not know, a security that is not admitted and a part that is not there each gave status 422 with its reason, and a record.
- **The records** had the right source, units and capture for each lookup.
- **The key stayed in Django.** The sandbox's environment had nothing of the provider, and the gate refused the provider's host. The key was in no manifest, answer, record, stored turn or log.

Three turns of two seats used [the tools](#the-tools) on 2 January 2027, with version 2.1.352, a small model and the login at the gate. All ended well:

- **Each turn's first line** has the server as `connected`, with all ten tools.
- **Nine of the ten were called,** and the thesis and its claim were stored with their seat and turn. The tenth is `rule_on_claim`: told to rule with an invented evidence on a claim that was not due, the model declined.
- **A resumed conversation still has them.** In it the seat listed the note of the turn before, and struck it. Its text began with the one line about notes that a later turn gets.
- **A refusal is understood.** A lookup without a budget came back as an error with our reason, and the model said so and did not try again.
- **The gate refused nothing,** and the pass was in none of the stored turns.
- **`tables` had nothing to say,** because that stack's tables were not built by dbt.

Three turns of the two seats in [`seats/`](../seats/README.md) were run on a Mac on 2 January 2027, with their files as decision [77](decisions/077-a-prompt-says-what-a-seat-is-for.md) has them, version 2.1.352, real rows and the login at the gate.
The Researcher's file ran under a fresh seat name, so that it began with no thesis and no note. The judge's two claims were written by hand and dated back. All ended well, and the owner read the two files and the result:

- **The Researcher handed in a thesis** with `price_assumes`, `horizon` and claims, one of them due within 30 days, on a member of its universe. It wrote notes, made a web search, and named at its end the companies that it had passed over, with why.
- **It read what `tables` says before its first query:** the list, and then four tables.
- **`rule_on_claim` works,** once in each of the judge's turns. It ruled `came_true` on a claim about prices, with the prices as evidence. It ruled `cannot_tell` on one that named no figure, day or threshold, said what the claim leaves open, and did not weigh where the price leaned.
- **Each turn's first line** has the server as `connected`. It lists the program's own tools beside ours. The program used one of these, `ToolSearch`, before its web search.
- **The gate refused nothing.**

**Still open:** the gate's login no longer is. A real turn has run with it since the gate's fix, on 31 December 2026 with version 2.1.352, as above.

1. **Not yet tried with the real program:** a changed file that becomes a new version, and a file that cannot be used.
2. **The model:** the program has a message for falling back to another model, `model_fallback`, and the waker does not look at it.
3. **The exit codes,** which were not looked at. The waker does not rely on the one after an interrupt.
4. **The last allowed step:** what the program says and does there.
5. **A seat that does not resume is not quite without a past:** it still finds its own `/permanent`, and whatever the program keeps by itself in `/transcripts`, from earlier turns. Its [notes](#notes) it is told of in every turn.
6. **Lookups with the real provider:** the day's budget running out, an answer that is bought again after 12 hours, a provider that fails, and four lookups at once. Tests with a made-up provider cover these.
7. **The tools:** a lookup that gives an answer through `fundamentals`, which in both rounds of the tools was refused because the stack had no budget, a result of over 50,000 characters, and a wrong input that is refused by its field. Tests with the stand-in cover all but the second.
8. **Theses:** the refusal of a company outside the seat's universe, and of a horizon that is past or too far out. Tests with the stand-in cover both.
9. **A turn that fails because it does not reach its tools.** A test with the stand-in covers it.
10. **Whether a seat makes use of the economic releases.** In the round with the seats of `seats/` no turn read that table.

## What the server will need

A deploy brings eleven empty tables, Django's own for the pages' login, and a ClickHouse user that nobody can log in as. It starts nothing of this. For it to run there, a later version has to build and publish
the two images, bring the settings above and the lookups' budget (the seats' files [come with each version](deploying.md#the-seats-files)), [switch on](deploying.md#switching-a-profile-on) the profiles, and make the pages' [first user](deploying.md#the-pages). The unit then starts `api`, `gate`, `waker` and `pages`, also after a reboot, and removes `poros-sandbox` at each stop.

## Open with notes

Nothing here shares notes between seats or searches them.

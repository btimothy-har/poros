# The thinking side

How an agent gets its turns, what is kept of them, and what it can reach. **So far this is a trial of the frame, and nothing thinks in it:**
there are no instructions, and no run of the real program has been made. It is off, and no deploy starts it. Why it is built like this is in decision
[59](decisions/059-the-thinking-side-is-an-agent-in-a-sandbox.md).

```text
poros waker tell ──▶ queue ──▶ the waker ── starts one container for each turn ──▶ the sandbox
                                   │                                                  │ its only way out
                    each message   ▼                                                  ▼
                               Postgres                                            the gate ──▶ ClickHouse, to read prices
                                                                                      ├──────▶ Django's API, to submit a plan
                                                                                      └──────▶ the model's host
```

## The waker

`poros waker run`, in `core/poros/thinking/turns.py`. It takes one update at a time, in the order they came.

- **An update is a text,** which `poros waker tell FILE` leaves. It prints the update's number. Later other parts of Poros leave some too.
- **A turn is one run of Claude Code** in print mode, in a container that lives as long as the turn. `poros waker show TURN` prints a turn and its messages.
- **All turns are of one conversation,** whose ID Poros chose: the first starts it, and every later one resumes it. Claude Code calls that a session, which is a
  trading day here.
- **When the first turn of a conversation fails, the next update begins another one,** because nobody can tell whether the program knows the ID. After a later turn that
  fails, the conversation goes on. **An update whose turn failed is not tried again.**
- **Each line that the program writes is a message,** stored as it comes. The waker takes the sandbox's secrets out first. It finds them as they are, and not when the agent has
  encoded them.
- **A turn fails** when the program ends with another code than 0, says in its last line that it failed, writes no result, or runs past its limit. Then
  it is interrupted, and removed 10 seconds later. Each turn sends [a record](observability.md#by-turn).
- **There is one waker, and one turn at a time.** A second waker refuses to start, and Postgres refuses a second running turn.
- **One that is stopped ends its turn with it.** One that was killed leaves the turn open, and closes it as failed when it starts again. Podman ends such a container by itself, 20 seconds after its limit.

| Setting | Meaning |
| --- | --- |
| `POROS_WAKER` | `on`, or the waker says that it is off and ends |
| `POROS_WAKER_TURNS_A_DAY` | After so many, updates wait until midnight UTC |
| `POROS_WAKER_TURN_SECONDS`, `POROS_WAKER_TURN_STEPS` | A turn's limits. The program itself counts the steps |
| `POROS_INSTRUCTIONS_DIR` | A folder on the machine that podman runs on, outside this repository. The program reads its `CLAUDE.md` on every turn |
| `POROS_SANDBOX_API_TOKEN` | Of 32 characters or more, and not the engine's |
| `CLAUDE_CODE_OAUTH_TOKEN` | The login of the program. `claude setup-token` makes one |
| `POROS_SANDBOX_CLICKHOUSE_PASSWORD`, `…_SHA256` | Of the user `sandbox`, as for [the engine's](joint.md#in-the-stack). Letters and digits only |
| `POROS_GATE_HOLDS_LOGIN` | `on` to keep the login out of the sandbox, [below](#the-login) |

**None of the limits has a default,** and the waker refuses to start without one and names it.

## The sandbox

The container is the boundary, and Claude Code's own permissions are not: it runs with its prompts bypassed.

| | |
| --- | --- |
| User | Not root, with no capability and no way to gain one |
| Files | Everything is read-only but `/permanent` and `/transcripts`, which are folders of `POROS_ROOT/thinking` and stay, and `/tmp`, which goes with the container |
| The machine | Nothing of it is mounted but those two and the instructions, read-only. Podman's socket is not there |
| Network | `poros-sandbox`, which has no route out and no names from outside. Only the gate is on it too |
| Secrets | Two: its API token, and the program's login. **A shell in the sandbox can read both.** While the gate holds the login, only the first |
| Settings | `sandbox/managed-settings.json`, which belongs to root: transcripts are kept for 100 years, and web fetch is denied. Web search is not: it runs on the side of the model's host |

### The gate

A Squid with the rules in [`sandbox/gate/squid.conf`](../sandbox/gate/squid.conf). It lets three things through:

| To | What |
| --- | --- |
| `clickhouse:8123` | Queries, as the user `sandbox`, who reads `market_data` and nothing else. The gate adds the login itself, so the sandbox never has it |
| `api:8000` | `POST /seats/plans` alone. It takes [a plan](joint.md#a-plan) without a `seat`, which the server fills in |
| `api.anthropic.com:443` | An encrypted tunnel that the gate cannot look into. Refused while [the gate holds the login](#the-login) |

**What it refuses is in `POROS_ROOT/thinking/gate/refused.log`,** with the time, the host and the port, and nothing else of the request.

**What stays open:** with the tunnel, what the agent can read can go to the model's host under any account. With the gate holding the login, only under ours.
In both, the words of a web search go on from there to a search service.

### The login

| `POROS_GATE_HOLDS_LOGIN` | Who has the login | How the program calls the model |
| --- | --- | --- |
| Not set | The waker, which hands it to the sandbox. The gate does not use it | Through a tunnel to `api.anthropic.com` |
| `on` | The gate. The waker does not need it, and the sandbox never gets it | At `http://gate:8080`. The gate drops any login that the sandbox sent, adds its own, and refuses the tunnel |

In the second way the sandbox can still use the login through the gate, but not read it, and can use no other. `compose.yml` gives the value in the env file to both services in either case. **Whether the real program works like this is not known.**

## What is checked, and where

| What | Where |
| --- | --- |
| The queue, turns, messages, limits and failures, with the stand-in as a plain process | `core/tests/test_waker.py` |
| Who may submit a plan, and as whom | `core/tests/test_seats_api.py` |
| All that the sandbox can and cannot reach, from inside real turns | `sandbox/tests/reach.sh`, in CI's job `sandbox` |

`reach.sh` brings up the stack's own services but Airflow, and takes about a minute and a half after the images are built. It needs `podman-compose`, and that no other
stack runs on the machine. `KEEP_IMAGES=1` leaves the images, and `SKIP_BUILD=1` uses them the next time.

**No test and no CI job runs the real program.** [`sandbox/stand_in/claude`](../sandbox/stand_in/claude) takes its place: it takes the same arguments, keeps a transcript, and carries out commands that an update names.

## A turn by hand

With [the stack's env file](deploying.md#on-a-mac), which has the settings above, and `stack` as defined there:

```sh
stack --profile commands --profile thinking --profile thinking-image build
stack up --detach --wait
stack --profile commands run --rm poros migrate
POROS_WAKER=on stack --profile thinking up --detach
echo 'run: env' | podman exec -i poros-server_waker_1 poros waker tell -     # prints 1. The stand-in carries out `run:`
podman exec poros-server_waker_1 poros waker show 1
podman logs poros-server_waker_1
stack --profile thinking down
```

**With the real program,** which calls a model and so waits for the owner's yes: set `CLAUDE_CODE_OAUTH_TOKEN`, name another image and build it from the other target, then start as above.

```sh
export POROS_SANDBOX_IMAGE=localhost/poros-sandbox:claude POROS_SANDBOX_TARGET=claude
stack --profile thinking-image build sandbox
```

## What is not confirmed about the real program

The stand-in follows Claude Code's documentation, and version 2.1.352 is what the image has. The first real turn has to show:

1. **The lines:** that their types and fields are as documented, above all `is_error`, `subtype` and `num_turns` in the `result` line, which the waker reads.
2. **The exit codes:** after a failure, after the last allowed step, and after an interrupt, which is reported to be 0. The waker does not rely on the last.
3. **Resuming:** that `--resume` keeps the ID, also after a turn that was interrupted or killed.
4. **That it runs at all** with a read-only file system, these folders, no capability, and `HOME` in `/tmp`.
5. **The hosts:** whether `api.anthropic.com` alone is enough for this login. `refused.log` shows what else it asked for.
6. **The managed settings:** the stand-in reads the same file, but only the real program's first line, whose `tools` should have no `WebFetch`, shows that it does.
7. **The instructions:** that it reads `/instructions/CLAUDE.md`, and whether a change of it reaches a conversation that has begun.
8. **The gate's login:** whether it works with `POROS_GATE_HOLDS_LOGIN=on`.
9. **Transcripts:** that they are in `/transcripts/projects`, and are left there.

## What the server will need

A deploy brings four empty tables and a ClickHouse user that nobody can log in as. It starts nothing of this. For it to run there, a later version has to build and publish
the two images, bring the settings above, start `api`, `gate` and `waker` without their profile, remove `poros-sandbox` before a switch, and start the waker again after a reboot, which `restart: on-failure` does not.

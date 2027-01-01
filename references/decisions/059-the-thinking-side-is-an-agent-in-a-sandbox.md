---
status: active
areas: [core/poros/thinking, sandbox, clickhouse]
amends: [10]
amended_by: [60, 63, 64]
---

## 59. The thinking side is an agent in a sandbox, behind the plans' door

The owner decided on 31 December 2026 that the thinking side is an existing agent, Claude Code, in a sandbox, and not a loop of our own. How it works is in
[the thinking side](../thinking.md). It is on trial.

- **One long conversation,** woken by updates, and a container that lives for one turn. Its files and transcripts outlive it.
- **What it changes in decision 10:** the thinking side does not make plain calls through OpenRouter, and it has an agent runtime.
  What 10 says of a cap stands: turns a day, and seconds and steps a turn, are limited.
- **What it does to the rest of Poros goes through one door:** a plan, submitted through Django's API.
- **The container and its network are the boundary,** not the agent's own permissions, which are bypassed.
- **Web search is allowed, and web fetch and an open network are not.**
- **Poros says which model it uses,** in a setting without a default. The program does not choose.
- **It is off unless somebody switches it on.**

**Accepted for the trial:** what the agent can read can go to the model's host under any account, and a shell in the sandbox can read the program's login. While the gate holds the login,
neither is so: it can go there only under ours, and the login is not in the sandbox. In both cases the words of a web search leave through that host.

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| A network without a way out, and a proxy on both sides | Firewall rules on the machine | They need root, and the stack runs without it |
| | A list of hosts in the agent's own settings | A shell gets around it |
| Squid | A proxy of our own | The rules are the boundary, and Squid's have been tried for decades |
| The gate adds the ClickHouse login | A third secret in the sandbox | What is not there cannot leak |
| An API of its own for the agent | One more request in the engine's | The engine's types come from that description, and it has no use for this |
| Podman's log, read again when the program has ended | Following it alone | Podman stops following when the container ends, and the last lines were lost for a slow reader |
| Podman's own API through `httpx` | The `docker` package | One more dependency, for six requests |

**The way back:** take out the app `thinking`, the folder `sandbox` and their services. Nothing else depends on them but the tables, which stay.

**Cost:** two more services, one of which has podman's socket and could so do all that the account can. An image with a pinned program that somebody has to renew. And tests that use
a stand-in: that the frame holds with the real program is shown [by hand](../thinking.md#what-real-turns-have-shown), and again only when somebody runs it.

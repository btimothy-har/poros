---
status: active
areas: [core/poros/thinking, sandbox, dbt]
---

## 76. A seat's tools come from an MCP server in Django

Settled on 2 January 2027. After the first real round the owner found that the prompts are mostly a manual of commands, and that what a thesis or a note has to be could stand on the tools. So a seat gets its doors as real tools, and the manual can leave
the prompts. It began as a trial on two tools. When the real program had been seen to connect through the gate, the owner had it widened to every door but the plan's. How it works is in [the thinking side](../thinking.md#the-tools).

- **Django serves them, at one address beside the seats' API.** No new program runs in the sandbox, and the gate opens one path.
- **A tool is defined once, in Python, next to the checks that it runs.** It calls the same function as the request by `curl`, so no rule is there twice.
- **The requests by `curl` stay** until the prompts no longer name them. They went the same day, with decision [77](077-a-prompt-says-what-a-seat-is-for.md).

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| The protocol by hand, about 100 lines | The official package `mcp` | Its server needs an ASGI server and a lifecycle of its own, and ours is WSGI. It brings about a dozen packages. A server with tools alone, without sessions or streams, answers four methods |
| The same | `django-mcp-server`, `django-ninja-mcp` | The first was last released in October 2025, before the protocol's newest revision, and takes any later version of `mcp`. The second is an alpha |
| The revisions 2025-11-25 and 2025-06-18 | The newest, 2026-07-28 | Every client speaks the older ones. The documentation says that a client that knows the newest falls back on our 400, at the cost of one refused request a turn |
| `managed-mcp.json` in the image | `--mcp-config` from the waker | The documentation says that the file shuts out every other server, and that a variable in a header is filled. For the argument it does not say the latter. The pass is then in no argument, and `claude mcp list` shows the connection without a model call |
| `alwaysLoad` | The program's default | By default it gives the agent only the tools' names at first |
| A tool for each request | One tool for a door, with an `action` | Each says exactly which fields it needs. The first try had one for the notes, whose fields each held for one action only |
| dbt puts its descriptions into ClickHouse as comments (`persist_docs`), and the tool reads them there | The models' files in Poros's image, or the words again in Python | They are written once, they come with the table that they are about, and ClickHouse itself leaves out what the seat cannot read |
| A field's schema tells of its limit, and the rule refuses as before | Limits that the schema itself refuses | The reason stays ours, names the claim and says what to do, and is the same by `curl` |
| ClickHouse asked over HTTP, with the statement as it came | The client package that the rest uses | That one asks ClickHouse two things more before each query, and the answer is wanted as ClickHouse's own text, so that every number keeps its digits |
| ClickHouse refuses a write | Looking for forbidden words in the statement | A list of words is never whole |

**ClickHouse still never goes through Django's ORM.** The tool hands a statement on as a text and hands a text back. Django has no model of a table there, and no right that the seat does not have: the service logs in as the user `sandbox`, whose rights did not change.

**Not built:** a small program in the sandbox's image that speaks to the agent directly and to Django through the gate. It was the way out, had the real program not reached a server over HTTP through the gate. It did.

**The way back:** take out `mcp.py`, `tools.py` and `query.py`, their path in the seats' API and at the gate, `managed-mcp.json`, the three settings beside it, ClickHouse's address in the service `api`, and `persist_docs` in `dbt_project.yml`.

**Cost:** the protocol is ours to follow when it changes. A seat can use three more of the API's threads.

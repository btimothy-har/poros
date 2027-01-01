---
status: active
areas: [core/poros/thinking, core/poros/project]
---

## 68. The pages are read-only, behind a login, and a service of their own

Settled on 1 January 2027. The owner decided that the first round of thesis and verdict is to be watched on a web page, with what a seat did readable there from its transcript, and no live terminal.
How it works is in [the thinking side](../thinking.md#the-pages).

- **Django renders the pages.** No JavaScript, no build step, no asset from another host.
- **Nothing on them changes a record.** Only `GET` is answered, and the login's `POST`.
- **Every page needs a login,** because they show records that are private.

**Picked by the Foreman, the agent who runs the work:** the pages are a service of their own, and not part of the API's. The API is for the agents and the engine, with their tokens, and stays unpublished.
Only the pages' port is published, on the machine's loopback address.

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| Django's admin is not installed | The admin, set to read only | The pages are what is read, and an admin is a way to write that would have to be closed page by page |
| Settings, URLs and a server of their own in `core/poros/project` | One server that tells requests apart | What is not in a service's URLs cannot be reached through it |
| No logout | A `POST` for it | Only the login's is answered. A login lasts 7 days |
| What looks like a secret is masked in every answer | Looking for the secrets themselves | The service would have to hold them to know them |
| The stylesheet is served by a view | A package that serves static files | It is one file |

**The way back:** take out the service, the three `pages_` modules of `core/poros/project` and the folders `pages` and `templates`. Django's tables for the login stay.

**Cost:** one more service, and Django's login and session tables in Poros's database. Masking by shape does not find a secret that is encoded or of another shape.

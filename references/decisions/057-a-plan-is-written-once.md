---
status: active
areas: [core/poros/trading]
---

## 57. A plan is written once, and only the engine says what became of it

Settled on 31 December 2026. The owner agreed to the plan's shape with the Foreman, the agent who runs the work.

- **A plan is for one position.** A seat writes it once, and the engine works it until it ends. What is in it is in
  [the joint](../joint.md#a-plan).
- **It is never edited.** A new version is another plan, which names the one that it replaces. The database refuses anything else.
- **The state and the events are the engine's,** and a seat cannot write them.
- **It never holds a size or an order,** and names a security by our own ID, never by a ticker.

**Added by the agent who built it:** Poros stamps `submitted_at` itself, so that no seat can date a plan back. An event is one row with its
kind, and its details as JSON, so that a new kind needs no migration.

**Weighed by that agent, and why not.** Of the owner's own part, no alternative was written down.

- **A table of its own for the state:** a plan's row would never change at all. But each plan has one state, so it is a column, and a
  trigger lets that and its reason change and nothing else.
- **A column for each thing that an event says:** the database could check them. But each kind says something else, and the trial's columns
  would have to be taken out again.
- **Refusing edits in Python alone:** a shell or a later program would get around it.

**The way back:** a new migration. It can take the triggers away, and move the state or an event's details to columns or a table of
their own, with the rows that are there.

**Cost:** the database does not check an event's details. The API does, by the event's kind.

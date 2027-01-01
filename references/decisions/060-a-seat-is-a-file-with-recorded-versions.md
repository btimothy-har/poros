---
status: active
areas: [core/poros/thinking, sandbox]
supersedes: [12]
amends: [59]
amended_by: [66, 67]
---

## 60. A seat is a file, and each change of it is a recorded version

*The files are in the repository after all, in `seats/` (decision [66](066-the-seats-files-are-in-the-repository.md)).*

The owner decided on 1 January 2027 that one harness runs every seat, and that a seat is defined by one YAML file: its model, its effort, whether it resumes, and its prompt. The harness reads the file before each turn,
and records a new version when one of the four differs. How it works is in [the thinking side](../thinking.md#a-seat).

- **Why not in the repository, as decision [12](012-seat-prompts-are-files-in-the-repository.md) had it:** the repository is public and holds no prompt, and a definition is recorded as a version in the database.
- **What 12 said of each decision is kept, and made stronger:** what a seat did is recorded with the version it ran with. A turn points at its version, and a plan at its turn.
- **A new version begins a new conversation,** so no turn mixes two definitions.
- **The limits are once for the whole harness,** as a wide net that is not meant to end an ordinary turn. All seats get the same doors.
- **What it changes in decision [59](059-the-thinking-side-is-an-agent-in-a-sandbox.md):** there is a conversation for each version of a seat in place of one long one, and the model is in the seat's file and not in a setting. What the
  sandbox proves itself with is a pass for one turn, and not a fixed token.

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| A pass for each turn, kept as a hash | A token for each seat | It says which turn a plan came from, and is worth nothing after it |
| The prompt as a file that the waker writes and podman mounts | An argument of the program | Linux limits an argument's length, and the program reads that file on every turn |
| A reason read from the file when somebody asks | A table of seats that wait | It is never out of date |

**Cost:** the definitions themselves have no history but the versions that ran, and the folder has to be backed up apart from the repository.

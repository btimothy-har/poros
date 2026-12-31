---
status: active
supersedes: [33]
amended_by: [53, 56]
---

## 35. A program is named for its job, and a tool's set-up for the tool

The top level lists the parts of Poros. A program of ours is named for its job, and a folder of set-up for somebody
else's tool is named for the tool, such as `airflow`. Each part has its own project files, and its tests beside its
code in a `tests/` folder.

The Python side is `core`, the program that everything else ties back to. The Rust side comes in M2. Its working name is
`desk`, as in a trading desk, where the seats sit, and the name is settled when M2 starts.

The owner asked on 28 December 2026 for better organisation of the repository. On one folder for each part, the owner
agreed, but asked for names that say how each part works rather than `python` and `rust`, and saw no need for `stack/`. For
the Python side the owner proposed `core` over `warehouse`, since everything ties back to it, and for the trading side
floated `harness`, and then `desk`, as in a trade desk.

- **Weighed:** folders named `python` and `rust`, a `stack/` folder for the compose files, `warehouse` for the Python
  side, and `harness` for the Rust side.
- **Why:** the top level belonged to Python, as if Poros were one Python package, and dbt, ClickHouse's table files and
  the Rust side are coming.
- **Cost:** `uv` has to be told where the project is (`--project core`), and the licence is there twice, because the
  image is built from `core/` alone and carries it.

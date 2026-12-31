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

The owner, on 28 December 2026: "okay i think we need better organisation for this repo... can we ideate". To one folder
for each part: "agree, but instead of calling it python and rust, can we think about how that works? i dont think we need
stack/". On the names: "instead of warehouse/ why not core? because everything ties back to warehouse? and trading could
be... harness?", and then "or desk/ ? as in, trade desk?".

- **Weighed:** folders named `python` and `rust`, a `stack/` folder for the compose files, `warehouse` for the Python
  side, and `harness` for the Rust side.
- **Why:** the top level belonged to Python, as if Poros were one Python package, and dbt, ClickHouse's table files and
  the Rust side are coming.
- **Cost:** `uv` has to be told where the project is (`--project core`), and the licence is there twice, because the
  image is built from `core/` alone and carries it.

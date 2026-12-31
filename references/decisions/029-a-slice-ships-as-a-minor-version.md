---
status: active
amended_by: [53]
---

## 29. A slice of work ships as a minor version

Poros uses normal semantic versioning, settled on 28 December 2026. Slice N is `0.N.0`, a fix to a shipped slice is a
patch, and `1.0.0` is the v1 done test passing. [Releasing](../releasing.md) has the steps.

- **Weighed:** no release numbers at all, and numbering by milestone.
- **Why:** the owner chose normal semantic versioning, with slices matched to versions to make it easy to stay
  organised.
- **Cost:** some ceremony for a project with one user and one server.

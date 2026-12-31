# Releasing

Poros uses normal semantic versioning (decision [29](decisions/029-a-slice-ships-as-a-minor-version.md)).

| Version | What it is |
| --- | --- |
| `0.N.0` | Slice N of the work. The landing slice is `0.1.0`. A ticket's label `slice-N-name` has the number |
| `0.N.1` and on | A fix to a slice that has shipped |
| `1.0.0` | v1: after [stage 3](../docs/roadmap.md#the-three-stages), the whole engine is ready to start its forward paper trading |

- **A tag is a release,** and waits for the owner's yes every time. Nothing is tagged on a merge.
- **A tag is named `v<version>`,** such as `v0.2.0`. It goes on a commit of `main` whose package version, in
  `core/pyproject.toml`, is that version.
- **Each version gets a short notes file,** `docs/releases/<version>.md`: what the version does in use, and anything to do
  after upgrading, such as a migration.
- **A deploy picks a tag,** and needs a yes of its own. It is a workflow started by hand, which builds the tag's image,
  publishes it once and puts it on the server: [deploying](deploying.md#deploying-a-version). A tag alone starts nothing.
- **A tag never moves.** Its image is published once, so a mistake is put right by the next version.

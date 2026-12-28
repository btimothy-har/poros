# Releasing

Poros uses normal semantic versioning (decision [29](decisions/029-a-slice-ships-as-a-minor-version.md)).

| Version | What it is |
| --- | --- |
| `0.N.0` | Slice N of the work. The landing slice is `0.1.0`. A ticket's label `slice-N-name` has the number |
| `0.N.1` and on | A fix to a slice that has shipped |
| `1.0.0` | The [v1 done test](../docs/roadmap.md#v1-is-done-when) passes |

- **A tag is a release,** and waits for the owner's yes every time. Nothing is tagged on a merge.
- **Each version gets a short notes file,** `docs/releases/<version>.md`: what the version does in use, and anything to do
  after upgrading, such as a migration.
- **A deploy picks a tag,** and needs a yes of its own.

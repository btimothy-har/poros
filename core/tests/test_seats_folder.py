"""The repository's `seats/`, which a deploy brings to the server: a file there that the harness
could not use fails the build, and not the server."""

from pathlib import Path

from poros.thinking.seats import DefinitionError, read

SEATS = Path(__file__).parents[2] / "seats"


def unreadable(folder: Path) -> list[str]:
    """Each file but the README that is no seat's file, with why."""
    found = []
    for file in sorted(folder.iterdir()):
        if file.name == "README.md":
            continue
        if file.suffix != ".yaml":
            found.append(f"{file.name}: not named <seat>.yaml")
            continue
        try:
            read(folder, file.stem)
        except DefinitionError as error:
            found.append(f"{file.name}: {error}")
    return found


def test_the_harness_reads_every_file_in_the_repositorys_folder() -> None:
    assert unreadable(SEATS) == []


def test_a_broken_file_is_named(tmp_path: Path) -> None:
    (tmp_path / "broken.yaml").write_text("model: [")
    (tmp_path / "invented.yaml").write_text(
        "model: a\neffort: low\nresume: false\nprompt: b\nwakes_on: [invented]"
    )
    (tmp_path / "misnamed.yml").write_text("")
    assert unreadable(tmp_path) == [
        "broken.yaml: the file is not YAML, at line 1",
        "invented.yaml: wakes_on has a word that is none of day, claim",
        "misnamed.yml: not named <seat>.yaml",
    ]

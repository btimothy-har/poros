"""The repository's `seats/`, which a deploy brings to the server: a file there that the harness
could not use fails the build, and not the server."""

import re
from datetime import date
from pathlib import Path

import pytest

from poros.thinking.seats import DefinitionError, read
from poros.thinking.tools import TOOLS
from poros.warehouse.universe.models import Universe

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


@pytest.fixture
def universes(db: None) -> None:  # noqa: ARG001
    """Each that the repository has a list of, as loaded: `<universe>-<day>.csv`."""
    for file in (Path(__file__).parents[1] / "poros/warehouse/universe/lists").glob("*.csv"):
        name = re.sub(r"-\d{4}-\d\d-\d\d$", "", file.stem)
        Universe.objects.get_or_create(
            name=name, defaults=dict.fromkeys(("first_day", "last_day"), date(2026, 12, 28))
        )


@pytest.mark.usefixtures("universes")
def test_the_harness_reads_every_file_in_the_repositorys_folder() -> None:
    assert unreadable(SEATS) == []


@pytest.mark.usefixtures("universes")
@pytest.mark.parametrize("seat", ["researcher", "judge"])
def test_a_prompt_names_only_tools_that_there_are(seat: str) -> None:
    prompt = read(SEATS, seat).prompt
    _, reach = prompt.split("## What you can reach\n")
    named = set(re.findall(r"`([^`]+)`", reach))
    # These two are the program's own.
    assert {"Bash", "WebSearch"} < named <= {"Bash", "WebSearch", *TOOLS}
    assert "poros" not in prompt.lower()


@pytest.mark.django_db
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

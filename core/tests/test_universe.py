"""Universes: `poros universe`, `members`, and the lists that Poros has.

All securities are invented, but for the codes in the lists. The database refuses to delete a row
here, as in the register, so each test runs in a transaction that is rolled back.
"""

import io
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction

from poros.warehouse.identity.models import Code
from poros.warehouse.identity.register import admit, close_code, observe
from poros.warehouse.identity.rule import Observation
from poros.warehouse.universe.member_file import LISTS, read
from poros.warehouse.universe.models import Member, Sector
from poros.warehouse.universe.reading import UnknownUniverseError, members
from tests.test_identity_command import identity, land_mapping, land_symbols

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("archive")]

ADMITTED = datetime(2026, 6, 1, 1, tzinfo=UTC)
FIRST, LATER = date(2026, 6, 10), date(2026, 7, 10)
AAA, BBB, CCC, DDD = 1, 2, 3, 4  # The IDs that `securities` gives.


@pytest.fixture
def securities(archive: Path) -> None:  # noqa: ARG001 - admitting writes files there
    for code in ("AAA", "BBB", "CCC", "DDD"):
        admit(code, figi=f"FIGI-{code}", cik=None, at=ADMITTED)


@pytest.fixture
def load(tmp_path: Path) -> "Load":
    return Load(tmp_path / "members.csv")


class Load:
    """Loads a file with these rows, and returns all that a person sees, also when it fails."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def __call__(self, day: date, *rows: str, universe: str = "tens") -> str:
        """A row is `CODE added`, with a sector after it when it is not Energy."""
        lines = [f"# universe: {universe}", f"# day: {day}", "# source: invented"]
        lines.append("code,name,sector,added")
        for row in rows:
            code, added, *sector = row.split()
            lines.append(f'{code},"{code}, Inc.",{sector[0] if sector else "Energy"},{added}')
        self.path.write_text("\n".join(lines) + "\n")
        return universe_command("load", str(self.path))


def universe_command(*arguments: str) -> str:
    output = io.StringIO()
    try:
        call_command("universe", *arguments, stdout=output)
    except CommandError as error:
        output.write(f"failed: {error}\n")
    return output.getvalue()


def rows() -> list[tuple[int, str, str | None]]:
    """The member rows, with those that never held."""
    found = Member.objects.order_by("security_id", "id")
    return [
        (row.security_id, str(row.since), str(row.until) if row.until else None) for row in found
    ]


def ask(query: int, **values: str | date) -> list[tuple[object, ...]]:
    """Run one of the queries in the reference, by its place there."""
    page = Path(__file__).parents[2] / "references" / "universe.md"
    text = re.findall(r"```sql\n(.+?)```", page.read_text(), re.DOTALL)[query]
    with connection.cursor() as cursor:
        cursor.execute(re.sub(r":(\w+)", r"%(\1)s", text), values)
        return cursor.fetchall()


def everything() -> list[object]:
    return [*Member.objects.order_by("id").values(), *Sector.objects.order_by("id").values()]


@pytest.mark.usefixtures("securities")
def test_the_first_file_starts_each_member_on_the_day_it_was_added(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2026-06-10")
    assert members("tens", date(2010, 2, 15)) == set()
    assert members("tens", date(2010, 2, 16)) == {AAA}
    assert members("tens", FIRST) == {AAA, BBB}  # CCC and DDD have an ID, and are in none.


def test_an_unknown_universe_is_an_error_and_not_an_empty_one() -> None:
    with pytest.raises(UnknownUniverseError, match="there is no universe tenz"):
        members("tenz", FIRST)


@pytest.mark.usefixtures("securities")
def test_codes_that_name_no_sure_security_are_listed_and_the_others_loaded(load: Load) -> None:
    moment = datetime(2026, 6, 20, 1, tzinfo=UTC)
    observe(
        Observation.of(
            moment,
            [("AAA", "FIGI-AAA"), ("BBB", "FIGI-N"), ("CCC", "FIGI-O"), ("DDD_old", "FIGI-DDD")],
        )
    )
    # CCC changes hands after the list's day. BBB stays flagged, and DDD is renamed.
    close_code(CCC, "CCC", at=moment, reason="another company", flags=[2])
    admit("CCC", figi="FIGI-O", cik=None, at=moment)
    output = load(FIRST, *(f"{code} 2010-01-04" for code in ("NONE", "BBB", "CCC", "DDD", "AAA")))
    assert output == (
        "AAA: security 1 is a member from 2010-01-04\n"
        "tens of 2026-06-10: started 1, ended 0, taken back 0, already there 0, "
        "sectors written 1, refused 4\n"
        "failed: 4 codes refused:\n"
        "NONE: no security has it, so it has to be admitted first\n"
        "BBB: it is in doubt: flag 1 is open on security 2\n"
        "CCC: security 5 has it now, but security 3 had it until 2026-06-20T01:00:00.000000Z, "
        "which is after the day of the list\n"
        "DDD: no security has it now. Security 4 had it until 2026-06-20T01:00:00.000000Z\n"
    )
    assert members("tens", FIRST) == {AAA}


@pytest.mark.usefixtures("securities")
def test_the_same_load_again_changes_nothing(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01")
    load(LATER, "AAA 2010-02-16", "CCC 2026-06-25")
    before = everything()
    load(LATER, "AAA 2010-02-16", "CCC 2026-06-25")
    assert everything() == before


@pytest.mark.usefixtures("securities")
def test_a_later_file_changes_the_universe_from_its_own_day_on(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01")
    load(LATER, "AAA 2010-02-16", "CCC 2026-06-25")
    load(date(2026, 8, 10), "AAA 2010-02-16", "BBB 2026-08-01", "CCC 2026-06-25")
    assert rows() == [
        (AAA, "2010-02-16", None),
        (BBB, "2015-06-01", "2026-07-10"),
        (BBB, "2026-08-10", None),
        (CCC, "2026-07-10", None),
    ]
    assert members("tens", LATER - timedelta(days=1)) == {AAA, BBB}
    assert members("tens", LATER) == {AAA, CCC}


@pytest.mark.usefixtures("securities")
def test_a_file_ends_nobody_until_all_its_codes_have_a_security(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01")
    output = load(LATER, "AAA 2010-02-16", "CCC 2026-06-25", "EEE 2026-06-25")
    assert "no longer listed, and members until no code is refused: securities 2\n" in output
    assert members("tens", LATER) == {AAA, BBB, CCC}
    admit("EEE", figi="FIGI-EEE", cik=None, at=ADMITTED)
    load(LATER, "AAA 2010-02-16", "CCC 2026-06-25", "EEE 2026-06-25")
    assert members("tens", LATER) == {AAA, CCC, 5}


@pytest.mark.usefixtures("securities")
@pytest.mark.parametrize(
    ("listed", "named"),
    [
        pytest.param("AAX BBB", "3", id="a listed one in doubt is not gone"),
        pytest.param("EEE", "1, 2, 3", id="every code is refused"),
        pytest.param("AAA BBB CCC", "1", id="a refused code that has passed to another"),
    ],
)
def test_only_members_that_the_file_does_not_list_are_named_as_gone(
    load: Load, listed: str, named: str
) -> None:
    load(FIRST, *(f"{code} 2010-02-16" for code in ("AAA", "BBB", "CCC")))
    # AAA is renamed, and its code goes to security 5. That one and BBB are in doubt since.
    renamed, doubted = (datetime(2026, 6, day, 1, tzinfo=UTC) for day in (20, 25))
    others = [("CCC", "FIGI-CCC"), ("DDD", "FIGI-DDD"), ("AAX", "FIGI-AAA")]
    observe(Observation.of(renamed, [*others, ("BBB", "FIGI-BBB"), ("AAA", "FIGI-E")]))
    admit("AAA", figi="FIGI-E", cik=None, at=renamed)
    observe(Observation.of(doubted, [*others, ("BBB", "FIGI-N"), ("AAA", "FIGI-M")]))
    output = load(LATER, *(f"{code} 2010-02-16" for code in listed.split()))
    assert f"no longer listed, and members until no code is refused: securities {named}\n" in output
    assert members("tens", LATER) >= {1, 2, 3}


@pytest.mark.usefixtures("securities")
def test_a_corrected_first_file_takes_back_what_was_wrong(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01", "CCC 2001-01-02")
    load(FIRST, "AAA 2010-02-16", "CCC 2011-01-02")
    assert rows() == [
        (AAA, "2010-02-16", None),
        (BBB, "2015-06-01", "2015-06-01"),
        (CCC, "2001-01-02", "2001-01-02"),
        (CCC, "2011-01-02", None),
    ]


@pytest.mark.usefixtures("securities")
def test_a_corrected_later_file_leaves_no_day_missing(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01")
    load(LATER, "AAA 2010-02-16", "CCC 2026-06-25")
    load(LATER, "AAA 2010-02-16", "BBB 2015-06-01")
    for day in (LATER - timedelta(days=1), LATER):
        assert members("tens", day) == {AAA, BBB}


@pytest.mark.usefixtures("securities")
def test_a_file_older_than_the_newest_is_refused(load: Load) -> None:
    load(LATER, "AAA 2010-02-16")
    before = everything()
    assert load(FIRST, "BBB 2015-06-01") == (
        "failed: tens has a file of 2026-07-10 already, so one of 2026-06-10 is too old\n"
    )
    assert everything() == before


@pytest.mark.usefixtures("securities")
def test_two_universes_answer_each_for_itself(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01")
    load(FIRST, "BBB 2020-01-02", "CCC 2020-01-02", universe="others")
    load(LATER, "AAA 2010-02-16")
    assert [members("tens", LATER), members("others", LATER)] == [{AAA}, {BBB, CCC}]
    assert members("others", date(2016, 1, 4)) == set()


@pytest.mark.usefixtures("securities")
def test_a_sector_holds_from_the_day_of_the_file_that_says_it(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16 Energy", "BBB 2010-02-16 Utilities")
    output = load(LATER, "AAA 2010-02-16 Materials", "BBB 2010-02-16 Utilities")
    assert "AAA: security 1 is in Materials from 2026-07-10, was in Energy\n" in output
    load(LATER, "AAA 2010-02-16 Financials", "BBB 2010-02-16 Utilities")  # The same day, corrected.
    assert set(Sector.objects.values_list("security_id", "sector", "since")) == {
        (AAA, "Energy", FIRST),
        (AAA, "Financials", LATER),
        (BBB, "Utilities", FIRST),
    }


@pytest.mark.usefixtures("securities")
def test_the_queries_in_the_reference_answer_as_the_code_does(load: Load) -> None:
    load(FIRST, "AAA 2010-02-16 Energy", "BBB 2015-06-01 Utilities")
    load(LATER, "AAA 2010-02-16 Materials", "CCC 2026-06-25 Energy")
    for day in (date(2010, 2, 16), LATER - timedelta(days=1), LATER):
        listed = {security_id for (security_id,) in ask(0, universe="tens", day=day)}
        assert listed == members("tens", day)
    assert ask(1, day=LATER - timedelta(days=1)) == [(AAA, "Energy"), (BBB, "Utilities")]
    assert ask(1, day=LATER) == [(AAA, "Materials"), (BBB, "Utilities"), (CCC, "Energy")]


@pytest.mark.usefixtures("securities")
def test_each_row_records_when_it_was_written(load: Load) -> None:
    before = datetime.now(UTC)
    load(FIRST, "AAA 2010-02-16", "BBB 2015-06-01")
    between = datetime.now(UTC)
    load(LATER, "AAA 2010-02-16 Utilities")
    gone = Member.objects.get(security_id=BBB)
    assert gone.until_written_at is not None
    assert before < gone.written_at < between < gone.until_written_at < datetime.now(UTC)
    old, new = Sector.objects.filter(security_id=AAA).order_by("since")
    assert before < old.written_at < between < new.written_at


@pytest.mark.parametrize(
    ("text", "message"),
    [
        pytest.param("# day: 2026-06-10\n# source: x\n", "no line `# universe: ...`", id="no name"),
        pytest.param("# universe: u\n# source: x\n", "no line `# day: ...`", id="no day"),
        pytest.param(
            "# universe: u\n# day: 2026-06-10\n", "no line `# source: ...`", id="no source"
        ),
        pytest.param("{head}", "lists nobody", id="no rows"),
        pytest.param("{head}AAA,A,,2010-01-04\n", "line 5 does not have all of", id="no sector"),
        pytest.param("{head}AAA,A,Energy,soon\n", "soon is not a day", id="no such day"),
        pytest.param("{head}AAA,A,Energy,2026-06-11\n", "AAA was added after", id="added later"),
        pytest.param(
            "{head}AAA,A,Energy,2010-01-04\nAAA,A,Energy,2010-01-04\n",
            "line 6: AAA is there twice",
            id="twice",
        ),
        pytest.param(
            "# universe: u\n# day: 2999-01-01\n# source: x\n", "in the future", id="future"
        ),
    ],
)
@pytest.mark.usefixtures("securities")
def test_a_file_that_is_not_as_it_should_be_loads_nothing(
    tmp_path: Path, text: str, message: str
) -> None:
    head = "# universe: u\n# day: 2026-06-10\n# source: x\ncode,name,sector,added\n"
    (tmp_path / "bad.csv").write_text(text.replace("{head}", head))
    output = universe_command("load", str(tmp_path / "bad.csv"))
    assert output.startswith("failed: ")
    assert message in output
    assert everything() == []


def test_the_codes_of_a_file_can_be_admitted_from_what_the_command_prints(
    archive: Path, tmp_path: Path, load: Load
) -> None:
    land_symbols(archive, ADMITTED)
    land_mapping(archive, ADMITTED, ("AAA", "FIGI-A"), ("BBB", "FIGI-B"))
    load(FIRST, "BBB 2015-06-01", "AAA 2010-02-16")
    printed = universe_command("codes", str(load.path))
    assert printed == "BBB\nAAA\n"
    (tmp_path / "codes.txt").write_text(printed)
    identity("admit", "--file", str(tmp_path / "codes.txt"))
    assert set(Code.objects.values_list("code", flat=True)) == {"AAA", "BBB"}


@pytest.mark.usefixtures("securities")
@pytest.mark.parametrize("table", ["universe_universe", "universe_member", "universe_sector"])
@pytest.mark.parametrize("statement", ["DELETE FROM {}", "TRUNCATE {} CASCADE"])
def test_the_database_refuses_to_lose_a_row(load: Load, table: str, statement: str) -> None:
    load(FIRST, "AAA 2010-02-16")
    connection.check_constraints()  # As a commit does. Until then Postgres itself refuses.
    with (
        pytest.raises(IntegrityError, match="is never deleted"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(statement.format(table))


def test_the_benchmarks_file_lists_spy_alone_and_loads_without_a_sector(archive: Path) -> None:  # noqa: ARG001
    admit("SPY", figi="FIGI-SPY", cik=None, at=ADMITTED)
    assert universe_command("codes", "benchmarks-2026-12-31") == "SPY\n"
    assert "failed" not in universe_command("load", "benchmarks-2026-12-31")
    assert members("benchmarks", date(1993, 1, 28)) == set()
    assert members("benchmarks", date(1993, 1, 29)) == {1}
    assert not Sector.objects.exists()


def test_the_first_list_reads_whole() -> None:
    file = read(LISTS / "sp-500-2026-12-28.csv")
    assert (file.universe, file.day) == ("sp-500", date(2026, 12, 28))
    assert len({row.code for row in file.rows}) == len(file.rows) == 503
    assert len({row.sector for row in file.rows}) == 11

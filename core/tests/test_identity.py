"""The register of security IDs. All codes, FIGIs and CIKs are invented.

The database refuses to delete or truncate the register, so a test never cleans it up. It runs in a
transaction that is rolled back, and going back to a savepoint is how it gets an empty database or
an older one. A test here cannot use `transaction=True`, which truncates every table.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction

from poros.warehouse.capture.datasets import Dataset
from poros.warehouse.capture.landing import captures
from poros.warehouse.identity import changes
from poros.warehouse.identity.changes import ChangesError
from poros.warehouse.identity.models import Change, Code, Flag, Key, Security
from poros.warehouse.identity.register import (
    RefusedError,
    admit,
    close_code,
    close_flag,
    give_cik,
    give_figi,
    observe,
    open_code,
    rebuild,
    resolve,
)
from poros.warehouse.identity.rule import Observation

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("archive")]

HOUR = timedelta(hours=1)


def day(number: int) -> datetime:
    return datetime(2026, 3, number, 1, tzinfo=UTC)


def see(at: datetime, *rows: tuple[str, str | None]) -> None:
    """Observe a market in which another company, that nobody admitted, is always there."""
    observe(Observation.of(at, [("ELSE", "FIGI-Z"), *rows]))


def codes() -> list[tuple[int, str, datetime, datetime | None]]:
    rows = Code.objects.order_by("since", "security_id", "id")
    return list(rows.values_list("security_id", "code", "since", "until"))


def everything() -> dict[str, list[dict[str, Any]]]:
    return {
        "securities": list(Security.objects.order_by("id").values()),
        "keys": list(
            Key.objects.order_by("since", "security_id", "kind").values(*_PERIODS, "value")
        ),
        "codes": list(Code.objects.order_by("since", "security_id").values(*_PERIODS, "code")),
        "flags": list(Flag.objects.order_by("id").values()),
        "changes": list(Change.objects.order_by("number").values()),
    }


_PERIODS = ("security_id", "since", "until")


def files(archive: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in (archive / "identity").iterdir()}


def test_each_admitted_security_gets_the_next_id() -> None:
    first = admit("AAA", figi="FIGI-A", cik="CIK-1", at=day(1))
    second = admit("BBB", figi="FIGI-B", cik="CIK-1", at=day(1))
    without = admit("CCC", figi=None, cik=None, at=day(1), without_figi=True)
    assert (first, second, without) == (1, 2, 3)
    assert set(Key.objects.values_list("security_id", "kind", "value")) == {
        (1, "figi", "FIGI-A"),
        (1, "cik", "CIK-1"),
        (2, "figi", "FIGI-B"),
        (2, "cik", "CIK-1"),
    }


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"figi": "FIGI-A"}, "FIGI-A is or was security 1's"),
        ({"code": "AAA"}, "security 1 holds AAA now"),
        ({"figi": None}, "without a FIGI the rule cannot follow it"),
        ({"since": day(1)}, "an earlier start needs a reason"),
        ({"at": datetime(2999, 1, 1, tzinfo=UTC)}, "is in the future"),
    ],
)
def test_an_admission_that_does_not_fit_is_refused_and_leaves_nothing(
    archive: Path, change: dict[str, Any], message: str
) -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    before = everything(), files(archive)
    fitting: dict[str, Any] = {"code": "BBB", "figi": "FIGI-B", "cik": None, "at": day(2)}
    with pytest.raises(RefusedError, match=message):
        admit(**(fitting | change))
    assert (everything(), files(archive)) == before


def test_an_admitted_security_holds_its_code_from_an_earlier_moment_only_when_told() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(5), since=day(2), reason="seen since then")
    admit("BBB", figi="FIGI-B", cik=None, at=day(5))
    assert [resolve("AAA", day(2) - HOUR), resolve("AAA", day(2))] == [None, 1]
    assert [resolve("BBB", day(5) - HOUR), resolve("BBB", day(5))] == [None, 2]
    assert Change.objects.get(number=1).reason == "seen since then"


def test_a_rename_is_followed_and_both_codes_resolve_by_the_moment_of_capture() -> None:
    admit("OLDX", figi="FIGI-A", cik=None, at=day(1))
    see(day(3), ("NEWX", "FIGI-A"), ("NEWX", "FIGI-A"), ("OLDX", None))
    assert codes() == [(1, "OLDX", day(1), day(3)), (1, "NEWX", day(3), None)]
    assert [resolve("OLDX", day(3) - HOUR), resolve("NEWX", day(3) + HOUR)] == [1, 1]
    assert [resolve("OLDX", day(3)), resolve("NEWX", day(3) - HOUR)] == [None, None]


def test_two_securities_can_swap_codes_in_one_observation() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    see(day(2), ("AAA", "FIGI-B"), ("BBB", "FIGI-A"))
    assert [resolve("BBB", day(2)), resolve("AAA", day(2))] == [1, 2]


def test_a_reused_ticker_goes_to_a_security_of_its_own() -> None:
    admit("OLDX", figi="FIGI-A", cik=None, at=day(1))
    see(day(2), ("OLDX", "FIGI-B"), ("OLDX_old", "FIGI-A"))
    assert resolve("OLDX", day(2)) is None
    assert admit("OLDX", figi="FIGI-B", cik=None, at=day(2)) == 2
    assert [resolve("OLDX", day(1)), resolve("OLDX", day(2))] == [1, 2]
    assert resolve("OLDX_old", day(2)) == 1


@pytest.mark.parametrize(
    ("rows", "reason", "details"),
    [
        (
            [("AAA", "FIGI-N"), ("BBB", "FIGI-B")],
            "code_shows_another_figi",
            {"code_shows": ["FIGI-N"]},
        ),
        ([("AAA", None), ("BBB", "FIGI-B")], "figi_gone", {"code_shows": [None]}),
        ([("BBB", "FIGI-B")], "figi_gone", {"code_shows": None}),
        (
            [("AAA", "FIGI-A"), ("NEWX", "FIGI-A"), ("BBB", "FIGI-B")],
            "figi_on_two_codes",
            {"code_shows": ["FIGI-A"], "figi_on": ["AAA", "NEWX"]},
        ),
        (
            [("AAA", "FIGI-A"), ("AAA", "FIGI-N"), ("BBB", "FIGI-B")],
            "code_has_two_figis",
            {"code_shows": ["FIGI-A", "FIGI-N"], "figi_on": ["AAA"]},
        ),
        (
            [("NEWX", "FIGI-A"), ("NEWX", None), ("BBB", "FIGI-B")],
            "code_has_two_figis",
            {"code_shows": None, "figi_on": ["NEWX"]},
        ),
    ],
)
def test_what_the_rule_cannot_settle_is_flagged_once_and_changes_no_code(
    rows: list[tuple[str, str | None]], reason: str, details: dict[str, Any]
) -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    held = codes(), list(Key.objects.values())
    see(day(2), *rows)
    after_one = everything()
    see(day(2), *rows)
    assert everything() == after_one
    see(day(3), *rows)

    assert (codes(), list(Key.objects.values())) == held
    [flag] = Flag.objects.all()
    base: dict[str, Any] = {"code": "AAA", "figi": "FIGI-A", "figi_on": [], "other_security": None}
    assert (flag.security_id, flag.reason, flag.since, flag.until) == (1, reason, day(2), None)
    assert flag.details == base | details
    assert [resolve("AAA", day(2) - HOUR), resolve("AAA", day(2))] == [1, None]
    assert resolve("BBB", day(3)) == 2


def test_a_code_that_another_security_holds_is_not_taken_from_it() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    see(day(2), ("BBB", "FIGI-A"))
    assert codes() == [(1, "AAA", day(1), None), (2, "BBB", day(1), None)]
    assert [str(flag) for flag in Flag.objects.order_by("security_id")] == [
        "Security 1: FIGI-A is on BBB, which is security 2's",
        "Security 2: BBB shows FIGI-A, which is security 1's, and FIGI-B is on no code",
    ]


def test_a_code_opened_at_the_very_moment_of_an_observation_is_not_followed_away() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(1), ("NEWX", "FIGI-A"))
    assert codes() == [(1, "AAA", day(1), None)]
    assert Flag.objects.get().reason == "code_opened_at_this_moment"


@pytest.mark.parametrize(
    ("rows", "reasons"),
    [
        ([("AAA", None)], []),
        ([], ["code_gone"]),
        ([("AAA", "FIGI-N")], ["code_shows_another_figi"]),
    ],
)
def test_a_security_without_a_figi_is_flagged_when_its_code_goes_or_shows_one(
    rows: list[tuple[str, str | None]], reasons: list[str]
) -> None:
    admit("AAA", figi=None, cik=None, at=day(1), without_figi=True)
    see(day(2), *rows)
    assert list(Flag.objects.values_list("reason", flat=True)) == reasons


def test_a_flag_that_ended_still_doubts_the_moments_while_it_stood() -> None:
    admit("OLDX", figi="FIGI-A", cik=None, at=day(1))
    see(day(3), ("OLDX", "FIGI-B"))
    see(day(5), ("OLDX", "FIGI-B"), ("OLDX_old", "FIGI-A"))
    flag = Flag.objects.get()
    assert (flag.until, flag.closed_by) == (day(5), None)
    assert [resolve("OLDX", day(4)), resolve("OLDX_old", day(5))] == [None, 1]

    close_code(1, "OLDX", at=day(3), reason="reused on day 3", flags=[flag.id])
    assert [resolve("OLDX", day(3) - HOUR), resolve("OLDX", day(4))] == [1, None]
    assert admit("OLDX", figi="FIGI-B", cik=None, at=day(5), since=day(3), reason="its FIGI") == 2


def test_trouble_that_comes_back_is_flagged_again_also_after_its_flag_was_closed() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(2), ("AAA", None))
    close_flag(1, reason="the provider lost it")
    see(day(3), ("AAA", None))
    assert (Flag.objects.count(), resolve("AAA", day(3))) == (1, 1)
    see(day(4), ("AAA", "FIGI-A"))
    see(day(5), ("AAA", None))
    assert list(Flag.objects.order_by("id").values_list("since", "until")) == [
        (day(2), day(4)),
        (day(5), None),
    ]


def test_a_new_figi_from_a_person_settles_its_flag_and_the_rows_since() -> None:
    admit("AAA", figi="FIGI-A", cik="CIK-1", at=day(1))
    see(day(2), ("AAA", "FIGI-N"))
    give_figi(1, "FIGI-N", at=day(2), reason="reorganised", flags=[1])
    give_cik(1, "CIK-2", at=day(2), reason="reorganised", flags=[])
    assert resolve("AAA", day(2)) == 1
    assert list(Key.objects.order_by("id").values_list("value", "until")) == [
        ("FIGI-A", day(2)),
        ("CIK-1", day(2)),
        ("FIGI-N", None),
        ("CIK-2", None),
    ]
    closing = Flag.objects.get().closed_by
    assert closing and (closing.kind, closing.reason) == ("decision", "reorganised")
    see(day(3), ("AAA", "FIGI-N"))
    assert Flag.objects.count() == 1
    with pytest.raises(RefusedError, match="FIGI-A is or was security 1's"):
        admit("BBB", figi="FIGI-A", cik=None, at=day(3))


def test_a_person_moves_a_security_to_a_code_that_the_rule_could_not_see() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(2), ("NEWX", None))
    with pytest.raises(RefusedError, match="security 1 still has AAA"):
        open_code(1, "NEWX", at=day(2), reason="renamed", flags=[])
    close_code(1, "AAA", at=day(2), reason="renamed", flags=[1])
    open_code(1, "NEWX", at=day(2), reason="renamed", flags=[])
    assert [resolve("AAA", day(1)), resolve("AAA", day(2)), resolve("NEWX", day(2))] == [1, None, 1]
    assert Flag.objects.get().closed_by_id == 3


@pytest.mark.parametrize(
    ("row", "current", "reasons"),
    [
        (("THRD", "FIGI-A"), ["THRD"], []),
        (("NEWX", "FIGI-N"), [], ["code_shows_another_figi"]),
    ],
)
def test_the_rule_goes_on_from_a_code_whose_start_a_person_put_earlier(
    row: tuple[str, str], current: list[str], reasons: list[str]
) -> None:
    admit("OLDX", figi="FIGI-A", cik=None, at=day(1))
    see(day(5), ("NEWX", "FIGI-A"))
    for code, at in (("NEWX", day(5)), ("OLDX", day(3))):
        close_code(1, code, at=at, reason="renamed on day 3", flags=[])
    open_code(1, "NEWX", at=day(3), reason="renamed on day 3", flags=[])
    see(day(6), row)
    assert [code for code in ("NEWX", "THRD") if resolve(code, day(6))] == current
    assert list(Flag.objects.values_list("reason", flat=True)) == reasons


def test_a_code_closed_after_its_start_was_put_earlier_is_not_opened_again() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(5))
    close_code(1, "AAA", at=day(5), reason="wrong code", flags=[])
    open_code(1, "BBB", at=day(2), reason="the right one", flags=[])
    close_code(1, "BBB", at=day(4), reason="delisted", flags=[])
    see(day(6), ("BBB", "FIGI-A"))
    assert resolve("BBB", day(6)) is None


def test_a_code_that_a_person_closed_is_not_opened_again_but_another_is_followed() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    close_code(1, "AAA", at=day(2), reason="delisted", flags=[])
    see(day(3), ("AAA", "FIGI-A"))
    see(day(4), ("BBB", "FIGI-B"))
    assert (codes(), Flag.objects.count()) == ([(1, "AAA", day(1), day(2))], 0)
    see(day(5), ("AAA_old", "FIGI-A"))
    assert resolve("AAA_old", day(5)) == 1


def test_a_decision_needs_a_reason_and_a_flag_that_is_open() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    before = everything()
    with pytest.raises(RefusedError, match="needs a reason"):
        close_code(1, "AAA", at=day(2), reason=" ", flags=[])
    with pytest.raises(RefusedError, match="no open flag 7"):
        close_code(1, "AAA", at=day(2), reason="delisted", flags=[7])
    assert everything() == before


def test_an_observation_older_than_the_last_is_refused_even_when_nothing_followed() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(5), ("AAA", "FIGI-A"))
    with pytest.raises(RefusedError, match="which is later"):
        see(day(4), ("NEWX", "FIGI-A"))
    assert resolve("AAA", day(5)) == 1


def _live_through_everything() -> None:
    admit("AAA", figi="FIGI-A", cik="CIK-1", at=day(1), since=day(1) - HOUR, reason="known")
    admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    admit("CCC", figi=None, cik=None, at=day(1), without_figi=True)
    admit("DDD", figi="FIGI-D", cik=None, at=day(1))
    see(day(2), ("BBB", "FIGI-A"), ("AAA", "FIGI-B"), ("CCC", None), ("DDD", "FIGI-N"))
    give_figi(4, "FIGI-N", at=day(2), reason="reorganised", flags=[1])
    see(day(3), ("BBB", None), ("AAA", "FIGI-B"), ("DDD", "FIGI-N"))
    close_flag(3, reason="still listed")
    close_code(1, "BBB", at=day(3), reason="delisted", flags=[])
    see(day(4), ("AAA", "FIGI-B"), ("DDD", "FIGI-N"))


def test_a_rebuild_gives_the_same_register_and_the_same_next_id(archive: Path) -> None:
    empty = transaction.savepoint_create()
    _live_through_everything()
    lived = everything()
    transaction.savepoint_rollback(empty)
    assert not Security.objects.exists()

    assert rebuild() == len(files(archive)) == 10
    assert everything() == lived
    assert Flag.objects.filter(closed_by=None).exists()
    with pytest.raises(RefusedError, match="already holds a register"):
        rebuild()
    assert admit("EEE", figi="FIGI-E", cik=None, at=day(5)) == 5


def test_a_rebuild_without_any_file_is_refused() -> None:
    with pytest.raises(RefusedError, match="there is no change"):
        rebuild()


def test_a_database_older_than_the_files_catches_up_before_it_issues_an_id() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    backup = transaction.savepoint_create()
    admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    transaction.savepoint_rollback(backup)
    with pytest.raises(RefusedError, match="FIGI-B is or was security 2's"):
        admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    assert resolve("BBB", day(1)) == 2
    assert admit("CCC", figi="FIGI-C", cik=None, at=day(1)) == 3


@pytest.mark.parametrize(
    ("number", "content", "message"),
    [
        (2, None, "lacks 000000002.change.json"),
        (3, None, "lacks 000000003.change.json, which the database knows"),
        (3, b"{}", "000000003.change.json is not the file that the database knows"),
    ],
)
def test_nothing_is_changed_while_a_file_is_missing_or_another(
    archive: Path, number: int, content: bytes | None, message: str
) -> None:
    for name in "ABC":
        admit(name, figi=f"FIGI-{name}", cik=None, at=day(1))
    path = archive / "identity" / f"{number:09d}.change.json"
    path.unlink()
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(ChangesError, match=message):
        admit("DDD", figi="FIGI-D", cik=None, at=day(1))
    assert Security.objects.count() == 3


def test_a_rebuild_refuses_an_altered_file_and_leaves_the_database_empty(archive: Path) -> None:
    empty = transaction.savepoint_create()
    for name in "ABC":
        admit(name, figi=f"FIGI-{name}", cik=None, at=day(1))
    transaction.savepoint_rollback(empty)
    path = archive / "identity" / "000000001.change.json"
    path.write_bytes(path.read_bytes().replace(b"FIGI-A", b"FIGI-X"))
    with pytest.raises(ChangesError, match=r"000000002\.change\.json does not follow"):
        rebuild()
    assert not Security.objects.exists()


def test_two_writers_of_one_number_leave_one_whole_file(archive: Path) -> None:
    contents = [json.dumps({"writer": writer}).encode() * 1000 for writer in range(8)]

    def attempt(content: bytes) -> bytes | None:
        try:
            changes.write(archive, 1, content)
        except ChangesError:
            return None
        return content

    with ThreadPoolExecutor(len(contents)) as pool:
        written = [content for content in pool.map(attempt, contents) if content]
    assert len(written) == 1
    assert files(archive) == {"000000001.change.json": written[0]}


def test_every_act_is_one_more_file_and_no_capture(archive: Path) -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    first = files(archive)
    see(day(2), ("AAA", "FIGI-A"))
    both = files(archive)
    assert list(first) == ["000000001.change.json"]
    assert sorted(both) == ["000000001.change.json", "000000002.change.json"]
    assert both["000000001.change.json"] == first["000000001.change.json"]
    assert captures(archive, Dataset("identity", "eodhd", "/", {})) == []


@pytest.mark.parametrize(
    "statement",
    [
        *(
            statement.format(table)
            for table in ("security", "key", "code", "flag", "change")
            for statement in ("DELETE FROM identity_{}", "TRUNCATE identity_{} CASCADE")
        ),
        "UPDATE identity_security SET id = 9 WHERE id = 2",
        "UPDATE identity_change SET sha256 = ''",
        "INSERT INTO identity_security VALUES (1, now())",
        "INSERT INTO identity_key (security_id, kind, value, since) "
        "VALUES (2, 'figi', 'FIGI-A', '2027-01-01')",
        "INSERT INTO identity_code (security_id, code, since) VALUES (2, 'AAA', '2027-01-01')",
        "INSERT INTO identity_code (security_id, code, since) VALUES (1, 'NEWX', '2027-01-01')",
    ],
)
def test_the_database_itself_refuses_what_must_never_be(statement: str) -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    admit("BBB", figi="FIGI-B", cik=None, at=day(1))
    give_figi(1, "FIGI-N", at=day(2), reason="reorganised", flags=[])
    close_code(2, "BBB", at=day(2), reason="delisted", flags=[])
    with (
        pytest.raises(IntegrityError),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(statement)

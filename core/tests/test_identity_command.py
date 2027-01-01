"""`poros identity`, over captures landed in a temporary archive. All codes, FIGIs and CIKs are
invented. As in `test_identity.py`, going back to a savepoint is how a test empties the database.
"""

import io
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.db import transaction
from pytest_django.fixtures import Settings

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, Page, land, land_pages
from poros.warehouse.identity.models import Code, Flag, Key, Security
from poros.warehouse.identity.register import close_flag, give_figi, resolve
from poros.warehouse.universe.models import Member, Universe
from tests.conftest import Alert, Logfire
from tests.test_identity import HOUR, codes, day, everything, files

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("archive")]

ELSE = ("ELSE", "FIGI-Z")  # A company that nobody admits.
LONG_AGO, ENDED = date(2015, 6, 1), date(2026, 2, 1)


def land_mapping(archive: Path, at: datetime, *rows: tuple[str, str | None]) -> Capture:
    """Land a mapping in pages of two rows. Every code but BBB has a CIK."""
    data = [
        {
            "symbol": f"{code}.US",
            "isin": None,
            "figi": figi,
            "lei": None,
            "cusip": None,
            "cik": None if code == "BBB" else f"CIK-{code}",
        }
        for code, figi in rows
    ]
    pages = [
        Page({}, at - HOUR, at, json.dumps({"meta": {}, "data": data[i : i + 2]}).encode())
        for i in range(0, len(data), 2)
    ]
    return land_pages(archive, DATASETS["id-mapping"], at.date(), pages)


def land_symbols(archive: Path, at: datetime, **listed: tuple[str, str]) -> None:
    """Land a symbol list. AAA and BBB are common stocks on a main exchange, unless told."""
    listings = {"AAA": ("Common Stock", "NYSE"), "BBB": ("Common Stock", "BATS"), **listed}
    rows = [{"Code": code, "Type": kind, "Exchange": on} for code, (kind, on) in listings.items()]
    times = {"requested_at": at, "arrived_at": at}
    content = json.dumps(rows).encode()
    land(archive, DATASETS["symbols"], at.date(), params={}, content=content, **times)


def identity(*arguments: str) -> str:
    """Run the command, and return all that a person sees, also when it fails."""
    output = io.StringIO()
    try:
        call_command("identity", *arguments, stdout=output)
    except CommandError as error:
        output.write(f"failed: {error}\n")
    return output.getvalue()


def live_through_three_mappings(archive: Path) -> None:
    """AAA and BBB are admitted from the first, AAA is renamed in the second, and in the third
    BBB shows another FIGI."""
    land_symbols(archive, day(1))
    land_mapping(archive, day(1), ELSE, ("AAA", "FIGI-A"), ("BBB", "FIGI-B"))
    identity("admit", "AAA", "BBB")
    land_mapping(archive, day(2), ELSE, ("NEWX", "FIGI-A"), ("AAA", None), ("BBB", "FIGI-B"))
    land_mapping(archive, day(3), ELSE, ("NEWX", "FIGI-A"), ("BBB", "FIGI-N"))


def test_codes_from_arguments_and_a_file_get_the_next_ids_at_the_mappings_moment(
    archive: Path, tmp_path: Path
) -> None:
    land_symbols(archive, day(2))
    land_mapping(archive, day(2), ("AAA", "FIGI-A"), ("AAA", "FIGI-A"), ("BBB", "FIGI-B"), ELSE)
    (tmp_path / "codes.txt").write_text("BBB\n\nAAA\n")
    assert identity("admit", "AAA", "--file", str(tmp_path / "codes.txt")) == (
        "AAA: admitted as security 1\n"
        "BBB: admitted as security 2\n"
        "admitted 2, already there 0, refused 0, "
        "from the mapping that arrived at 2026-03-02T01:00:00.000000Z\n"
    )
    assert codes() == [(1, "AAA", day(2), None), (2, "BBB", day(2), None)]
    assert set(Key.objects.values_list("security_id", "value", "since")) == {
        (1, "FIGI-A", day(2)),
        (1, "CIK-AAA", day(2)),
        (2, "FIGI-B", day(2)),
    }


@pytest.mark.parametrize(
    ("listed", "rows", "reason"),
    [
        pytest.param(
            {}, [("CCC", "FIGI-C")], "the symbol list does not have it", id="not in the list"
        ),
        pytest.param(
            {"CCC": ("Preferred Stock", "NYSE")},
            [("CCC", "FIGI-C")],
            "the symbol list has it as Preferred Stock, not Common Stock",
            id="another type",
        ),
        pytest.param(
            {"CCC": ("ETF", "NYSE ARCA")},
            [("CCC", "FIGI-C")],
            "the symbol list has it as ETF, not Common Stock, and it was not named with --etf",
            id="an ETF not named as one",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "PINK")},
            [("CCC", "FIGI-C")],
            "it trades on PINK, which is not a main exchange",
            id="another exchange",
        ),
        pytest.param(
            {"CCC": ("", "NYSE")},
            [("CCC", "FIGI-C")],
            "the symbol list has it as no type, not Common Stock",
            id="an empty type",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "")},
            [("CCC", "FIGI-C")],
            "the symbol list has no exchange for it",
            id="an empty exchange",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "NYSE")},
            [],
            "the mapping does not have it",
            id="not in the mapping",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "NYSE")},
            [("CCC", None)],
            "the mapping has no FIGI for it",
            id="no FIGI",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "NYSE")},
            [("CCC", "FIGI-C"), ("CCC", "FIGI-D")],
            "its rows in the mapping disagree: FIGI-C, FIGI-D",
            id="two FIGIs",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "NYSE")},
            [("CCC", "FIGI-C"), ("CCC_old", "FIGI-C")],
            "its FIGI, FIGI-C, is also on CCC_old",
            id="a FIGI on two codes",
        ),
        pytest.param(
            {"CCC": ("Common Stock", "NYSE")},
            [("CCC", "FIGI-A")],
            "FIGI-A is or was security 1's",
            id="the register refuses",
        ),
    ],
)
def test_a_code_that_fails_a_check_is_refused_with_the_reason_and_the_next_is_admitted(
    archive: Path,
    listed: dict[str, tuple[str, str]],
    rows: list[tuple[str, str | None]],
    reason: str,
) -> None:
    land_symbols(archive, day(1))
    land_mapping(archive, day(1), ("AAA", "FIGI-A"))
    identity("admit", "AAA")
    identity("observe")
    land_symbols(archive, day(2), **listed)
    land_mapping(archive, day(2), ELSE, *rows, ("BBB", "FIGI-B"))
    said = identity("admit", "CCC", "BBB")
    assert said.endswith(f"failed: 1 codes refused:\nCCC: {reason}\n")
    assert list(Code.objects.order_by("id").values_list("security_id", "code")) == [
        (1, "AAA"),
        (2, "BBB"),
    ]


def test_only_an_etf_can_be_named_as_one(archive: Path) -> None:
    land_symbols(archive, day(1), FUND=("ETF", "NYSE ARCA"))
    land_mapping(archive, day(1), ("FUND", "FIGI-F"), ("AAA", "FIGI-A"))
    said = identity("admit", "--etf", "FUND", "--etf", "AAA")
    assert said.endswith("AAA: the symbol list has it as Common Stock, not ETF\n")
    assert codes() == [(1, "FUND", day(1), None)]


def test_a_second_admission_of_the_same_codes_changes_nothing(archive: Path) -> None:
    land_symbols(archive, day(1))
    land_mapping(archive, day(1), ("AAA", "FIGI-A"), ELSE)
    identity("admit", "AAA")
    before = everything(), files(archive)
    assert identity("admit", "AAA").startswith("AAA: is security 1 already\nadmitted 0")
    assert (everything(), files(archive)) == before


def test_an_earlier_start_with_a_reason_reaches_a_row_fetched_before_the_admission(
    archive: Path,
) -> None:
    land_symbols(archive, day(5))
    land_mapping(archive, day(5), ("AAA", "FIGI-A"), ELSE)
    since = ["--since", "2026-03-02T01:00:00Z"]
    assert identity("admit", "AAA", *since) == "failed: --since needs a --reason\n"
    assert not Security.objects.exists()

    identity("admit", "AAA", *since, "--reason", "fetched before")
    assert [resolve("AAA", day(2) - HOUR), resolve("AAA", day(3))] == [None, 1]


def test_admitting_and_observing_one_mapping_is_quiet_also_with_older_ones_landed(
    archive: Path,
) -> None:
    land_mapping(archive, day(1), ELSE, ("OLDX", "FIGI-A"))
    land_symbols(archive, day(2))
    land_mapping(archive, day(2), ELSE, ("AAA", "FIGI-A"))
    assert (
        identity("observe")
        == "observed 0, followed 0, flags raised 0, flags open 0, on members 0\n"
    )
    assert not (archive / "identity").exists()

    identity("admit", "AAA")
    assert identity("observe") == (
        "the mapping that arrived at 2026-03-02T01:00:00.000000Z:\n"
        "  nothing changed\n"
        "observed 1, followed 0, flags raised 0, flags open 0, on members 0\n"
    )


@pytest.mark.parametrize("which", ["CCC", "--all"])
def test_nothing_is_admitted_while_an_older_mapping_waits_to_be_observed(
    archive: Path, which: str
) -> None:
    live_through_three_mappings(archive)
    land_symbols(archive, day(3), CCC=("Common Stock", "NYSE"))
    assert "run `poros identity observe` first" in identity("admit", which)
    assert Security.objects.count() == 2


@pytest.mark.parametrize("which", ["AAA", "--all"])
def test_nothing_is_admitted_without_a_symbol_list_of_the_mappings_day(
    archive: Path, which: str
) -> None:
    land_symbols(archive, day(1))
    land_mapping(archive, day(2), ("AAA", "FIGI-A"))
    assert "no symbol list has landed for 2026-03-02" in identity("admit", which)
    assert not Security.objects.exists()


# A market in which AAA, BBB and SMALL can be admitted.
LISTED = {
    "SMALL": ("Common Stock", "AMEX"),
    "NOFIGI": ("Common Stock", "NYSE"),
    "TWICE": ("Common Stock", "NYSE"),
    "WARR": ("Warrant", "NYSE"),
    "OTC": ("Common Stock", "PINK"),
    "FUND": ("ETF", "NYSE ARCA"),
}
MARKET = [
    ("SMALL", "FIGI-S"),
    ("NOFIGI", None),
    ("TWICE", "FIGI-T"),
    ("TWICE_old", "FIGI-T"),
    ("WARR", "FIGI-W"),
    ("OTC", "FIGI-O"),
    ("FUND", "FIGI-F"),
    ("BBB", "FIGI-B"),
    ("AAA", "FIGI-A"),
]
DAILY = ("admit", "--all", "--at-most", "2", "--job", "daily")


def test_the_daily_admission_admits_each_new_share_once_and_counts_the_others_by_reason(
    archive: Path, sent: Logfire, settings: Settings
) -> None:
    land_symbols(archive, day(1))
    land_mapping(archive, day(1), ("AAA", "FIGI-A"), ELSE)
    identity("admit", "AAA")
    settings.LOGFIRE_TOKEN = "invented-token"
    land_symbols(archive, day(2), **LISTED)
    land_mapping(archive, day(2), *MARKET)
    identity("observe")
    counts = (
        "from the mapping that arrived at 2026-03-02T01:00:00.000000Z\n"
        "  refused, another_exchange: 1\n"
        "  refused, another_type: 2\n"
        "  refused, figi_on_two_codes: 1\n"
        "  refused, no_figi: 1\n"
    )
    assert identity(*DAILY) == (
        "BBB: admitted as security 2\n"
        "SMALL: admitted as security 3\n"
        f"admitted 2, already there 1, refused 5, {counts}"
    )
    assert codes() == [
        (1, "AAA", day(1), None),
        (2, "BBB", day(2), None),
        (3, "SMALL", day(2), None),
    ]
    before = everything(), files(archive)
    assert identity(*DAILY) == f"admitted 0, already there 3, refused 5, {counts}"
    assert (everything(), files(archive)) == before

    _, first, second = sent.records()
    refused = {"another_exchange": 1, "another_type": 2, "figi_on_two_codes": 1, "no_figi": 1}
    for record, admitted, there in ((first, 2, 1), (second, 0, 3)):
        assert (record["name"], record["job"], record["result"]) == ("admit run", "daily", "ok")
        assert (record["admitted"], record["already_there"]) == (admitted, there)
        assert record["refused"] == refused
    bodies = b"".join(sent.bodies())
    for secret in (b"FIGI-", b"CIK-", b"SMALL"):
        assert secret not in bodies


def test_more_new_shares_than_the_run_may_admit_wait_for_a_run_by_hand(
    archive: Path, sent: Logfire, settings: Settings
) -> None:
    settings.LOGFIRE_TOKEN = "invented-token"
    land_symbols(archive, day(5), **LISTED)
    land_mapping(archive, day(5), *MARKET)
    said = identity(*DAILY)
    assert said.startswith("failed: 3 codes would be admitted and at most 2 may be, so none was.")
    assert not Security.objects.exists()
    assert not (archive / "identity").exists()
    [record] = sent.records()
    assert (record["result"], f"failed: {record['error']}\n") == ("failed", said)

    identity("admit", "--all", "--since", "2026-03-02T01:00:00Z", "--reason", "fetched before")
    assert codes() == [
        (1, "AAA", day(2), None),
        (2, "BBB", day(2), None),
        (3, "SMALL", day(2), None),
    ]
    assert "admitted 0, already there 3" in identity(*DAILY)


def test_a_wide_run_with_an_earlier_start_leaves_the_start_of_a_code_admitted_before_it(
    archive: Path,
) -> None:
    land_symbols(archive, day(5))
    land_mapping(archive, day(5), ("AAA", "FIGI-A"), ("BBB", "FIGI-B"), ELSE)
    identity("admit", "BBB")
    identity("admit", "--all", "--since", "2026-03-02T01:00:00Z", "--reason", "fetched before")
    assert codes() == [(2, "AAA", day(2), None), (1, "BBB", day(5), None)]


def test_a_look_shows_what_the_run_then_admits_and_changes_nothing(archive: Path) -> None:
    land_symbols(archive, day(1), **LISTED)
    land_mapping(archive, day(1), *MARKET)
    look = identity("admit", "--all", "--look")
    assert "SMALL: would be admitted as security 3\n" in look
    assert "would be admitted 3, already there 0, refused 5" in look
    assert not Security.objects.exists()
    assert not (archive / "identity").exists()
    assert identity("admit", "--all") == look.replace("would be admitted", "admitted")


def test_the_same_lists_give_the_same_ids_in_one_file_whatever_order_the_provider_has(
    archive: Path, settings: Settings
) -> None:
    empty = transaction.savepoint_create()
    registers = []
    listed = {**LISTED, "ZED": ("Common Stock", "NYSE")}
    for number, step in enumerate((1, -1)):
        settings.ARCHIVE_DIR = archive / str(number)
        land_symbols(settings.ARCHIVE_DIR, day(1), **dict(list(listed.items())[::step]))
        land_mapping(settings.ARCHIVE_DIR, day(1), *[*MARKET, ("ZED", "FIGI-ZED")][::step])
        identity("admit", "--all")
        registers.append({name: rows for name, rows in everything().items() if name != "changes"})
        assert list(files(settings.ARCHIVE_DIR)) == ["000000001.change.json"]
        transaction.savepoint_rollback(empty)
    assert registers[0] == registers[1]

    assert identity("rebuild") == "rebuilt from 1 files: 4 securities, the highest ID is 4\n"
    assert {name: rows for name, rows in everything().items() if name != "changes"} == registers[1]


def test_a_mapping_older_than_what_the_register_knows_is_neither_observed_nor_admitted_from(
    archive: Path,
) -> None:
    live_through_three_mappings(archive)
    identity("observe")
    give_figi(2, "FIGI-N", at=day(5), reason="reorganised", flags=[1])
    before = everything(), files(archive)
    land_symbols(archive, day(4), CCC=("Common Stock", "NYSE"))
    land_mapping(archive, day(4), ("MOVED", "FIGI-A"), ("CCC", "FIGI-C"))
    assert "the register already knows of 2026-03-05" in identity("observe")
    assert "admit from the next mapping" in identity("admit", "CCC")
    assert (everything(), files(archive)) == before


def test_mappings_are_observed_in_order_in_one_run_and_only_once(archive: Path) -> None:
    live_through_three_mappings(archive)
    assert identity("observe") == (
        "the mapping that arrived at 2026-03-01T01:00:00.000000Z:\n"
        "  nothing changed\n"
        "the mapping that arrived at 2026-03-02T01:00:00.000000Z:\n"
        "  security 1: AAA is now NEWX\n"
        "the mapping that arrived at 2026-03-03T01:00:00.000000Z:\n"
        "  flagged security 2: BBB shows FIGI-N, and FIGI-B is on no code\n"
        "observed 3, followed 1, flags raised 1, flags open 1, on members 0\n"
    )
    assert codes() == [
        (1, "AAA", day(1), day(2)),
        (2, "BBB", day(1), None),
        (1, "NEWX", day(2), None),
    ]
    before = everything(), files(archive)
    assert (
        identity("observe")
        == "observed 0, followed 0, flags raised 0, flags open 1, on members 0\n"
    )
    assert (everything(), files(archive)) == before


def test_a_mapping_without_its_manifest_is_not_observed(archive: Path) -> None:
    live_through_three_mappings(archive)
    land_mapping(archive, day(4), ELSE).manifest.unlink()
    assert "observed 3" in identity("observe")


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        pytest.param({"symbol": "AAA.US", "cik": None}, "row 1 has no figi", id="a field is gone"),
        pytest.param(
            {"symbol": "AAA.US", "figi": 7, "cik": None},
            "row 1: figi is not a text",
            id="another kind of value",
        ),
        pytest.param(
            {"symbol": "", "figi": "FIGI-A", "cik": None},
            "row 1: symbol is not a code that ends in .US",
            id="an empty code",
        ),
        pytest.param(
            {"symbol": "AAA", "figi": "FIGI-A", "cik": None},
            "row 1: symbol is not a code that ends in .US",
            id="another form of code",
        ),
    ],
)
def test_an_unreadable_mapping_is_named_and_the_later_ones_are_still_observed(
    archive: Path, row: dict[str, str | int | None], reason: str
) -> None:
    live_through_three_mappings(archive)
    at = day(2) + timedelta(hours=1)
    content = json.dumps({"data": [row]}).encode()
    land_pages(archive, DATASETS["id-mapping"], at.date(), [Page({}, at, at, content)])
    said = identity("observe")
    assert "observed 3, followed 1, flags raised 1" in said
    assert "failed: 1 mappings not observed:\nthe mapping that arrived at 2026-03-02T02:00" in said
    assert reason in said


def test_an_empty_figi_or_cik_is_read_as_none_and_counted(archive: Path) -> None:
    def land_rows(at: datetime, figi_of_aaa: str) -> None:
        rows = [
            {"symbol": "AAA.US", "figi": figi_of_aaa, "cik": ""},
            {"symbol": "BBB.US", "figi": "FIGI-B", "cik": "CIK-B"},
        ]
        content = json.dumps({"data": rows}).encode()
        land_pages(archive, DATASETS["id-mapping"], at.date(), [Page({}, at, at, content)])

    land_symbols(archive, day(1))
    land_rows(day(1), "FIGI-A")
    said = identity("admit", "AAA", "BBB")
    assert said.startswith("read as none, being an empty text: 1 FIGIs or CIKs\nAAA: admitted")
    assert set(Key.objects.values_list("value", flat=True)) == {"FIGI-A", "FIGI-B", "CIK-B"}

    identity("observe")
    land_rows(day(2), "")
    assert identity("observe") == (
        "the mapping that arrived at 2026-03-02T01:00:00.000000Z:\n"
        "  read as none, being an empty text: 2 FIGIs or CIKs\n"
        "  flagged security 1: AAA shows no FIGI, and FIGI-A is on no code\n"
        "observed 1, followed 0, flags raised 1, flags open 1, on members 0\n"
    )


def test_an_open_flag_is_listed_until_a_person_decides(archive: Path) -> None:
    live_through_three_mappings(archive)
    identity("observe")
    assert identity("flags") == (
        "flag 1: security 2, code BBB, code_shows_another_figi, "
        "since 2026-03-03T01:00:00.000000Z and still stands, in no universe\n"
        "  Security 2: BBB shows FIGI-N, and FIGI-B is on no code\n"
        "flags open 1, on members 0\n"
    )
    close_flag(1, reason="looked at")
    assert identity("flags") == "flags open 0, on members 0\n"


def test_the_rebuild_command_gives_the_same_register_in_an_empty_database(archive: Path) -> None:
    empty = transaction.savepoint_create()
    live_through_three_mappings(archive)
    identity("observe")
    give_figi(2, "FIGI-N", at=day(3), reason="reorganised", flags=[1])
    lived = everything()
    transaction.savepoint_rollback(empty)
    assert not Flag.objects.exists()

    assert identity("rebuild") == "rebuilt from 5 files: 2 securities, the highest ID is 2\n"
    assert everything() == lived


def test_observing_with_nothing_admitted_ends_well_writes_no_file_and_reports_a_good_run(
    archive: Path, sent: Logfire, settings: Settings
) -> None:
    settings.LOGFIRE_TOKEN = "invented-token"
    land_mapping(archive, day(1), ("AAA", "FIGI-A"))
    assert identity("observe", "--job", "daily") == (
        "observed 0, followed 0, flags raised 0, flags open 0, on members 0\n"
    )
    assert not (archive / "identity").exists()
    [record] = sent.records()
    assert (record["name"], record["job"], record["result"]) == ("observe run", "daily", "ok")


def test_an_observe_run_sends_one_record_without_a_figi_or_cik(
    archive: Path, sent: Logfire, settings: Settings
) -> None:
    settings.LOGFIRE_TOKEN = "invented-token"
    settings.LOGFIRE_ENVIRONMENT = "prod"
    live_through_three_mappings(archive)
    identity("observe", "--job", "daily")
    identity("observe")

    records = [
        {
            key: value
            for key, value in record.items()
            if key != "seconds" and not key.startswith(("logfire.", "code."))
        }
        for record in sent.records()
    ]
    of_a_run: dict[str, str | int] = {"name": "observe run", "environment": "prod", "result": "ok"}
    of_a_run |= {"flags_open": 1, "flags_open_on_members": 0}
    raised = {"observed": 3, "arrived_at": "2026-03-03T01:00:00.000000Z", "followed": 1}
    assert records == [
        {**of_a_run, "job": "daily", **raised, "flags_raised": 1},
        {**of_a_run, "job": "by hand", "observed": 0, "followed": 0, "flags_raised": 0},
    ]
    bodies = b"".join(sent.bodies())
    assert b"FIGI-" not in bodies
    assert b"CIK-" not in bodies


def test_an_open_flag_alerts_only_while_its_security_is_a_member_of_a_universe(
    archive: Path, settings: Settings, alert: Alert
) -> None:
    """AAA, which was a member once, and BBB, which is one, are flagged, and so is CCC, in none."""
    settings.LOGFIRE_TOKEN = "invented-token"
    settings.LOGFIRE_ENVIRONMENT = "prod"
    land_symbols(archive, day(1), CCC=("Common Stock", "NYSE"))
    land_mapping(archive, day(1), ELSE, *((code, f"FIGI-{code}") for code in ("AAA", "BBB", "CCC")))
    identity("admit", "--all")
    land_mapping(archive, day(2), ELSE)
    tens = Universe.objects.create(name="tens", first_day=LONG_AGO, last_day=LONG_AGO)
    Member.objects.create(
        universe=tens,
        security_id=1,
        since=LONG_AGO,
        until=ENDED,
        written_at=day(1),
        until_written_at=day(1),
    )
    assert "flags open 3, on members 0" in identity("observe", "--job", "before")
    Member.objects.create(universe=tens, security_id=2, since=LONG_AGO, written_at=day(1))
    assert "flags open 3, on members 1" in identity("observe", "--job", "daily")

    listed = [line for line in identity("flags").splitlines() if line.startswith("flag")]
    assert [line.rpartition(", ")[2] for line in listed] == [
        "in no universe",
        "a member of tens",
        "in no universe",
        "on members 1",
    ]
    close_flag(2, reason="looked at")
    identity("observe", "--job", "after")
    assert [row[2:] for row in alert("A flag is open", 0)] == [("daily", "0", "1")]

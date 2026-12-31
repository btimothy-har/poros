"""`poros load bars`, run on invented captures and this copy's own ClickHouse database."""

import fcntl
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, land
from tests.conftest import EODHD_RAW

NUMBERS = ("open", "high", "low", "close", "adjusted_close", "volume")
MONDAY, TUESDAY = date(2027, 1, 4), date(2027, 1, 5)
ARRIVED = datetime(2027, 1, 6, 1, 30, 0, 123457, tzinfo=UTC)
LATER = ARRIVED + timedelta(microseconds=1)


def row(code: str = "AAA", day: str = "2027-01-04", **numbers: str) -> str:
    """One row as EODHD writes it, with each number as the text that stands in the file."""
    texts = {**dict.fromkeys(NUMBERS, "1.5"), **numbers}
    fields = "".join(f',"{name}":{text}' for name, text in texts.items())
    return f'{{"code":"{code}","exchange_short_name":"US","date":"{day}"{fields}}}'


def landed(archive: Path, body: str, session: date = MONDAY, at: datetime = ARRIVED) -> Capture:
    return land(
        archive,
        DATASETS["bars"],
        session,
        params={},
        requested_at=at,
        arrived_at=at,
        content=body.encode(),
    )


def table(clickhouse: Client) -> list[tuple[Any, ...]]:
    """Every row of the table in a fixed order, with the numbers as ClickHouse writes them."""
    numbers = ", ".join(f"toString({name})" for name in NUMBERS)
    columns = f"toString(session), toString(arrived_at), code, toString(date), {numbers}"
    query = f"SELECT exchange_short_name, {columns} FROM {EODHD_RAW}.daily_prices ORDER BY ALL"
    return [tuple(found) for found in clickhouse.query(query).result_rows]


def sessions_and_codes(clickhouse: Client) -> list[tuple[str, str]]:
    return [(found[1], found[3]) for found in table(clickhouse)]


def test_a_row_is_loaded_with_its_nine_fields_and_its_capture(
    archive: Path, clickhouse: Client
) -> None:
    numbers = {name: f"{place}.25" for place, name in enumerate(NUMBERS, start=1)}
    landed(archive, f"[{row(**numbers)}]")
    call_command("load", "bars")
    values = ("1.25", "2.25", "3.25", "4.25", "5.25", "6.25")
    assert table(clickhouse) == [
        ("US", "2027-01-04", "2027-01-06 01:30:00.123457", "AAA", "2027-01-04", *values)
    ]


@pytest.mark.parametrize(
    ("text", "stored"),
    [
        pytest.param("0.123456789012345678", "0.123456789012345678", id="many decimals"),
        pytest.param("12345678901234567.123456789", "12345678901234567.123456789", id="no float"),
        pytest.param("98765432109876543210.25", "98765432109876543210.25", id="very large"),
        pytest.param("9007199254740993", "9007199254740993", id="an integer that no float is"),
        pytest.param("12.3400", "12.34", id="zeros at the end"),
        pytest.param("1.25e-7", "0.000000125", id="an exponent"),
        pytest.param("-3.75", "-3.75", id="negative"),
    ],
)
def test_a_number_is_stored_exactly_as_the_file_writes_it(
    archive: Path, clickhouse: Client, text: str, stored: str
) -> None:
    landed(archive, f"[{row(**dict.fromkeys(NUMBERS, text))}]")
    call_command("load", "bars")
    [found] = table(clickhouse)
    assert found[5:] == (stored,) * 6


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param("", "the body is empty", id="empty"),
        pytest.param("<html>", "the body is not JSON", id="not JSON"),
        pytest.param("{}", "the body is not a list of rows", id="not a list"),
        pytest.param(f"[{row()},7]", "row 2 is not an object", id="not an object"),
        pytest.param(
            f"[{row()},{row(close='0.1234567890123456789')}]",
            "row 2: close has more digits",
            id="19 decimals",
        ),
        pytest.param(
            f"[{row(volume='123456789012345678901')}]",
            "row 1: volume has more digits",
            id="21 digits before the point",
        ),
        pytest.param(
            f"[{row(low='1e1000000000000000000')}]",
            "row 1: low has more digits",
            id="an exponent that Decimal refuses",
        ),
        pytest.param("[" * 100_000, "the body is not JSON", id="nested too deep"),
        pytest.param(
            f"[{row(code=chr(92) + 'ud800')}]",
            "row 1: code has a broken character",
            id="half a pair",
        ),
        pytest.param(f"[{row(open='NaN')}]", "row 1: open is not a number", id="NaN"),
        pytest.param(f"[{row(open=chr(34) * 2)}]", "row 1: open is not a number", id="a text"),
        pytest.param(f"[{row(code='')}]", "row 1: code is not a text, or is empty", id="no code"),
        pytest.param(f"[{row(day='2027-02-30')}]", "row 1: date is not a day", id="no such day"),
        pytest.param(f"[{row(day='1969-12-31')}]", "row 1: date is not a day", id="too early"),
        pytest.param(f"[{row(name='1')}]", "row 1 has unknown fields: name", id="a tenth field"),
        pytest.param(f'[{row()[:-1]},"close":2}}]', "row 1 has a field twice", id="a field twice"),
    ],
)
def test_a_capture_that_cannot_be_loaded_is_named_and_the_others_are_loaded(
    archive: Path,
    clickhouse: Client,
    capsys: pytest.CaptureFixture[str],
    body: str,
    reason: str,
) -> None:
    bad = landed(archive, body)
    landed(archive, f"[{row('GOOD')}]", TUESDAY, LATER)
    before = {path: path.read_bytes() for path in archive.rglob("*.*") if path.is_file()}
    with pytest.raises(CommandError) as failure:
        call_command("load", "bars")
    name = f"bars/2027-01-04/{bad.response.name}"
    assert str(failure.value) == f"1 captures not loaded: {name}"
    assert f"{bad.response}: {reason}" in capsys.readouterr().err
    assert sessions_and_codes(clickhouse) == [("2027-01-05", "GOOD")]
    assert {path: path.read_bytes() for path in archive.rglob("*.*") if path.is_file()} == before


def test_a_damaged_file_is_named_and_the_others_are_loaded(
    archive: Path, clickhouse: Client, capsys: pytest.CaptureFixture[str]
) -> None:
    damaged, gone = landed(archive, "[]"), landed(archive, "[]", at=LATER)
    damaged.response.write_bytes(b"not gzip")
    gone.response.unlink()
    landed(archive, f"[{row('GOOD')}]", TUESDAY)
    with pytest.raises(CommandError, match="2 captures not loaded"):
        call_command("load", "bars")
    printed = capsys.readouterr().err
    assert f"{damaged.response} is damaged" in printed
    assert f"{gone.response}: its files cannot be read" in printed
    assert sessions_and_codes(clickhouse) == [("2027-01-05", "GOOD")]


def test_a_second_load_adds_only_what_has_landed_since(archive: Path, clickhouse: Client) -> None:
    landed(archive, f"[{row('AAA')},{row('BBB')}]")
    landed(archive, "[]", TUESDAY)
    call_command("load", "bars")
    first = table(clickhouse)
    call_command("load", "bars")
    assert table(clickhouse) == first
    landed(archive, f"[{row('CCC')}]", TUESDAY, LATER)
    call_command("load", "bars")
    assert sessions_and_codes(clickhouse) == [
        ("2027-01-04", "AAA"),
        ("2027-01-04", "BBB"),
        ("2027-01-05", "CCC"),
    ]


def test_a_load_beside_a_running_one_is_refused_and_adds_nothing(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, f"[{row()}]")
    call_command("load", "bars")
    before = table(clickhouse)
    landed(archive, f"[{row()}]", TUESDAY)
    running = os.open(archive, os.O_RDONLY)
    try:
        fcntl.flock(running, fcntl.LOCK_EX)
        with pytest.raises(CommandError, match="another load is running"):
            call_command("load", "bars")
    finally:
        os.close(running)
    assert table(clickhouse) == before
    call_command("load", "bars")
    assert len(table(clickhouse)) == 2


def test_a_load_before_anything_has_landed_ends_well_with_an_empty_table(
    archive: Path, clickhouse: Client
) -> None:
    assert not archive.exists()
    call_command("load", "bars")
    assert table(clickhouse) == []


def test_odd_rows_all_stay(archive: Path, clickhouse: Client) -> None:
    without_close = row("NONE").replace('"close":1.5,', "")
    rows = [
        row("NULL", close="null"),
        without_close,
        row("ZERO", close="0", volume="0"),
        row("OTHER", day="2027-01-01"),
        row("TWICE"),
        row("TWICE"),
    ]
    landed(archive, f"[{','.join(rows)}]")
    call_command("load", "bars")
    assert [(found[3], found[4], found[8], found[10]) for found in table(clickhouse)] == [
        ("NONE", "2027-01-04", None, "1.5"),
        ("NULL", "2027-01-04", None, "1.5"),
        ("OTHER", "2027-01-01", "1.5", "1.5"),
        ("TWICE", "2027-01-04", "1.5", "1.5"),
        ("TWICE", "2027-01-04", "1.5", "1.5"),
        ("ZERO", "2027-01-04", "0", "0"),
    ]


def test_a_session_captured_twice_is_there_twice_told_apart_by_its_captures(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, f"[{row(volume='10')}]")
    landed(archive, f"[{row(volume='20.5')}]", at=LATER)
    call_command("load", "bars")
    assert [(found[1], found[2], found[10]) for found in table(clickhouse)] == [
        ("2027-01-04", "2027-01-06 01:30:00.123457", "10"),
        ("2027-01-04", "2027-01-06 01:30:00.123458", "20.5"),
    ]


def test_a_response_without_a_manifest_is_not_loaded(archive: Path, clickhouse: Client) -> None:
    landed(archive, f"[{row()}]").manifest.unlink()
    call_command("load", "bars")
    assert table(clickhouse) == []


def test_a_dropped_table_is_the_same_again_after_a_load(archive: Path, clickhouse: Client) -> None:
    landed(archive, f"[{row('AAA')},{row('BBB', close='0.1')}]")
    landed(archive, f"[{row('AAA')}]", TUESDAY, LATER)
    call_command("load", "bars")
    before = table(clickhouse)
    assert len(before) == 3
    clickhouse.command(f"DROP TABLE {EODHD_RAW}.daily_prices SYNC")
    call_command("load", "bars")
    assert table(clickhouse) == before


def test_two_captures_of_a_session_with_the_same_rows_are_both_there(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, f"[{row()}]")
    landed(archive, f"[{row()}]", at=LATER)
    call_command("load", "bars")
    assert [(found[2], found[3]) for found in table(clickhouse)] == [
        ("2027-01-06 01:30:00.123457", "AAA"),
        ("2027-01-06 01:30:00.123458", "AAA"),
    ]

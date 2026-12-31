"""`poros load splits` and `poros load dividends`, on invented captures and this copy's own
ClickHouse database. What they share with `load bars` is tested there."""

import gzip
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, land
from poros.warehouse.raw import tables
from tests.conftest import EODHD_RAW

SQL = Path(tables.__file__).parent
MONDAY, TUESDAY = date(2027, 1, 4), date(2027, 1, 5)
ARRIVED = datetime(2027, 1, 6, 1, 30, 0, 123457, tzinfo=UTC)
LATER = ARRIVED + timedelta(microseconds=1)

TABLES = {"bars": "daily_prices", "splits": "splits", "dividends": "dividends"}

# One invented row of each, as the fields' texts.
ROWS: dict[str, dict[str, str | None]] = {
    "splits": {"code": "AAA", "date": "2027-01-04", "exchange": "US", "split": "3.000000/2.000000"},
    "dividends": {
        "code": "AAA",
        "exchange": "US",
        "date": "2027-01-04",
        "dividend": "0.12500",
        "currency": "USD",
        "unadjustedValue": "0.2500000000",
        "declarationDate": "2026-12-01",
        "recordDate": "2027-01-05",
        "paymentDate": "2027-01-20",
        "period": "Quarterly",
    },
}


def body(dataset: str, *changes: dict[str, Any]) -> str:
    return json.dumps([{**ROWS[dataset], **change} for change in changes])


def landed(
    archive: Path,
    dataset: str,
    content: str,
    session: date = MONDAY,
    at: datetime = ARRIVED,
) -> Capture:
    return land(
        archive,
        DATASETS[dataset],
        session,
        params={},
        requested_at=at,
        arrived_at=at,
        content=content.encode(),
    )


def table(clickhouse: Client, dataset: str) -> list[dict[str, Any]]:
    query = f"SELECT * FROM {EODHD_RAW}.{TABLES[dataset]} ORDER BY session, arrived_at, code"
    result = clickhouse.query(query)
    return [dict(zip(result.column_names, found, strict=True)) for found in result.result_rows]


def codes(clickhouse: Client, dataset: str) -> list[tuple[date, str]]:
    return [(found["session"], found["code"]) for found in table(clickhouse, dataset)]


@pytest.mark.parametrize("dataset", ROWS)
def test_every_row_of_every_capture_is_loaded_once(
    archive: Path, clickhouse: Client, dataset: str
) -> None:
    landed(archive, dataset, body(dataset, {}, {"code": "BBB"}))
    landed(archive, dataset, body(dataset, {"code": "CCC"}), at=LATER)
    landed(archive, dataset, "[]", TUESDAY)
    call_command("load", dataset)
    call_command("load", dataset)
    assert codes(clickhouse, dataset) == [(MONDAY, "AAA"), (MONDAY, "BBB"), (MONDAY, "CCC")]


def test_a_split_is_kept_with_its_fields_and_its_capture(archive: Path, clickhouse: Client) -> None:
    landed(archive, "splits", body("splits", {}))
    call_command("load", "splits")
    [found] = table(clickhouse, "splits")
    assert found.pop("arrived_at").replace(tzinfo=UTC) == ARRIVED
    assert found == {**ROWS["splits"], "session": MONDAY, "date": MONDAY, "untyped": {}}


def test_a_dividend_is_kept_with_its_fields_and_its_capture(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, "dividends", body("dividends", {}))
    call_command("load", "dividends")
    [found] = table(clickhouse, "dividends")
    assert found.pop("arrived_at").replace(tzinfo=UTC) == ARRIVED
    assert {name: str(value) for name, value in found.items()} == {
        **ROWS["dividends"],
        "session": "2027-01-04",
        # A Decimal comes back with all of the column's places.
        "dividend": "0.125000000000000000",
        "unadjustedValue": "0.250000000000000000",
        "untyped": "{}",
    }


@pytest.mark.parametrize(
    "amount",
    [
        "0.00000",
        "0.10000",
        "99999.99999",
        "0.0000000001",
        "999.9999999999",
        "-0.00001",
        "12345678901234567890.123456789012345678",
        "9007199254740993.00000",
    ],
)
def test_an_amount_reads_back_digit_for_digit(
    archive: Path, clickhouse: Client, amount: str
) -> None:
    landed(archive, "dividends", body("dividends", {"dividend": amount, "unadjustedValue": amount}))
    call_command("load", "dividends")
    places = len(amount.partition(".")[2])
    query = (
        f"SELECT toDecimalString(dividend, {places}), toDecimalString(unadjustedValue, {places}) "
        f"FROM {EODHD_RAW}.dividends"
    )
    assert [tuple(found) for found in clickhouse.query(query).result_rows] == [(amount, amount)]


def test_a_null_date_and_period_stay_null_and_a_period_is_kept_as_sent(
    archive: Path, clickhouse: Client
) -> None:
    fields = ("declarationDate", "recordDate", "paymentDate", "period")
    without = dict.fromkeys(fields)
    landed(
        archive, "dividends", body("dividends", without, {"code": "BBB", "period": "SemiAnnual"})
    )
    call_command("load", "dividends")
    first, second = table(clickhouse, "dividends")
    assert [first[name] for name in fields] == [None] * 4
    assert second["period"] == "SemiAnnual"


@pytest.mark.parametrize(
    ("dataset", "field", "value", "written"),
    [
        pytest.param("dividends", "currency", None, "null", id="no currency"),
        pytest.param(
            "dividends", "declarationDate", "1969-12-31", '"1969-12-31"', id="before 1970"
        ),
        pytest.param("dividends", "recordDate", "1899-12-31", '"1899-12-31"', id="before 1900"),
        pytest.param("dividends", "date", "0000-00-00", '"0000-00-00"', id="no such day"),
        pytest.param("dividends", "dividend", "0.1234567890123456789", None, id="19 decimals"),
        pytest.param("dividends", "unadjustedValue", 1.5, "1.5", id="a number, not a text"),
        pytest.param("dividends", "period", ["a"], None, id="a list"),
        pytest.param("dividends", "exchange", "", '""', id="empty"),
        pytest.param("splits", "split", None, "null", id="no ratio"),
        pytest.param("splits", "date", "1899-12-31", '"1899-12-31"', id="split before 1900"),
    ],
)
def test_a_row_with_a_value_that_cannot_be_typed_is_loaded_and_says_which(
    archive: Path,
    clickhouse: Client,
    capsys: pytest.CaptureFixture[str],
    dataset: str,
    field: str,
    value: Any,
    written: str | None,
) -> None:
    landed(archive, dataset, body(dataset, {}, {"code": "BBB", field: value}))
    call_command("load", dataset)
    good, odd = table(clickhouse, dataset)
    assert (good["untyped"], odd["code"], odd[field]) == ({}, "BBB", None)
    assert list(odd["untyped"]) == [field]
    if written is None:  # Its form is not what is tested here.
        assert odd["untyped"][field]
    else:
        assert odd["untyped"][field] == written
    assert "2 rows, 1 values not typed" in capsys.readouterr().out


def test_a_missing_field_and_a_missing_code_are_told_apart_from_what_was_written(
    archive: Path, clickhouse: Client
) -> None:
    without = {name: value for name, value in ROWS["dividends"].items() if name != "currency"}
    landed(archive, "dividends", json.dumps([{**without, "code": None}]))
    call_command("load", "dividends")
    [found] = table(clickhouse, "dividends")
    assert (found["code"], found["currency"]) == ("", None)
    assert found["untyped"] == {"code": "null", "currency": ""}


# The two tables that were on the server, as version 0.5.0 made them, after their move.
AS_0_5_0 = ("003_dividends.sql", "006_dividends_window.sql")


def test_a_capture_that_was_refused_is_taken_by_the_next_load_over_a_table_with_rows(
    archive: Path, clickhouse: Client
) -> None:
    clickhouse.command(f"CREATE DATABASE {EODHD_RAW}")
    for name in AS_0_5_0:
        clickhouse.command((SQL / name).read_text(), parameters={"eodhd_raw": EODHD_RAW})
    landed(archive, "dividends", body("dividends", {}))
    clickhouse.insert(
        f"{EODHD_RAW}.dividends",
        [(MONDAY, ARRIVED, "AAA", "US", MONDAY, Decimal("0.125"), "USD", Decimal("0.25"))],
        column_names=(
            *("session", "arrived_at", "code", "exchange", "date"),
            *("dividend", "currency", "unadjustedValue"),
        ),
    )
    before = table(clickhouse, "dividends")
    landed(archive, "dividends", body("dividends", {"currency": None}), TUESDAY, LATER)
    call_command("load", "dividends")
    first, second = table(clickhouse, "dividends")
    assert first == {**before[0], "untyped": {}}
    assert second["untyped"] == {"currency": "null"}

    def mutations() -> Any:
        return clickhouse.command(
            f"SELECT count() FROM system.mutations WHERE database = '{EODHD_RAW}'"
        )

    done = mutations()
    call_command("load", "dividends")
    assert mutations() == done
    assert table(clickhouse, "dividends") == [first, second]


@pytest.mark.parametrize(
    ("dataset", "content", "reason"),
    [
        pytest.param("dividends", "{}", "the body is not a list of rows", id="not a list"),
        pytest.param(
            "splits", '[{"ratio":"2"}]', "row 1 has unknown fields: ratio", id="new field"
        ),
        pytest.param("dividends", "[7]", "row 1 is not an object", id="not rows"),
        pytest.param(
            "dividends", None, "does not match its manifest", id="not the manifest's bytes"
        ),
    ],
)
def test_a_capture_that_cannot_be_read_is_named_and_the_others_are_loaded(
    archive: Path,
    clickhouse: Client,
    capsys: pytest.CaptureFixture[str],
    dataset: str,
    content: str | None,
    reason: str,
) -> None:
    bad = landed(archive, dataset, content or "[]")
    if content is None:
        bad.response.write_bytes(gzip.compress(b"[{}]"))
    landed(archive, dataset, body(dataset, {"code": "GOOD"}), TUESDAY, LATER)
    with pytest.raises(CommandError, match="1 captures not loaded"):
        call_command("load", dataset)
    printed = capsys.readouterr().err
    assert str(bad.response) in printed and reason in printed
    assert codes(clickhouse, dataset) == [(TUESDAY, "GOOD")]


@pytest.mark.parametrize("dataset", ROWS)
def test_a_dropped_table_is_the_same_again_after_a_load(
    archive: Path, clickhouse: Client, dataset: str
) -> None:
    landed(archive, dataset, body(dataset, {}, {"code": "BBB"}))
    landed(archive, dataset, body(dataset, {}), TUESDAY, LATER)
    call_command("load", dataset)
    before = table(clickhouse, dataset)
    assert len(before) == 3
    clickhouse.command(f"DROP TABLE {EODHD_RAW}.{TABLES[dataset]} SYNC")
    call_command("load", dataset)
    assert table(clickhouse, dataset) == before

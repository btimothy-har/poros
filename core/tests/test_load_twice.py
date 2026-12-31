"""An insert that reaches ClickHouse twice, and `poros load --check`, which finds rows that are
there twice."""

from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command
from urllib3 import PoolManager
from urllib3.exceptions import ProtocolError

from poros.warehouse.raw.tables import create_tables
from tests.conftest import EODHD_RAW

from .test_load_splits_dividends import LATER, TABLES, TUESDAY, body, codes, landed

WINDOW = "non_replicated_deduplication_window"
DATASETS = ("bars", "splits", "dividends")
BAR = '{"code":"%s","exchange_short_name":"US","date":"2027-01-04","close":1.5}'


def content(dataset: str, *wanted: str) -> str:
    if dataset == "bars":
        return f"[{','.join(BAR % code for code in wanted)}]"
    return body(dataset, *({"code": code} for code in wanted))


@pytest.fixture
def lost_answer(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Lose the answer to the first insert after ClickHouse has taken it, as a closed connection
    does. Returns the address of every insert that reached ClickHouse."""
    taken: list[str] = []
    send = PoolManager.request

    def request(pool: PoolManager, method: str, url: str, **kwargs: Any) -> Any:
        response = send(pool, method, url, **kwargs)
        body = kwargs.get("body")
        if method == "POST" and not isinstance(body, (bytes, str, type(None))):  # An insert's.
            assert response.status == 200
            taken.append(url)
            if len(taken) == 1:
                raise ProtocolError("Connection aborted.") from ConnectionResetError()
        return response

    monkeypatch.setattr(PoolManager, "request", request)
    return taken


@pytest.mark.parametrize("dataset", DATASETS)
def test_an_insert_that_is_sent_again_adds_its_rows_once(
    archive: Path, clickhouse: Client, lost_answer: list[str], dataset: str
) -> None:
    landed(archive, dataset, content(dataset, "AAA", "BBB"))
    call_command("load", dataset)
    assert len(lost_answer) == 2
    assert [code for _, code in codes(clickhouse, dataset)] == ["AAA", "BBB"]


@pytest.mark.usefixtures("archive")
def test_a_table_with_rows_gets_its_window_without_being_rewritten(clickhouse: Client) -> None:
    table = f"{EODHD_RAW}.daily_prices"
    create_tables(clickhouse)
    clickhouse.command(f"ALTER TABLE {table} MODIFY SETTING {WINDOW} = 0")
    clickhouse.command(
        f"INSERT INTO {table} (session, code) VALUES ('2027-01-04', 'OLD')",
        settings={"async_insert": 0},
    )
    parts = (
        "SELECT name, modification_time FROM system.parts WHERE table = 'daily_prices' "
        f"AND database = '{EODHD_RAW}' AND active"
    )
    before = clickhouse.query(parts).result_rows
    call_command("load", "bars")
    assert clickhouse.query(parts).result_rows == before
    mutations = (
        "SELECT count() FROM system.mutations WHERE table = 'daily_prices' "
        f"AND database = '{EODHD_RAW}'"
    )
    assert clickhouse.command(mutations) == 0
    assert f"{WINDOW} = 100" in str(clickhouse.command(f"SHOW CREATE TABLE {table}"))


@pytest.mark.parametrize("dataset", DATASETS)
def test_the_check_names_each_capture_with_more_rows_than_its_file_and_adds_none(
    archive: Path, clickhouse: Client, capsys: pytest.CaptureFixture[str], dataset: str
) -> None:
    landed(archive, dataset, content(dataset, "AAA", "BBB"))
    landed(archive, dataset, content(dataset, "AAA", "AAA"), TUESDAY, LATER)
    call_command("load", dataset)
    call_command("load", dataset, check=True)
    # As a load without a window left it: the first capture's rows a second time.
    table = f"{EODHD_RAW}.{TABLES[dataset]}"
    clickhouse.command(
        f"INSERT INTO {table} SELECT * FROM {table} WHERE session = '2027-01-04'",
        settings={"async_insert": 0},
    )
    landed(archive, dataset, content(dataset, "NEW"), TUESDAY)
    capsys.readouterr()
    with pytest.raises(CommandError, match="^1 captures with more rows than their file, 0 not"):
        call_command("load", dataset, check=True)
    assert capsys.readouterr().err == (
        f"{dataset} for 2027-01-04, arrived_at 2027-01-06 01:30:00.123457: "
        f"4 rows in eodhd_raw.{TABLES[dataset]}, 2 in its file\n"
    )
    assert len(codes(clickhouse, dataset)) == 6


@pytest.mark.usefixtures("clickhouse")
def test_the_check_says_when_a_capture_has_no_file_to_compare_with(
    archive: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capture = landed(archive, "splits", content("splits", "AAA"))
    call_command("load", "splits")
    capture.manifest.unlink()
    with pytest.raises(CommandError, match="0 captures with more rows than their file, 1 not"):
        call_command("load", "splits", check=True)
    assert "not checked, it is not in the archive" in capsys.readouterr().err

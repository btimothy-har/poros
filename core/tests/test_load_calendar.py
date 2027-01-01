"""`poros load exchange-details`, on invented captures and this copy's own ClickHouse database.
What it shares with `load bars` is tested there."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import land
from tests.conftest import EODHD_RAW

DAY = date(2027, 1, 4)
MORNING = datetime(2027, 1, 4, 13, 0, tzinfo=UTC)
NEW_YEAR = {"Date": "2027-01-01", "Holiday": "Invented New Year", "Type": "official"}
EVE = {"Date": "2027-11-26", "Holiday": "Invented Eve", "Type": "official", "EarlyClose": "13:00"}


def _keyed(rows: list[Any] | dict[str, Any] | tuple[()]) -> dict[str, Any]:
    """The rows as the provider sends them, under their numbers."""
    return rows if isinstance(rows, dict) else {str(number): row for number, row in enumerate(rows)}


def landed(
    archive: Path,
    holidays: list[Any] | dict[str, Any],
    early: list[Any] | dict[str, Any] | tuple[()] = (),
    *,
    arrived: datetime = MORNING,
) -> None:
    """A capture of the exchange details, with what else the provider sends beside them."""
    answer = {
        "Code": "US",
        "Timezone": "America/New_York",
        "TradingHours": {"Open": "09:30:00", "Close": "16:00:00"},
        "ExchangeHolidays": _keyed(holidays),
        "ExchangeEarlyCloseDays": _keyed(early),
    }
    land(
        archive,
        DATASETS["exchange-details"],
        DAY,
        params={},
        requested_at=arrived - timedelta(seconds=1),
        arrived_at=arrived,
        content=json.dumps(answer).encode(),
    )


def rows(client: Client, columns: str, table: str) -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {EODHD_RAW}.{table} ORDER BY ALL"
    return [tuple(row) for row in client.query(query).result_rows]


def test_every_holiday_and_early_close_of_each_capture_is_a_row_and_a_second_load_adds_nothing(
    archive: Path, clickhouse: Client
) -> None:
    weekend = {**NEW_YEAR, "Date": "2027-01-02"}
    landed(archive, [NEW_YEAR, weekend], [EVE])
    landed(archive, [NEW_YEAR], arrived=MORNING + timedelta(days=1))  # Without any early close.
    call_command("load", "exchange-details")
    call_command("load", "exchange-details")
    assert rows(clickhouse, "arrived_at, Date, Holiday, Type", "exchange_holidays") == [
        (datetime(2027, 1, 4, 13), date(2027, 1, 1), "Invented New Year", "official"),  # noqa: DTZ001
        (datetime(2027, 1, 4, 13), date(2027, 1, 2), "Invented New Year", "official"),  # noqa: DTZ001
        (datetime(2027, 1, 5, 13), date(2027, 1, 1), "Invented New Year", "official"),  # noqa: DTZ001
    ]
    assert rows(clickhouse, "Date, Holiday, EarlyClose, untyped", "exchange_early_closes") == [
        (date(2027, 11, 26), "Invented Eve", "13:00", {})
    ]


def test_a_value_that_cannot_be_typed_is_left_out_and_named(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, [{**NEW_YEAR, "Date": "soon"}], [{**EVE, "EarlyClose": 13}])
    call_command("load", "exchange-details")
    assert rows(clickhouse, "Date, Holiday, untyped", "exchange_holidays") == [
        (None, "Invented New Year", {"Date": '"soon"'})
    ]
    assert rows(clickhouse, "EarlyClose, untyped", "exchange_early_closes") == [
        (None, {"EarlyClose": "13"})
    ]


@pytest.mark.parametrize(
    ("holidays", "early"),
    [
        pytest.param([NEW_YEAR], [{**EVE, "Invented": 1}], id="an unknown field"),
        pytest.param({"0": "words"}, {}, id="not rows"),
    ],
)
def test_a_capture_that_one_table_refuses_is_in_neither(
    archive: Path, clickhouse: Client, holidays: Any, early: Any
) -> None:
    landed(archive, holidays, early)
    with pytest.raises(CommandError, match="1 captures not loaded: exchange-details/2027-01-04/"):
        call_command("load", "exchange-details")
    assert rows(clickhouse, "Date", "exchange_holidays") == []
    assert rows(clickhouse, "Date", "exchange_early_closes") == []


def test_an_answer_without_the_holidays_is_refused(archive: Path, clickhouse: Client) -> None:
    land(
        archive,
        DATASETS["exchange-details"],
        DAY,
        params={},
        requested_at=MORNING,
        arrived_at=MORNING,
        content=b'{"Code": "US"}',
    )
    with pytest.raises(CommandError, match="captures not loaded"):
        call_command("load", "exchange-details")
    assert rows(clickhouse, "Date", "exchange_holidays") == []

"""`poros load news` and `poros load symbol-changes`, on invented captures and this copy's own
ClickHouse database. What they share with `load bars` is tested there."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import Capture, Page, land, land_pages
from tests.conftest import EODHD_RAW

MONDAY = date(2027, 1, 4)
MORNING = datetime(2027, 1, 4, 13, 0, tzinfo=UTC)
NEXT_DAY = datetime(2027, 1, 5, 13, 0, tzinfo=UTC)


def article(title: str, **fields: Any) -> dict[str, Any]:
    return {
        "date": "2027-01-04T12:30:00+00:00",
        "title": title,
        "content": f"The invented text of {title}.",
        "link": f"https://example.invalid/{title}",
        "symbols": ["AAA.US"],
        "tags": ["INVENTED"],
        "sentiment": {"neg": 0, "neu": 0.5, "pos": 0.5, "polarity": 0.25},
        **fields,
    }


def landed(archive: Path, requested: datetime, *pages: list[Any] | str) -> Capture:
    """A capture of Monday's news, as many pages."""
    return land_pages(
        archive,
        DATASETS["news"],
        MONDAY,
        [
            Page(
                params={"offset": str(number * 1000)},
                requested_at=requested + timedelta(seconds=number),
                arrived_at=requested + timedelta(seconds=number, milliseconds=500),
                content=(page if isinstance(page, str) else json.dumps(page)).encode(),
            )
            for number, page in enumerate(pages)
        ],
    )


def rows(client: Client, columns: str, table: str = "news") -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {EODHD_RAW}.{table} ORDER BY ALL"
    return [tuple(row) for row in client.query(query).result_rows]


def test_every_article_of_every_page_is_a_row_as_it_was_sent_and_a_second_load_adds_nothing(
    archive: Path, clickhouse: Client
) -> None:
    sent = article(
        "One",
        date="2027-01-04T07:30:00-05:00",
        symbols=["AAA.US", "BBB.LSE"],
        tags=[],
        sentiment={"polarity": "POLARITY", "new": 1, "pos": None},
    )
    # Written into the text itself, because a float of Python's would lose its last digits.
    first = json.dumps([sent, article("Two")]).replace('"POLARITY"', "-0.123456789012345678")
    landed(archive, MORNING, first, [article("Three")])
    call_command("load", "news")
    call_command("load", "news")
    assert [row[0] for row in rows(clickhouse, "title")] == ["One", "Three", "Two"]
    columns = "date, title, content, link, symbols, tags, sentiment, untyped, session"
    assert rows(clickhouse, columns)[0] == (
        datetime(2027, 1, 4, 12, 30),  # noqa: DTZ001
        "One",
        "The invented text of One.",
        "https://example.invalid/One",
        ["AAA.US", "BBB.LSE"],
        [],
        {"polarity": Decimal("-0.123456789012345678"), "new": Decimal(1)},
        {},
        MONDAY,
    )


def test_today_so_far_and_the_whole_day_are_both_loaded_and_can_be_told_apart(
    archive: Path, clickhouse: Client
) -> None:
    landed(archive, MORNING, [article("One")])
    landed(archive, NEXT_DAY, [article("One"), article("Two")])
    call_command("load", "news")
    assert rows(
        clickhouse, "title, toDate(requested_at, 'America/New_York') > session AS whole_day"
    ) == [("One", False), ("One", True), ("Two", True)]


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        pytest.param(
            [article("Two", surprise=1)], "row 1 has unknown fields: surprise", id="a new field"
        ),
        pytest.param([1], "row 1 is not an object", id="no object"),
        pytest.param("not JSON", "the body is not JSON", id="no JSON"),
        pytest.param('{"title": "Two"}', "the body is not a list of rows", id="no list"),
        pytest.param("", "the body is empty", id="empty"),
    ],
)
def test_a_page_that_is_refused_is_named_and_keeps_out_its_capture_and_no_other(
    archive: Path,
    clickhouse: Client,
    capsys: pytest.CaptureFixture[str],
    page: list[Any] | str,
    reason: str,
) -> None:
    bad = landed(archive, MORNING, [article("One")], page)
    landed(archive, NEXT_DAY, [article("Three")])
    second = bad.manifest.with_name(
        bad.manifest.name.replace(".manifest.json", ".0002.response.gz")
    )
    assert second.exists()
    with pytest.raises(CommandError, match=f"news/2027-01-04/{second.name}"):
        call_command("load", "news")
    assert f"{second}: {reason}" in capsys.readouterr().err
    assert rows(clickhouse, "title") == [("Three",)]


def test_a_capture_of_news_as_one_response_is_refused_and_says_why(
    archive: Path, clickhouse: Client, capsys: pytest.CaptureFixture[str]
) -> None:
    times = {"requested_at": MORNING, "arrived_at": MORNING}
    bad = land(archive, DATASETS["news"], MONDAY, params={}, content=b"[]", **times)
    with pytest.raises(CommandError, match=bad.manifest.name):
        call_command("load", "news")
    assert f"{bad.manifest} is of one response" in capsys.readouterr().err
    assert rows(clickhouse, "title") == []


def test_a_page_that_is_damaged_or_gone_is_named(
    archive: Path, clickhouse: Client, capsys: pytest.CaptureFixture[str]
) -> None:
    damaged = landed(archive, MORNING, [article("One")], [article("Two")])
    gone = landed(archive, NEXT_DAY, [article("Three")])
    name = damaged.manifest.name.replace(".manifest.json", ".0002.response.gz")
    damaged.manifest.with_name(name).write_bytes(b"not gzip")
    missing = gone.manifest.name.replace(".manifest.json", ".0001.response.gz")
    gone.manifest.with_name(missing).unlink()
    with pytest.raises(CommandError) as failure:
        call_command("load", "news")
    # No page is known to be at fault from outside, so the record has the manifest, which is there.
    assert damaged.manifest.name in str(failure.value)
    assert gone.manifest.name in str(failure.value)
    errors = capsys.readouterr().err
    assert name in errors
    assert missing in errors
    assert rows(clickhouse, "title") == []


def test_a_value_that_cannot_be_typed_is_left_out_of_its_row_and_named(
    archive: Path, clickhouse: Client
) -> None:
    odd = article("Odd", date="2027-01-04", symbols="AAA.US", tags=[1], sentiment={"pos": "high"})
    landed(archive, MORNING, [odd])
    call_command("load", "news")
    assert rows(clickhouse, "date, title, symbols, tags, sentiment, untyped") == [
        (
            None,
            "Odd",
            [],
            [],
            {},
            {
                "date": '"2027-01-04"',
                "symbols": '"AAA.US"',
                "tags": "a list or an object, which only landing has",
                "sentiment": "a list or an object, which only landing has",
            },
        )
    ]


def test_symbol_changes_are_loaded(archive: Path, clickhouse: Client) -> None:
    change = {
        "old_symbol": "OLDX",
        "new_symbol": "NEWX",
        "company_name": "Invented",
        "effective": "2027-01-04",
        "exchange": "US",
    }
    land(
        archive,
        DATASETS["symbol-changes"],
        MONDAY,
        params={},
        requested_at=MORNING,
        arrived_at=MORNING,
        content=json.dumps([change]).encode(),
    )
    call_command("load", "symbol-changes")
    assert rows(clickhouse, ", ".join(change), "symbol_changes") == [
        ("OLDX", "NEWX", "Invented", MONDAY, "US")
    ]

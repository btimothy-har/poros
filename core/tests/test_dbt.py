"""The dbt project in `dbt`, run as `make dbt` runs it, over invented rows.

It is tested from here, because the tables that it reads are `poros`'s.
"""

import importlib.util
import json
import os
import subprocess
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from clickhouse_connect.driver.client import Client
from django.conf import settings
from django.core.management import call_command
from pytest_django.fixtures import Settings

from poros.thinking.query import QueryError, about
from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import land
from poros.warehouse.identity.register import admit
from poros.warehouse.raw.tables import create_tables
from poros.warehouse.universe.copying import copy
from poros.warehouse.universe.models import Member, Universe
from tests.conftest import EODHD_RAW, MARKET_DATA, REFERENCE, Logfire
from tests.test_identity_command import land_mapping
from tests.test_load_earnings import landed as landed_calendar
from tests.test_load_earnings import report as calendar_row
from tests.test_load_events import landed as landed_releases
from tests.test_load_events import release
from tests.test_load_news import article, landed

PROJECT = Path(__file__).parents[2] / "dbt"
MONDAY, TUESDAY, WEDNESDAY = (date(2027, 1, day) for day in (4, 5, 6))
NEWER = datetime(2027, 1, 9, 1, 30, tzinfo=UTC)
LONG_AGO, FOREVER = datetime(2015, 1, 1, tzinfo=UTC), datetime(2200, 1, 1, tzinfo=UTC)
PRICES = ("open", "high", "low", "close", "adjusted_close", "volume")


def address(store: dict[str, Any]) -> str:
    login = f"{store['username']}:{store['password']}"
    return f"{store['interface']}://{login}@{store['host']}:{store['port']}/{store['database']}"


# The invented prices of these tests have days and years without a row, which the check of new
# gaps would fail. tests/test_price_gaps.py tests that check.
NOT_THE_GAPS = ("--exclude", "no_security_lacks_a_session_lately")


def dbt(command: str, folder: Path, *more: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: PLW1510
        ["uv", "run", "--locked", "--directory", PROJECT, "dbt", command, *more],
        env={
            # Not the whole environment, which can hold keys that dbt has no use for.
            "PATH": os.environ["PATH"],
            "HOME": os.environ["HOME"],
            "POROS_CLICKHOUSE_URL": address(settings.CLICKHOUSE),
            "DO_NOT_TRACK": "1",
            "DBT_TARGET_PATH": str(folder / "target"),
            "DBT_LOG_PATH": str(folder / "logs"),
        },
        capture_output=True,
        text=True,
    )


def build(folder: Path) -> None:
    run = dbt("build", folder, *NOT_THE_GAPS)
    assert run.returncode == 0, run.stdout + run.stderr


def failed_checks(folder: Path) -> list[str]:
    """Build, which has to end with an error, and return the names of the checks that failed."""
    run = dbt("build", folder, *NOT_THE_GAPS)
    assert run.returncode == 1, run.stdout + run.stderr
    return [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]


def add_bars(
    client: Client, session: date, *bars: tuple[Any, ...], arrived: datetime | None = None
) -> None:
    """Each is a code and its six numbers, all in one capture, which arrives the next morning."""
    arrived = arrived or datetime(session.year, session.month, session.day + 1, 1, 30, tzinfo=UTC)
    client.insert(
        f"{EODHD_RAW}.daily_prices",
        [(session, arrived, code, "US", session, *numbers) for code, *numbers in bars],
        column_names=("session", "arrived_at", "code", "exchange_short_name", "date", *PRICES),
    )


@pytest.fixture
def store(clickhouse: Client) -> Client:
    """AAA is security 1 and BBB is 2, both members. FUND is 3, and in no universe."""
    create_tables(clickhouse)
    codes = [
        (code, number, LONG_AGO, FOREVER) for number, code in enumerate(("AAA", "BBB", "FUND"), 1)
    ]
    clickhouse.insert(f"{REFERENCE}.security_codes", codes)
    members = [("sp-500", number, date(1957, 3, 4), date(2200, 1, 1)) for number in (1, 2)]
    clickhouse.insert(f"{REFERENCE}.universe_members", members)
    return clickhouse


def prices(client: Client, columns: str = "security_id, date, close") -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {MARKET_DATA}.daily_prices ORDER BY security_id, date"
    return [tuple(row) for row in client.query(query).result_rows]


def test_a_members_numbers_come_out_exactly_as_they_went_into_bronze(
    store: Client, tmp_path: Path
) -> None:
    all_places = Decimal("1.123456789012345678")
    very_large = Decimal("99999999999999999999.999999999999999999")
    smallest = Decimal("0.000000000000000001")
    numbers = (all_places, very_large, smallest, Decimal("0.1"), Decimal("-2.5"), Decimal("7.25"))
    add_bars(store, MONDAY, ("AAA", *numbers))
    build(tmp_path)
    columns = f"security_id, date, {', '.join(PRICES)}".replace("adjusted", "provider_adjusted")
    assert prices(store, columns) == [(1, MONDAY, *numbers)]


def test_what_is_said_of_a_model_and_its_columns_is_in_clickhouse(
    store: Client, tmp_path: Path
) -> None:
    add_bars(store, MONDAY, ("AAA", 1, 1, 1, 1, 1, 1))
    build(tmp_path)
    build(tmp_path)  # A later build swaps another table in.
    [said] = yaml.safe_load((PROJECT / "models" / "daily_prices.yml").read_text())["models"]
    here = {"database": MARKET_DATA}
    of = "FROM system.{} WHERE database = {{database:String}} AND {} = 'daily_prices'".format
    [(table,)] = store.query(f"SELECT comment {of('tables', 'name')}", here).result_rows
    assert table.strip() == said["description"].strip()
    columns = store.query(f"SELECT name, comment {of('columns', 'table')}", here).result_rows
    described = {column["name"]: column.get("description", "") for column in said["columns"]}
    assert {name: comment.strip() for name, comment in columns} == {
        name: text.strip() for name, text in described.items()
    }
    # And so a seat is told of them, by its tool.
    told = about("market_data.daily_prices").splitlines()
    assert told[:2] == ["market_data.daily_prices", " ".join(said["description"].split())]
    assert [line.split(" ", 1)[0] for line in told[3:]] == list(described)
    for line, text in zip(told[3:], described.values(), strict=True):
        assert line.endswith(": " + (" ".join(text.split()) or "Nothing is said of it."))
    files = [PROJECT / "models" / f"{sql.stem}.yml" for sql in (PROJECT / "models").glob("*.sql")]
    every = [yaml.safe_load(file.read_text())["models"][0] for file in files]
    assert dict(one.split("\n") for one in about(None).split("\n\n")) == {
        f"market_data.{model['name']}": " ".join(model["description"].split()) for model in every
    }
    with pytest.raises(QueryError, match="no such table that you can read. There are: daily_pric"):
        about("nowhere")


def test_a_day_captured_twice_has_the_newer_captures_row(store: Client, tmp_path: Path) -> None:
    add_bars(store, MONDAY, ("AAA", *[2] * 6), arrived=NEWER)
    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("BBB", *[1] * 6))
    build(tmp_path)
    # The newer capture has no row of BBB, which keeps the one it had.
    assert prices(store, "security_id, date, close, arrived_at") == [
        (1, MONDAY, 2, NEWER.replace(tzinfo=None)),
        (2, MONDAY, 1, datetime(2027, 1, 5, 1, 30)),  # noqa: DTZ001
    ]


def test_only_a_member_has_a_row_on_its_days_and_where_its_code_is_surely_its_own(
    store: Client, tmp_path: Path
) -> None:
    joined = [("sp-500", number, TUESDAY, date(2200, 1, 1)) for number in (4, 5)]
    store.insert(f"{REFERENCE}.universe_members", joined)
    gap = (datetime(2027, 1, 6, tzinfo=UTC), datetime(2027, 1, 7, tzinfo=UTC))
    codes = [
        ("JOINS", 4, LONG_AGO, FOREVER),
        ("DOUBT", 5, LONG_AGO, gap[0]),
        ("DOUBT", 5, gap[1], FOREVER),
    ]
    store.insert(f"{REFERENCE}.security_codes", codes)
    everyone = [(code, *[1] * 6) for code in ("AAA", "FUND", "JOINS", "DOUBT", "NOBODY")]
    for session in (MONDAY, TUESDAY, WEDNESDAY):
        add_bars(store, session, *everyone)
    build(tmp_path)
    assert [row[:2] for row in prices(store)] == [
        *((1, day) for day in (MONDAY, TUESDAY, WEDNESDAY)),
        *((4, day) for day in (TUESDAY, WEDNESDAY)),
        (5, WEDNESDAY),  # Tuesday's capture arrived in the gap.
    ]


def test_every_universe_of_the_project_is_built_with_one_row_for_each_security_and_day(
    store: Client, tmp_path: Path
) -> None:
    """AAA is in both universes, BENCH in `benchmarks` alone and FUND in neither."""
    admitted = datetime(2026, 12, 30, tzinfo=UTC)
    store.insert(f"{REFERENCE}.security_codes", [("BENCH", 4, admitted, FOREVER)])
    members = [("benchmarks", number, date(1993, 1, 29), date(2200, 1, 1)) for number in (1, 4)]
    store.insert(f"{REFERENCE}.universe_members", members)
    long_before = date(2005, 1, 3)  # Long before the code's days, and fetched after them.
    for session in (long_before, MONDAY):
        bars = [(code, *[1] * 6) for code in ("AAA", "FUND", "BENCH")]
        add_bars(store, session, *bars, arrived=NEWER)
    build(tmp_path)
    assert [row[:2] for row in prices(store)] == [
        (number, day) for number in (1, 4) for day in (long_before, MONDAY)
    ]


@pytest.mark.django_db
@pytest.mark.usefixtures("archive")
def test_a_share_that_is_admitted_and_in_no_universe_changes_no_row(
    clickhouse: Client, tmp_path: Path
) -> None:
    """AAA is the only member. Each share is admitted and copied as `daily` does it."""
    create_tables(clickhouse)
    admit("AAA", figi="FIGI-A", cik=None, at=LONG_AGO)
    now = datetime.now(UTC)
    universe = Universe.objects.create(name="sp-500", first_day=MONDAY, last_day=MONDAY)
    Member.objects.create(universe=universe, security_id=1, since=MONDAY, written_at=now)
    add_bars(clickhouse, MONDAY, ("AAA", *[1] * 6), ("BBB", *[1] * 6))
    copy(clickhouse)
    build(tmp_path)
    before = prices(clickhouse, "*")
    assert [row[0] for row in prices(clickhouse)] == [1]

    admit("BBB", figi="FIGI-B", cik=None, at=LONG_AGO)
    assert copy(clickhouse)["security_codes"] == 2
    build(tmp_path)
    assert prices(clickhouse, "*") == before


@pytest.mark.parametrize("table", ["security_codes", "universe_members"])
def test_a_row_is_gone_once_the_register_takes_its_code_or_member_back(
    store: Client, tmp_path: Path, table: str
) -> None:
    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("BBB", *[1] * 6))
    build(tmp_path)
    assert [row[0] for row in prices(store)] == [1, 2]
    store.command(f"DELETE FROM {REFERENCE}.{table} WHERE security_id = 2")
    build(tmp_path)
    assert [row[0] for row in prices(store)] == [1]


# Days of capture, at the time of day that `daily` runs, so that each is the same day in New York.
FIRST, SECOND, THIRD = (datetime(2026, 3, day, 13, tzinfo=UTC) for day in (2, 3, 4))
SECURITIES = "security_id, code, name, type, exchange, universes, listed, code_in_doubt"


def land_list(archive: Path, at: datetime, **named: str) -> None:
    """Land a symbol list of common stocks on the NYSE, each code with its company's name."""
    rows = [
        {"Code": code, "Name": name, "Type": "Common Stock", "Exchange": "NYSE"}
        for code, name in named.items()
    ]
    land(
        archive,
        DATASETS["symbols"],
        at.date(),
        params={},
        requested_at=at,
        arrived_at=at,
        content=json.dumps(rows).encode(),
    )


def daily_run(folder: Path) -> None:
    """What `daily` does after its capture, in its order, and then the models."""
    for command in (
        ["identity", "observe"],
        ["identity", "admit", "--all"],
        ["universe", "copy"],
        ["load", "bars", "splits", "dividends"],
        ["load", "symbols"],
    ):
        call_command(*command)
    build(folder)


def securities(client: Client, columns: str = SECURITIES) -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {MARKET_DATA}.securities ORDER BY security_id"
    return [tuple(row) for row in client.query(query).result_rows]


def first_day(archive: Path, folder: Path) -> None:
    """Four companies are listed and admitted, and then AAA joins the universe."""
    land_list(archive, FIRST, AAA="Alpha", BBB="Beta", CCC="Gamma", DDD="Delta")
    land_mapping(
        archive, FIRST, ("AAA", "FIGI-A"), ("BBB", "FIGI-B"), ("CCC", "FIGI-C"), ("DDD", "FIGI-D")
    )
    daily_run(folder)
    universe = Universe.objects.create(name="sp-500", first_day=MONDAY, last_day=MONDAY)
    Member.objects.create(universe=universe, security_id=1, since=FIRST.date(), written_at=FIRST)
    daily_run(folder)


@pytest.mark.django_db
def test_every_admitted_security_has_a_row_with_its_code_name_and_universes(
    archive: Path, clickhouse: Client, tmp_path: Path
) -> None:
    first_day(archive, tmp_path)
    assert securities(clickhouse) == [
        (1, "AAA", "Alpha", "Common Stock", "NYSE", ["sp-500"], True, False),
        (2, "BBB", "Beta", "Common Stock", "NYSE", [], True, False),
        (3, "CCC", "Gamma", "Common Stock", "NYSE", [], True, False),
        (4, "DDD", "Delta", "Common Stock", "NYSE", [], True, False),
    ]
    known = FIRST.replace(tzinfo=None)
    assert set(securities(clickhouse, "list_arrived_at, register_known_at")) == {(known, known)}


@pytest.mark.django_db
def test_a_new_code_a_security_that_is_gone_and_one_in_doubt_can_be_told_apart(
    archive: Path, clickhouse: Client, tmp_path: Path
) -> None:
    """AAA is renamed, BBB leaves the list, and CCC shows another company's FIGI."""
    first_day(archive, tmp_path)
    land_list(archive, SECOND, NEWX="Alpha Renamed", CCC="Another Company", DDD="Delta")
    land_mapping(
        archive, SECOND, ("NEWX", "FIGI-A"), ("BBB", "FIGI-B"), ("CCC", "FIGI-N"), ("DDD", "FIGI-D")
    )
    daily_run(tmp_path)
    expected = [
        (1, "NEWX", "Alpha Renamed", "Common Stock", "NYSE", ["sp-500"], True, False),
        (2, "BBB", "", "", "", [], False, False),
        (3, "CCC", "", "", "", [], True, True),
        (4, "DDD", "Delta", "Common Stock", "NYSE", [], True, False),
    ]
    assert securities(clickhouse) == expected

    # A list of a day whose mapping did not land is newer than the register, and waits.
    land_list(archive, THIRD, NEWX="A Later Name", DDD="A Later Name")
    daily_run(tmp_path)
    assert securities(clickhouse) == expected


# The register knows its codes from this moment on, and what is published before it is older.
KNOWN = datetime(2026, 12, 30, 13, tzinfo=UTC)
FETCHED = datetime(2027, 1, 2, 13, tzinfo=UTC)
MARCH, SINCE = "2026-03-10T15:00:00+00:00", "2027-01-04T12:00:00+00:00"


@pytest.fixture
def newsroom(clickhouse: Client) -> Client:
    """AAA is security 1 and BBB is 2, known from `KNOWN`, and both have a bar from early in 2026.
    The one symbol change that was landed names neither."""
    create_tables(clickhouse)
    codes = [("AAA", 1, KNOWN, FOREVER), ("BBB", 2, KNOWN, FOREVER)]
    clickhouse.insert(f"{REFERENCE}.security_codes", codes)
    for code in ("AAA", "BBB"):
        add_bars(clickhouse, date(2026, 1, 5), (code, *[1] * 6), arrived=FETCHED)
    change(clickhouse, "OLDX", "NEWX")
    return clickhouse


def change(client: Client, old: str, new: str) -> None:
    client.insert(
        f"{EODHD_RAW}.symbol_changes",
        [(MONDAY, FETCHED, old, new)],
        column_names=("session", "arrived_at", "old_symbol", "new_symbol"),
    )


def news_built(archive: Path, folder: Path, *captures: tuple[datetime, list[Any]]) -> None:
    """Land each capture of news as one page, load them all, and build the model."""
    for arrived, articles in captures:
        landed(archive, arrived, articles)
    call_command("load", "news")
    build(folder)


def news(client: Client, columns: str = "title, security_ids") -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {MARKET_DATA}.news ORDER BY title"
    return [tuple(row) for row in client.query(query).result_rows]


def test_an_article_is_one_row_with_the_ids_of_those_it_names_and_none_is_left_out(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    both = article("Both", date=SINCE, symbols=["BBB.US", "AAA.US", "BBB.US", "ZZZ.US"])
    elsewhere = article("Elsewhere", date=SINCE, symbols=["AAA.LSE", "AAA"])
    silent = article("Silent", date=SINCE, symbols=[])
    undated = article("Undated", date=None)
    news_built(archive, tmp_path, (FETCHED, [both, elsewhere, silent, undated]))
    assert news(newsroom) == [("Both", [1, 2]), ("Elsewhere", []), ("Silent", [])]
    columns = "published_at, first_captured_at, content, link, symbols, sentiment_polarity"
    assert news(newsroom, columns)[0] == (
        datetime(2027, 1, 4, 12, 0),  # noqa: DTZ001
        FETCHED.replace(tzinfo=None, microsecond=500000),
        "The invented text of Both.",
        "https://example.invalid/Both",
        ["BBB.US", "AAA.US", "BBB.US", "ZZZ.US"],
        Decimal("0.25"),
    )
    assert [
        row[0]
        for row in newsroom.query(
            "SELECT name FROM system.columns"
            f" WHERE database = '{MARKET_DATA}' AND table = 'news' ORDER BY position"
        ).result_rows
    ] == [
        "article_id",
        "published_at",
        "first_captured_at",
        "title",
        "content",
        "link",
        "symbols",
        "security_ids",
        "tags",
        "sentiment_polarity",
        "sentiment_neg",
        "sentiment_neu",
        "sentiment_pos",
    ]


def test_an_article_that_two_captures_hold_is_there_once_as_the_first_had_it(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    link = "https://example.invalid/one"
    first = article("First words", date=SINCE, link=link)
    later = article("Later words", date=SINCE, link=link, symbols=["AAA.US", "BBB.US"])
    # Without a link, the moment, the title and the text say which article it is.
    unlinked = article("Unlinked", date=SINCE, link=None)
    news_built(
        archive,
        tmp_path,
        (FETCHED + timedelta(days=1), [later, unlinked]),
        (FETCHED, [first, unlinked]),
    )
    had = FETCHED.replace(tzinfo=None, microsecond=500000)
    assert news(newsroom, "title, security_ids, first_captured_at") == [
        ("First words", [1], had),
        ("Unlinked", [1], had),
    ]


def test_an_article_naming_a_code_that_changed_hands_goes_to_its_holder_of_that_moment(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    """CCC was 3's until 2 January and is 4's from 3 January, with nobody's day between."""
    gone, taken = datetime(2027, 1, 2, tzinfo=UTC), datetime(2027, 1, 3, tzinfo=UTC)
    codes = [("CCC", 3, KNOWN, gone), ("CCC", 4, taken, FOREVER)]
    newsroom.insert(f"{REFERENCE}.security_codes", codes)
    published = {"Before": "2027-01-01", "Between": "2027-01-02", "After": "2027-01-04"}
    named = [
        article(title, date=f"{day}T12:00:00+00:00", symbols=["CCC.US"])
        for title, day in published.items()
    ]
    news_built(archive, tmp_path, (FETCHED + timedelta(days=5), named))
    assert news(newsroom) == [("After", [4]), ("Before", [3]), ("Between", [])]


def test_an_older_article_needs_a_bar_by_its_day_and_a_code_that_no_change_names(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    """CCC has no bar until June, DDD was the new name of a change, and EEE the old one. The codes
    of FFF changed hands since the register began, so its older article goes to the first holder."""
    codes = [
        (code, number, KNOWN, FOREVER) for number, code in ((3, "CCC"), (4, "DDD"), (5, "EEE"))
    ]
    taken = datetime(2027, 1, 3, tzinfo=UTC)
    codes += [("FFF", 6, KNOWN, taken), ("FFF", 7, taken, FOREVER)]
    newsroom.insert(f"{REFERENCE}.security_codes", codes)
    add_bars(newsroom, date(2026, 6, 1), ("CCC", *[1] * 6), arrived=FETCHED)
    for code in ("DDD", "EEE", "FFF"):
        add_bars(newsroom, date(2026, 1, 5), (code, *[1] * 6), arrived=FETCHED)
    change(newsroom, "OLDD", "DDD")
    change(newsroom, "EEE.US", "NEWE")
    named = [
        article(code, date=MARCH, symbols=[f"{code}.US"])
        for code in ("AAA", "CCC", "DDD", "EEE", "FFF")
    ]
    june = article("CCC in June", date="2026-06-01T15:00:00+00:00", symbols=["CCC.US"])
    news_built(archive, tmp_path, (FETCHED, [*named, june, article("Now", date=SINCE)]))
    assert news(newsroom) == [
        ("AAA", [1]),
        ("CCC", []),
        ("CCC in June", [3]),
        ("DDD", []),
        ("EEE", []),
        ("FFF", [6]),
        ("Now", [1]),
    ]


def test_without_any_symbol_change_no_older_article_is_tied(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    newsroom.command(f"TRUNCATE TABLE {EODHD_RAW}.symbol_changes")
    news_built(
        archive, tmp_path, (FETCHED, [article("Old", date=MARCH), article("New", date=SINCE)])
    )
    assert news(newsroom) == [("New", [1]), ("Old", [])]


def test_a_search_finds_a_word_in_a_title_or_a_text_in_any_case_within_the_days(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    sent = [
        article("A Zebra title", date=SINCE),
        article("In the text", date=SINCE, content="An invented ZEBRA crosses."),
        article("Nothing", date=SINCE),
        article("zebra before", date="2027-01-01T12:00:00+00:00"),
        article("zebra after", date="2027-01-08T00:00:00+00:00"),
    ]
    news_built(archive, tmp_path, (FETCHED + timedelta(days=7), sent))
    found = newsroom.query(
        f"SELECT title FROM {MARKET_DATA}.news"
        " WHERE published_at >= '2027-01-04' AND published_at < '2027-01-08'"
        " AND (title ILIKE '%zebra%' OR content ILIKE '%zebra%') ORDER BY title"
    )
    assert [row[0] for row in found.result_rows] == ["A Zebra title", "In the text"]


def test_the_news_is_sorted_by_moment_of_publication(
    newsroom: Client, archive: Path, tmp_path: Path
) -> None:
    news_built(archive, tmp_path, (FETCHED, [article("One", date=SINCE)]))
    keys = newsroom.query(
        f"SELECT sorting_key FROM system.tables WHERE database = '{MARKET_DATA}' AND name = 'news'"
    )
    assert keys.result_rows == [("published_at, article_id",)]


@pytest.mark.parametrize(
    ("bad", "check"),
    [
        pytest.param("security_ids", "no_article_is_twice", id="twice"),
        pytest.param("[0] AS security_ids", "no_security_id_is_zero", id="no ID"),
        pytest.param("[1, 1] AS security_ids", "no_security_id_is_twice_in_a_row", id="ID twice"),
        # What a null becomes in a column that takes none.
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS published_at", "published_at_is_there", id="published"
        ),
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS first_captured_at",
            "first_captured_at_is_there",
            id="captured",
        ),
    ],
)
def test_the_checks_of_the_news_fail_on_their_bad_row(
    newsroom: Client, archive: Path, tmp_path: Path, bad: str, check: str
) -> None:
    news_built(archive, tmp_path, (FETCHED, [article("One", date=SINCE)]))
    # The model's own query cannot make such a row, so one is put into the table that it made.
    query = f"* REPLACE ({bad})" if " AS " in bad else "*"
    newsroom.command(f"INSERT INTO {MARKET_DATA}.news SELECT {query} FROM {MARKET_DATA}.news")
    run = dbt("test", tmp_path)
    assert run.returncode == 1, run.stdout + run.stderr
    assert check in [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]


# When each capture of the calendar arrives, as `landed_calendar` has it.
MONDAYS, TUESDAYS = (datetime(2027, 1, day, 13) for day in (4, 5))  # noqa: DTZ001
# HAND was security 2 until this moment, between the two captures, and is security 3 from then on.
HANDED = datetime(2027, 1, 5, tzinfo=UTC)
REPORTS = "security_id, period_end, report_date, actual, first_captured_at, report_day_since"


@pytest.fixture
def diary(clickhouse: Client) -> Client:
    """AAA is security 1, a member of the universe, and HAND changes hands."""
    create_tables(clickhouse)
    codes = [
        ("AAA", 1, LONG_AGO, FOREVER),
        ("HAND", 2, LONG_AGO, HANDED),
        ("HAND", 3, HANDED, FOREVER),
    ]
    clickhouse.insert(f"{REFERENCE}.security_codes", codes)
    member = ("sp-500", 1, date(2015, 1, 1), date(2200, 1, 1))
    clickhouse.insert(f"{REFERENCE}.universe_members", [member])
    return clickhouse


def reports_built(
    archive: Path, folder: Path, *captures: tuple[date, list[dict[str, Any]]]
) -> None:
    """Land each day's calendar, load them all, and build the model."""
    for day, rows in captures:
        landed_calendar(archive, day, *rows)
    call_command("load", "earnings-calendar")
    build(folder)


def reports(client: Client, columns: str = REPORTS) -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {MARKET_DATA}.earnings_reports ORDER BY security_id, period_end"
    return [tuple(row) for row in client.query(query).result_rows]


def test_a_report_day_that_moves_says_since_when_it_has_been_the_present_one(
    diary: Client, archive: Path, tmp_path: Path
) -> None:
    september = calendar_row(date="2026-09-30", report_date="2026-11-05")
    reports_built(
        archive,
        tmp_path,
        (MONDAY, [calendar_row(), september]),
        (TUESDAY, [calendar_row(report_date="2027-02-17"), september]),
        (WEDNESDAY, [calendar_row(report_date="2027-02-17", estimate=None)]),
    )
    columns = f"{REPORTS}, estimate, last_captured_at, universes"
    wednesdays = datetime(2027, 1, 6, 13)  # noqa: DTZ001
    assert reports(diary, columns) == [
        # Wednesday's calendar no longer holds the older period, which keeps what it had.
        (1, date(2026, 9, 30), date(2026, 11, 5), None, MONDAYS, MONDAYS, Decimal("1.25"))
        + (TUESDAYS, ["sp-500"]),
        # The newest capture has no estimate, and the older one's is not kept.
        (1, date(2026, 12, 31), date(2027, 2, 17), None, MONDAYS, TUESDAYS, None)
        + (wednesdays, ["sp-500"]),
    ]


def test_an_actual_that_arrives_after_the_report_is_taken_and_moves_no_day(
    diary: Client, archive: Path, tmp_path: Path
) -> None:
    reports_built(
        archive,
        tmp_path,
        (MONDAY, [calendar_row()]),
        (TUESDAY, [calendar_row(actual=1.5, estimate=1.25)]),
    )
    assert reports(diary, f"{REPORTS}, estimate") == [
        (1, date(2026, 12, 31), date(2027, 2, 10), Decimal("1.5"), MONDAYS, MONDAYS)
        + (Decimal("1.25"),)
    ]


def test_a_row_without_estimate_and_time_of_day_is_there_and_a_code_that_is_not_ours_is_not(
    diary: Client, archive: Path, tmp_path: Path
) -> None:
    bare = calendar_row(before_after_market=None, estimate=None)
    others = [calendar_row("ZZZ.US"), calendar_row("AAA.LSE"), calendar_row("AAA")]
    reports_built(archive, tmp_path, (MONDAY, [bare, *others]))
    assert reports(diary, "security_id, before_after_market, estimate, currency") == [
        (1, None, None, "USD")
    ]


def test_a_code_that_changed_hands_goes_to_its_holder_when_the_capture_arrived(
    diary: Client, archive: Path, tmp_path: Path
) -> None:
    theirs = calendar_row("HAND.US", report_date="2027-03-01")
    reports_built(archive, tmp_path, (MONDAY, [calendar_row("HAND.US")]), (TUESDAY, [theirs]))
    assert reports(diary, f"{REPORTS}, universes") == [
        (2, date(2026, 12, 31), date(2027, 2, 10), None, MONDAYS, MONDAYS, []),
        (3, date(2026, 12, 31), date(2027, 3, 1), None, TUESDAYS, TUESDAYS, []),
    ]


def test_a_period_twice_in_one_capture_is_one_row_with_the_one_that_has_an_actual(
    diary: Client, archive: Path, tmp_path: Path
) -> None:
    reports_built(archive, tmp_path, (MONDAY, [calendar_row(), calendar_row(actual=2)]))
    assert reports(diary, "security_id, actual") == [(1, Decimal(2))]


@pytest.mark.parametrize(
    ("bad", "check"),
    [
        pytest.param("security_id", "one_row_for_each_security_and_period", id="twice"),
        pytest.param("0 AS security_id", "report_security_id_is_there", id="no ID"),
        pytest.param(
            "toDate('1970-01-01') AS report_date", "no_report_day_is_before_1970", id="day"
        ),
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS first_captured_at",
            "report_first_captured_at_is_there",
            id="first",
        ),
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS report_day_since",
            "report_day_since_is_there",
            id="since",
        ),
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS last_captured_at",
            "last_captured_at_is_there",
            id="last",
        ),
    ],
)
def test_the_checks_of_the_reports_fail_on_their_bad_row(
    diary: Client, archive: Path, tmp_path: Path, bad: str, check: str
) -> None:
    reports_built(archive, tmp_path, (MONDAY, [calendar_row()]))
    # The model's own query cannot make such a row, so one is put into the table that it made.
    table = f"{MARKET_DATA}.earnings_reports"
    query = f"* REPLACE ({bad})" if " AS " in bad else "*"
    diary.command(f"INSERT INTO {table} SELECT {query} FROM {table}")
    run = dbt("test", tmp_path)
    assert run.returncode == 1, run.stdout + run.stderr
    assert check in [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]


RELEASES = "release_id, actual, first_captured_at, has_actual_since, actual_since, last_captured_at"
# When each capture of the releases arrives: half a second after it was asked for, as
# `landed_releases` has it.
ARRIVALS = [datetime(2027, 1, day, 13, 0, 0, 500000) for day in (4, 5, 6)]  # noqa: DTZ001


def releases_built(
    client: Client, archive: Path, folder: Path, *captures: tuple[date, list[Any]]
) -> None:
    """Land each day's releases as one page, load them all, and build the model."""
    create_tables(client)
    for day, rows in captures:
        landed_releases(archive, day, rows)
    call_command("load", "economic-events")
    build(folder)


def releases(client: Client, columns: str = RELEASES) -> list[tuple[Any, ...]]:
    query = f"SELECT {columns} FROM {MARKET_DATA}.economic_releases ORDER BY release_id"
    return [tuple(row) for row in client.query(query).result_rows]


def test_a_release_that_gets_its_actual_later_says_since_when_it_has_had_it(
    clickhouse: Client, archive: Path, tmp_path: Path
) -> None:
    first = [release(), release("invented-2")]
    came = [release(actual=3), release("invented-2")]
    corrected = [release(actual=3.5)]
    releases_built(
        clickhouse,
        archive,
        tmp_path,
        (MONDAY, first),
        (TUESDAY, came),
        (WEDNESDAY, corrected),
    )
    monday, tuesday, wednesday = ARRIVALS
    assert releases(clickhouse) == [
        # Had an actual from Tuesday on, and the present one from Wednesday.
        ("invented-1", Decimal("3.5"), monday, tuesday, wednesday, wednesday),
        # Wednesday's capture no longer holds it, which keeps what it had.
        ("invented-2", None, monday, None, None, tuesday),
    ]


def test_a_revised_previous_figure_is_the_newest_captures(
    clickhouse: Client, archive: Path, tmp_path: Path
) -> None:
    revised = release(previous=2.5, previous_revised_from=2, actual=4)
    releases_built(
        clickhouse,
        archive,
        tmp_path,
        (MONDAY, [release(actual=4)]),
        (TUESDAY, [revised]),
    )
    monday = ARRIVALS[0]
    columns = "previous, previous_revised_from, has_actual_since, actual_since"
    assert releases(clickhouse, columns) == [(Decimal("2.5"), Decimal(2), monday, monday)]


def test_a_row_without_estimate_has_its_row_with_whole_numbers_and_others_exact(
    clickhouse: Client, archive: Path, tmp_path: Path
) -> None:
    # Written into the text itself, because a float of Python's would lose its last digits.
    exact = json.dumps(release(estimate=None, previous=7, actual="HERE", importance=None)).replace(
        '"HERE"', "0.123456789012345678"
    )
    undated = release("invented-2", date=None)
    releases_built(clickhouse, archive, tmp_path, (MONDAY, [exact, undated]))
    columns = "name, estimate, previous, actual, release_at"
    assert releases(clickhouse, columns) == [
        (
            "Invented Index",
            None,
            Decimal(7),
            Decimal("0.123456789012345678"),
            # Written as 13:30 without a zone, and taken as UTC.
            datetime(2027, 1, 13, 13, 30),  # noqa: DTZ001
        ),
        # Without a day and a time it is still a release.
        ("Invented Index", Decimal("1.5"), Decimal(2), None, None),
    ]


def test_a_release_twice_in_one_capture_is_one_row_with_the_one_updated_last(
    clickhouse: Client, archive: Path, tmp_path: Path
) -> None:
    older, newer = release(actual=1, updated_at=1), release(actual=2, updated_at=2)
    releases_built(clickhouse, archive, tmp_path, (MONDAY, [newer, older]))
    assert releases(clickhouse, "actual") == [(Decimal(2),)]


@pytest.mark.parametrize(
    ("bad", "check"),
    [
        pytest.param("release_id", "one_row_for_each_release", id="twice"),
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS first_captured_at",
            "release_first_captured_at_is_there",
            id="first",
        ),
        pytest.param(
            "toDateTime64(0, 6, 'UTC') AS last_captured_at",
            "release_last_captured_at_is_there",
            id="last",
        ),
        pytest.param(
            "NULL AS has_actual_since", "has_actual_since_is_there_with_an_actual", id="had"
        ),
        pytest.param("NULL AS actual_since", "actual_since_is_there_with_an_actual", id="since"),
    ],
)
def test_the_checks_of_the_releases_fail_on_their_bad_row(
    clickhouse: Client, archive: Path, tmp_path: Path, bad: str, check: str
) -> None:
    releases_built(clickhouse, archive, tmp_path, (MONDAY, [release(actual=1)]))
    # The model's own query cannot make such a row, so one is put into the table that it made.
    table = f"{MARKET_DATA}.economic_releases"
    query = f"* REPLACE ({bad})" if " AS " in bad else "*"
    clickhouse.command(f"INSERT INTO {table} SELECT {query} FROM {table}")
    run = dbt("test", tmp_path)
    assert run.returncode == 1, run.stdout + run.stderr
    assert check in [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]


# Good, and as odd as good rows are: a zero volume, or one with decimals, and no adjusted close.
GOOD = {"open": 3, "high": 4, "low": 2, "close": 3, "adjusted_close": None, "volume": 0}


@pytest.mark.parametrize(
    ("bad", "check"),
    [
        pytest.param({"high": 1}, "high_is_not_below_low", id="high below low"),
        pytest.param({"open": 5}, "high_is_not_below_open", id="high below open"),
        pytest.param({"close": 5}, "high_is_not_below_close", id="high below close"),
        pytest.param({"open": 1}, "low_is_not_above_open", id="low above open"),
        pytest.param({"close": 1}, "low_is_not_above_close", id="low above close"),
        pytest.param({"volume": -1}, "volume_is_not_negative", id="negative volume"),
    ],
)
def test_a_bad_number_fails_the_build_by_the_name_of_its_check(
    store: Client, tmp_path: Path, bad: dict[str, int | None], check: str
) -> None:
    add_bars(store, MONDAY, ("AAA", *GOOD.values()), ("BBB", *{**GOOD, **bad}.values()))
    assert check in failed_checks(tmp_path)


def add_split(
    client: Client, day: date, ratio: str | None, *, code: str = "AAA", arrived: datetime = NEWER
) -> None:
    client.insert(
        f"{EODHD_RAW}.splits",
        [(day, arrived, code, "US", day, ratio)],
        column_names=("session", "arrived_at", "code", "exchange", "date", "split"),
    )


def add_dividend(
    client: Client,
    day: date,
    paid: str | None,
    *,
    adjusted: str = "0.01",
    code: str = "AAA",
    arrived: datetime = NEWER,
) -> None:
    """`adjusted` is the amount that the provider has adjusted for later splits."""
    amounts = [None if amount is None else Decimal(amount) for amount in (adjusted, paid)]
    client.insert(
        f"{EODHD_RAW}.dividends",
        [(day, arrived, code, "US", day, amounts[0], "USD", amounts[1])],
        column_names=(
            *("session", "arrived_at", "code", "exchange", "date"),
            *("dividend", "currency", "unadjustedValue"),
        ),
    )


def closes(client: Client, *by_day: tuple[date, int], code: str = "AAA") -> None:
    """Each day's close, fetched the next morning. The provider's adjusted one is another number."""
    for day, close in by_day:
        add_bars(client, day, (code, close, close, close, close, close + 1, 0))


ADJUSTED = "date, adjusted_close, adjusted_from, events_since"


def test_a_split_and_a_dividend_change_the_prices_before_them_and_no_other(
    store: Client, tmp_path: Path
) -> None:
    """The split is between Monday and Tuesday, and the dividend between Tuesday and Wednesday."""
    closes(store, (MONDAY, 200), (TUESDAY, 100), (WEDNESDAY, 99))
    closes(store, (MONDAY, 200), (TUESDAY, 100), (WEDNESDAY, 99), code="BBB")
    add_split(store, TUESDAY, "2.000000/1.000000")
    add_dividend(store, WEDNESDAY, "1")
    build(tmp_path)
    assert prices(store, ADJUSTED) == [
        (MONDAY, 99, "close", 2),
        (TUESDAY, 99, "close", 1),
        (WEDNESDAY, 99, "close", 0),
        (MONDAY, 200, "close", 0),
        (TUESDAY, 100, "close", 0),
        (WEDNESDAY, 99, "close", 0),
    ]
    assert prices(store, "provider_adjusted_close")[0] == (201,)


def test_each_event_counts_once_and_a_dividend_as_it_was_paid(
    store: Client, tmp_path: Path
) -> None:
    """Both were captured again after the split, when the provider had adjusted the dividend."""
    closes(store, (MONDAY, 100), (TUESDAY, 100), (WEDNESDAY, 50))
    for arrived, adjusted in ((NEWER, "10"), (NEWER + timedelta(days=1), "5")):
        add_dividend(store, TUESDAY, "10", adjusted=adjusted, arrived=arrived)
        add_split(store, WEDNESDAY, "2.000000/1.000000", arrived=arrived)
    build(tmp_path)
    assert prices(store, ADJUSTED) == [
        (MONDAY, 45, "close", 2),
        (TUESDAY, 50, "close", 1),
        (WEDNESDAY, 50, "close", 0),
    ]


def test_a_factor_that_has_no_end_is_cut_far_behind_the_last_place(
    store: Client, tmp_path: Path
) -> None:
    closes(store, (MONDAY, 3), (TUESDAY, 3))
    add_split(store, TUESDAY, "3.000000/1.000000")
    closes(store, (MONDAY, 7), (TUESDAY, 7), code="BBB")
    add_dividend(store, TUESDAY, "1", code="BBB")
    closes(store, (WEDNESDAY, 7), code="BBB")
    add_split(store, WEDNESDAY, "3.000000/1.000000", code="BBB")
    build(tmp_path)
    found = [row[0] for row in prices(store, "adjusted_close")]
    assert found == [1, 3, 2, Decimal("2.333333333333333333"), 7]


# Long before the day on which it was fetched, whose close in New York is at 21:00 UTC.
HISTORY = date(2026, 3, 10)
MORNING, EVENING = (datetime(2027, 1, 5, hour, tzinfo=UTC) for hour in (13, 22))


@pytest.mark.parametrize("arrived", [MORNING, EVENING])
def test_an_event_from_before_history_was_fetched_goes_by_the_hour_until_it_is_settled(
    store: Client, tmp_path: Path, arrived: datetime
) -> None:
    """The dividend on Tuesday is in doubt, and the split on Wednesday is surely not in the
    provider's value."""
    add_bars(store, HISTORY, ("AAA", 90, 90, 90, 90, 80, 0), arrived=arrived)
    closes(store, (MONDAY, 100), (TUESDAY, 100), (WEDNESDAY, 50))
    add_dividend(store, TUESDAY, "10")
    add_split(store, WEDNESDAY, "2.000000/1.000000")
    build(tmp_path)
    missing, held = (HISTORY, 36, 2), (HISTORY, 40, 1)
    columns = "date, adjusted_close, events_since, adjusted_from"
    expected = missing if arrived == MORNING else held
    assert prices(store, columns)[0] == (*expected, "provider_in_doubt")

    # The newer of two answers counts, whichever way the hour had it.
    settled = held if arrived == MORNING else missing
    since = arrived if settled == held else arrived + timedelta(microseconds=1)
    other = arrived + timedelta(microseconds=1) if settled == held else arrived
    answers = [(1, TUESDAY, other, MORNING), (1, TUESDAY, since, NEWER)]
    store.insert(f"{REFERENCE}.provider_adjustments", answers)
    build(tmp_path)
    assert prices(store, columns)[0] == (*settled, "provider")


def test_an_older_event_can_be_missing_while_a_newer_one_is_held(
    store: Client, tmp_path: Path
) -> None:
    """Both are of days before the fetch, and in doubt until each has an answer."""
    thursday, friday = date(2027, 1, 7), datetime(2027, 1, 8, 13, tzinfo=UTC)
    add_bars(store, HISTORY, ("AAA", 90, 90, 90, 90, 80, 0), arrived=friday)
    closes(store, (MONDAY, 100), (TUESDAY, 90), (WEDNESDAY, 90), (thursday, 45))
    add_dividend(store, TUESDAY, "10")
    add_split(store, thursday, "2.000000/1.000000")
    build(tmp_path)
    columns = "date, adjusted_close, events_since, adjusted_from"
    assert prices(store, columns)[0] == (HISTORY, 80, 0, "provider_in_doubt")
    later = friday + timedelta(microseconds=1)
    for day, since, source in (
        (TUESDAY, later, "provider_in_doubt"),
        (thursday, friday, "provider"),
    ):
        answer = (1, day, since, NEWER)
        store.insert(f"{REFERENCE}.provider_adjustments", [answer])
        build(tmp_path)
        assert prices(store, columns)[0] == (HISTORY, 72, 1, source)
    recent = prices(store, "arrayMap(one -> (one.1, one.2, one.3), recent_events)")
    assert recent[0][0] == [(thursday, Decimal("0.5"), True), (TUESDAY, Decimal("0.9"), False)]
    assert [row[0] for row in recent[1:]] == [[]] * 4


def test_a_day_fetched_again_much_later_still_starts_from_its_own_close(
    store: Client, tmp_path: Path
) -> None:
    """And one that was first fetched more than a week after it starts from the provider's value."""
    later = datetime(2027, 3, 1, 13, tzinfo=UTC)
    closes(store, (MONDAY, 100), (TUESDAY, 50))
    add_split(store, TUESDAY, "2.000000/1.000000")
    add_bars(store, MONDAY, ("AAA", 100, 100, 100, 100, 51, 0), arrived=later)
    for day, arrives in ((date(2027, 1, 20), 27), (date(2027, 1, 21), 29)):
        late = datetime(2027, 1, arrives, 13, tzinfo=UTC)
        add_bars(store, day, ("AAA", 50, 50, 50, 50, 49, 0), arrived=late)
    build(tmp_path)
    assert [row[1:3] for row in prices(store, ADJUSTED)] == [
        (50, "close"),
        (50, "close"),
        (50, "close"),
        (49, "provider"),
    ]


@pytest.mark.parametrize(
    ("split", "paid", "said"),
    [
        pytest.param(None, "1", "split without a ratio", id="no ratio"),
        pytest.param("0.000000/1.000000", "1", "split 0.000000/1.000000", id="zero"),
        pytest.param("two for one", "1", "split two for one", id="no numbers"),
        pytest.param("2.000000/1.000000", None, "dividend without an amount USD", id="no amount"),
    ],
)
def test_an_event_that_cannot_be_used_fails_the_build_and_is_named(
    store: Client, tmp_path: Path, split: str | None, paid: str | None, said: str
) -> None:
    closes(store, (MONDAY, 100), (TUESDAY, 100), (WEDNESDAY, 100))
    add_split(store, TUESDAY, split)
    add_dividend(store, WEDNESDAY, paid)
    run = dbt("build", tmp_path)
    assert run.returncode == 1
    day = TUESDAY if "split" in said else WEDNESDAY
    assert f"security 1 on {day}: {said}" in run.stdout
    assert "every_split_and_dividend_that_a_price_needs_can_be_used" in run.stdout


def test_an_odd_event_that_no_price_needs_fails_nothing(store: Client, tmp_path: Path) -> None:
    """One is of a security that is no member, and one is older than all that was fetched."""
    closes(store, (MONDAY, 100), (TUESDAY, 100))
    add_split(store, TUESDAY, None, code="FUND")
    add_dividend(store, HISTORY, None)
    build(tmp_path)


@pytest.mark.parametrize(
    ("bad", "check"),
    [
        pytest.param("0", "adjusted_close_is_there_and_above_zero", id="zero"),
        pytest.param("NULL", "adjusted_close_is_there_and_above_zero", id="missing"),
        pytest.param("close + 1", "adjusted_close_without_an_event_is_its_base", id="not its base"),
    ],
)
def test_the_checks_of_the_adjusted_close_fail_on_their_bad_row(
    store: Client, tmp_path: Path, bad: str, check: str
) -> None:
    closes(store, (MONDAY, 100))
    build(tmp_path)
    table = f"{MARKET_DATA}.daily_prices"
    query = f"* REPLACE ({bad} AS adjusted_close, toDate('2027-01-05') AS date)"
    store.command(f"INSERT INTO {table} SELECT {query} FROM {table}")
    run = dbt("test", tmp_path)
    assert run.returncode == 1, run.stdout + run.stderr
    assert check in [line.split()[2] for line in run.stdout.splitlines() if "Failed test" in line]


@pytest.mark.parametrize("name", ["open", "high", "low", "close"])
def test_a_price_that_is_missing_zero_or_negative_fails_the_build(
    store: Client, tmp_path: Path, name: str
) -> None:
    for session, value in ((MONDAY, None), (TUESDAY, 0), (WEDNESDAY, -1)):
        add_bars(store, session, ("AAA", *{**GOOD, name: value}.values()))
    run = dbt("build", tmp_path)
    assert run.returncode == 1
    assert f"(3 failed row(s)): {name}_is_there_and_above_zero" in run.stdout


@pytest.mark.parametrize("universes", [["sp-500"], ["sp-500", "benchmarks"]])
def test_a_row_twice_in_one_capture_fails_the_build(
    store: Client, tmp_path: Path, universes: list[str]
) -> None:
    for universe in universes[1:]:
        member = (universe, 1, date(1993, 1, 29), date(2200, 1, 1))
        store.insert(f"{REFERENCE}.universe_members", [member])
    add_bars(store, MONDAY, ("AAA", *GOOD.values()), ("AAA", *GOOD.values()))
    assert failed_checks(tmp_path) == ["one_row_for_each_security_and_day"]


def test_a_row_without_a_security_fails_the_build(store: Client, tmp_path: Path) -> None:
    store.insert(f"{REFERENCE}.security_codes", [("LOST", 0, LONG_AGO, FOREVER)])
    member = ("sp-500", 0, date(1957, 3, 4), date(2200, 1, 1))
    store.insert(f"{REFERENCE}.universe_members", [member])
    add_bars(store, MONDAY, ("LOST", *GOOD.values()))
    assert failed_checks(tmp_path) == ["security_id_is_there"]


def reported_build(
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    settings: Settings,
    model: str = "daily_prices",
    project: Path = PROJECT,
) -> int:
    """Run `dbt/reported_build.py` as a model's DAG does in dbt's image, but in this process, so
    that what it sends to Logfire is kept."""
    subprocess.run(["uv", "sync", "--quiet", "--locked", "--project", PROJECT], check=True)
    monkeypatch.chdir(project)
    monkeypatch.setenv("PATH", f"{PROJECT}/.venv/bin:{os.environ['PATH']}")
    monkeypatch.setenv("POROS_CLICKHOUSE_URL", address(settings.CLICKHOUSE))
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    monkeypatch.setenv("DBT_TARGET_PATH", str(folder / "target"))
    monkeypatch.setenv("DBT_LOG_PATH", str(folder / "logs"))
    monkeypatch.setenv("LOGFIRE_TOKEN", settings.LOGFIRE_TOKEN)
    monkeypatch.setenv("LOGFIRE_ENVIRONMENT", settings.LOGFIRE_ENVIRONMENT)
    spec = importlib.util.spec_from_file_location("reported_build", PROJECT / "reported_build.py")
    assert spec
    assert spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    ended: int = script.main(model, f"market_data.{model}")
    return ended


@pytest.fixture
def report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, settings: Settings
) -> Callable[..., int]:
    settings.LOGFIRE_TOKEN = "invented-token"
    return lambda *model: reported_build(monkeypatch, tmp_path, settings, *model)


def record(sent: Logfire) -> dict[str, Any]:
    [found] = sent.records()
    assert found.pop("seconds") > 0
    return {key: value for key, value in found.items() if not key.startswith(("logfire.", "code."))}


@pytest.mark.usefixtures("store")
def test_a_build_without_any_member_ends_well_and_sends_one_record(
    report: Callable[[], int], sent: Logfire, clickhouse: Client
) -> None:
    add_bars(clickhouse, MONDAY, ("AAA", *[1] * 6))
    for table in ("security_codes", "universe_members"):  # As while no security is admitted.
        clickhouse.command(f"TRUNCATE TABLE {REFERENCE}.{table}")
    assert report() == 0
    assert record(sent) == {
        "name": "build run",
        "environment": "dev",
        "job": "market_data.daily_prices",
        "model": "daily_prices",
        "models": 7,
        "good": {"model": 1, "test": 15},
        "result": "ok",
    }
    assert clickhouse.command(f"SELECT count() FROM {MARKET_DATA}.daily_prices") == 0


def test_a_failed_test_of_dbts_fails_the_build_and_the_record_names_it(
    report: Callable[[], int], sent: Logfire, store: Client
) -> None:
    add_bars(store, MONDAY, ("AAA", *[1] * 6), ("AAA", *[1] * 6))
    assert report() == 1
    found = record(sent)
    assert (found["result"], found["good"]) == ("failed", {"model": 1, "test": 14})
    assert found["error"] == "dbt build ended with 1: one_row_for_each_security_and_day (fail)"


@pytest.mark.usefixtures("store")
def test_a_model_that_dbt_does_not_know_fails_the_build(
    report: Callable[..., int], sent: Logfire
) -> None:
    assert report("renamed_since") == 1  # dbt itself ends with 0.
    found = record(sent)
    assert (found["model"], found["result"]) == ("renamed_since", "failed")
    assert found["error"] == "dbt built no model of this name"


@pytest.mark.usefixtures("store")
def test_a_refused_login_is_reported_without_the_password_or_an_address(
    report: Callable[[], int],
    sent: Logfire,
    settings: Settings,
    capfd: pytest.CaptureFixture[str],
) -> None:
    password = "invented-password-0123"
    settings.CLICKHOUSE = {**settings.CLICKHOUSE, "password": password}
    assert report() == 1
    assert "daily_prices" in record(sent)["error"]
    printed = capfd.readouterr()
    everything = f"{printed.out}{printed.err}{b''.join(sent.bodies())!r}"
    for secret in (password, settings.CLICKHOUSE["host"], "http://"):
        assert secret not in everything


# What dbt-oss 2.0.15 said of a query that ran into `max_execution_time`, and of a wrong value.
CUT_OFF = (
    "Database Error in model slow (../tmp/target/run/poros/models/slow.sql)\n  External error: bad"
    " response: Code: 159. DB::Exception: Timeout exceeded: elapsed 2001.041 ms, maximum: 2000.000"
    " ms. (TIMEOUT_EXCEEDED)\n  (in run/poros/models/slow.sql)"
)
WRONG_VALUE = (
    "Database Error in model wrong (../tmp/target/run/poros/models/wrong.sql)\n  External error:"
    " bad response: Code: 6. DB::Exception: Cannot parse string 'a row' as UInt8."
    " (CANNOT_PARSE_TEXT)"
)


def test_a_query_that_clickhouse_ended_is_reported_with_its_code_and_dbt_never_gets_the_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, report: Callable[[], int], sent: Logfire
) -> None:
    results = [
        {"unique_id": f"model.poros.{name}", "status": status, "message": message}
        for name, status, message in (
            ("slow", "error", CUT_OFF),
            ("wrong", "error", WRONG_VALUE),
            ("after_slow", "skipped", None),
        )
    ]
    seen = tmp_path / "seen"
    run = subprocess.run

    def stand_in(command: list[Any], **options: Any) -> subprocess.CompletedProcess[Any]:
        if command[0] != "dbt":
            return run(command, **options)  # noqa: PLW1510
        (tmp_path / "target").mkdir()
        (tmp_path / "target" / "run_results.json").write_text(json.dumps({"results": results}))
        return run(["sh", "-c", f"env > '{seen}'; exit 1"], **options)  # noqa: PLW1510

    monkeypatch.setattr(subprocess, "run", stand_in)
    assert report() == 1
    assert record(sent)["error"] == (
        "dbt build ended with 1: slow (error, ClickHouse's code 159 TIMEOUT_EXCEEDED),"
        " wrong (error, ClickHouse's code 6 CANNOT_PARSE_TEXT)"
    )
    assert b"a row" not in b"".join(sent.bodies())
    assert "POROS_CLICKHOUSE_URL=" in seen.read_text()
    assert "invented-token" not in seen.read_text()

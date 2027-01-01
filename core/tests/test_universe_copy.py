"""`poros universe copy`, and the queries in `references/spine.md` over invented bronze rows."""

import io
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.httpclient import HttpClient
from django.core.management import CommandError, call_command
from django.db import connection, connections
from pytest_django.fixtures import Settings

from poros.warehouse.identity.models import Security
from poros.warehouse.identity.register import (
    admit,
    close_code,
    close_flag,
    give_figi,
    open_code,
    resolve,
)
from poros.warehouse.raw.tables import create_tables
from poros.warehouse.universe import copying
from poros.warehouse.universe.models import Member, Sector, Universe
from tests.conftest import EODHD_RAW, REFERENCE, Logfire
from tests.test_identity import HOUR, day, see

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("archive")]

SPINE = Path(__file__).parents[2] / "references" / "spine.md"
MEMBERS, SECTORS = (
    query.replace("eodhd_raw.", f"{EODHD_RAW}.").replace("reference.", f"{REFERENCE}.")
    for query in re.findall(r"```sql\n(.+?)```", SPINE.read_text(), re.DOTALL)
)
TABLES = ("securities", "security_codes", "universe_members", "security_sectors")
PASSWORD = "invented-password-0123"
LONG_AGO = date(2015, 6, 1)


def copy() -> str:
    output = io.StringIO()
    call_command("universe", "copy", stdout=output)
    return output.getvalue()


def add_bars(client: Client, *bars: tuple[str, date, datetime]) -> None:
    """Each is a code, the row's date and its arrival. The session is another day than the date."""
    create_tables(client)
    client.insert(
        f"{EODHD_RAW}.daily_prices",
        [(date(2026, 3, 1), arrived, code, "US", on) for code, on, arrived in bars],
        column_names=("session", "arrived_at", "code", "exchange_short_name", "date"),
    )


def table(client: Client, name: str) -> list[tuple[Any, ...]]:
    return sorted(
        tuple(row) for row in client.query(f"SELECT * FROM {REFERENCE}.{name}").result_rows
    )


def everything(client: Client) -> dict[str, list[tuple[Any, ...]]]:
    return {name: table(client, name) for name in TABLES}


def join(universe: str, security_id: int, since: date, until: date | None = None) -> None:
    Universe.objects.get_or_create(name=universe, first_day=LONG_AGO, last_day=LONG_AGO)
    now = datetime.now(UTC)
    Member.objects.create(
        universe_id=universe,
        security_id=security_id,
        since=since,
        until=until,
        written_at=now,
        until_written_at=now if until else None,
    )


def renamed() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(3), ("NEWX", "FIGI-A"), ("AAA", None))


def swapped() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    admit("NEWX", figi="FIGI-B", cik=None, at=day(1))
    see(day(3), ("AAA", "FIGI-B"), ("NEWX", "FIGI-A"))


def taken_by_another() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(3), ("AAA", "FIGI-B"), ("NEWX", "FIGI-A"))
    admit("AAA", figi="FIGI-B", cik=None, at=day(3))


def flag_stands() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    see(day(3), ("AAA", "FIGI-B"))


def flag_ended_by_itself() -> None:
    flag_stands()
    see(day(4), ("AAA", "FIGI-B"), ("NEWX", "FIGI-A"))


def two_flags_ended() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    for at, figi in ((day(2), None), (day(3), "FIGI-A"), (day(4), None), (day(5), "FIGI-A")):
        see(at, ("AAA", figi))


def flag_closed_as_fine() -> None:
    flag_stands()
    copy()  # Before a person has closed it, so that the next copy has to give the moments back.
    close_flag(1, reason="looked at")


def flag_closed_with_a_new_figi() -> None:
    flag_stands()
    copy()
    give_figi(1, "FIGI-B", at=day(3), reason="reorganised", flags=[1])


def flag_closed_with_the_code() -> None:
    flag_ended_by_itself()
    copy()
    close_code(1, "AAA", at=day(3), reason="reused", flags=[1])


def held_from_an_earlier_moment() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(4), since=day(2), reason="seen since then")


def moved_by_a_person_and_taken_back() -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(2))
    close_code(1, "AAA", at=day(2), reason="wrong code", flags=[])
    open_code(1, "NEWX", at=day(2), reason="the right one", flags=[])


# The securities that AAA and NEWX mean in captures of the days 1 to 5, worked out by hand.
@pytest.mark.usefixtures("clickhouse")
@pytest.mark.parametrize(
    ("live", "aaa", "newx"),
    [
        (renamed, [1, 1, None, None, None], [None, None, 1, 1, 1]),
        (swapped, [1, 1, 2, 2, 2], [2, 2, 1, 1, 1]),
        (taken_by_another, [1, 1, 2, 2, 2], [None, None, 1, 1, 1]),
        (flag_stands, [1, 1, None, None, None], [None] * 5),
        (flag_ended_by_itself, [1, 1, None, None, None], [None, None, None, 1, 1]),
        (two_flags_ended, [1, None, 1, None, 1], [None] * 5),
        (flag_closed_as_fine, [1] * 5, [None] * 5),
        (flag_closed_with_a_new_figi, [1] * 5, [None] * 5),
        (flag_closed_with_the_code, [1, 1, None, None, None], [None, None, None, 1, 1]),
        (held_from_an_earlier_moment, [None, 1, 1, 1, 1], [None] * 5),
        (moved_by_a_person_and_taken_back, [None] * 5, [None, 1, 1, 1, 1]),
    ],
)
def test_a_bronze_row_belongs_to_the_security_that_resolve_gives(
    clickhouse: Client,
    live: Callable[[], None],
    aaa: list[int | None],
    newx: list[int | None],
) -> None:
    # At each moment of a change, and an hour before it. A date of its own tells each row apart.
    moments = [at for number in range(1, 6) for at in (day(number) - HOUR, day(number))]
    asked = [(code, at) for code in ("AAA", "NEWX") for at in moments]
    dates = {key: date(2010, 1, number) for number, key in enumerate(asked, start=1)}
    add_bars(clickhouse, *((code, dates[code, at], at) for code, at in asked))
    live()
    for security_id in Security.objects.values_list("id", flat=True):
        join("sp-500", security_id, date(1957, 3, 4))
    copy()

    found = clickhouse.query(MEMBERS).result_rows
    assert len(found) == len({row[0] for row in found})  # No row is there twice.
    answers = {row[0]: row[1] for row in found}
    in_clickhouse = {key: answers.get(on) for key, on in dates.items()}
    assert [in_clickhouse["AAA", day(number)] for number in range(1, 6)] == aaa
    assert [in_clickhouse["NEWX", day(number)] for number in range(1, 6)] == newx
    assert in_clickhouse == {(code, at): resolve(code, at) for code, at in asked}


def three_securities() -> None:
    """1 has left one universe and is in another, 2 is a member still, and 3 is in none."""
    for code in ("AAA", "BBB", "FUND"):
        admit(code, figi=f"FIGI-{code}", cik=f"CIK-{code}", at=day(1))
    join("sp-500", 1, date(1957, 3, 4), date(2026, 2, 10))
    join("tens", 1, date(2026, 2, 9))
    join("sp-500", 2, date(2026, 2, 10))
    join("sp-500", 3, date(2026, 2, 1), date(2026, 2, 1))  # Taken back.
    for sector, since in (("Energy", date(2026, 2, 9)), ("Utilities", date(2026, 2, 11))):
        now = datetime.now(UTC)
        Sector.objects.create(security_id=1, sector=sector, since=since, written_at=now)


DAYS = [date(2026, 2, 9), date(2026, 2, 10), date(2026, 2, 11)]


def test_a_member_is_in_its_universe_for_its_own_days_and_the_benchmark_in_none(
    clickhouse: Client,
) -> None:
    three_securities()
    bars = [(code, on, day(2)) for code in ("AAA", "BBB", "FUND") for on in DAYS]
    add_bars(clickhouse, *bars)
    copy()

    def members(universe: str) -> list[tuple[date, int]]:
        found = clickhouse.query(MEMBERS.replace("sp-500", universe)).result_rows
        return sorted((row[0], row[1]) for row in found)

    assert members("sp-500") == [(DAYS[0], 1), (DAYS[1], 2), (DAYS[2], 2)]
    assert members("tens") == [(DAYS[0], 1), (DAYS[1], 1), (DAYS[2], 1)]
    resolved = clickhouse.query(
        MEMBERS[: MEMBERS.index(f"JOIN {REFERENCE}.universe_members")]
    ).result_rows
    assert sorted(row[1] for row in resolved) == [1, 1, 1, 2, 2, 2, 3, 3, 3]
    # A day before 1970, which a Date cannot hold, is as it was in Postgres.
    assert table(clickhouse, "universe_members")[0][2] == date(1957, 3, 4)


def test_the_sector_is_that_of_the_day_and_empty_before_the_first(clickhouse: Client) -> None:
    three_securities()
    add_bars(clickhouse, *(("AAA", on, day(2)) for on in (date(2026, 2, 8), *DAYS)))
    copy()
    found = {row[0]: row[2] for row in clickhouse.query(SECTORS).result_rows}
    assert found == {
        date(2026, 2, 8): "",
        date(2026, 2, 9): "Energy",
        date(2026, 2, 10): "Energy",
        date(2026, 2, 11): "Utilities",
    }


def test_with_nothing_admitted_the_tables_are_there_and_empty(clickhouse: Client) -> None:
    assert copy() == (
        "securities: 0 rows\nsecurity_codes: 0 rows\n"
        "universe_members: 0 rows\nsecurity_sectors: 0 rows\n"
    )
    assert everything(clickhouse) == dict.fromkeys(TABLES, [])


def test_a_copy_with_nothing_new_leaves_the_same_and_nothing_beside(clickhouse: Client) -> None:
    three_securities()
    copy()
    before = everything(clickhouse)
    assert [len(rows) for rows in before.values()] == [3, 3, 3, 2]
    copy()
    assert everything(clickhouse) == before
    tables = {row[0] for row in clickhouse.query(f"SHOW TABLES FROM {REFERENCE}").result_rows}
    # The last one is no copy, and is only made here.
    assert tables == {*TABLES, "provider_adjustments"}


def test_a_table_is_emptied_when_the_only_security_falls_in_doubt(clickhouse: Client) -> None:
    admit("AAA", figi="FIGI-A", cik=None, at=day(1))
    copy()
    assert len(table(clickhouse, "security_codes")) == 1
    see(day(1), ("NEWX", "FIGI-A"))
    copy()
    assert table(clickhouse, "security_codes") == []


def test_a_copy_that_is_stopped_leaves_the_tables_as_they_were_and_the_next_goes_through(
    clickhouse: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    three_securities()
    copy()
    before = everything(clickhouse)
    see(day(3), ("NEWX", "FIGI-AAA"), ("BBB", "FIGI-BBB"), ("FUND", "FIGI-FUND"))
    join("tens", 2, date(2026, 2, 9))
    insert = HttpClient.insert

    def stopped(client: HttpClient, name: str, *arguments: Any, **options: Any) -> Any:
        if "security_sectors_new" in name:  # The last of the four.
            raise KeyboardInterrupt
        return insert(client, name, *arguments, **options)

    with monkeypatch.context() as patch:
        patch.setattr(HttpClient, "insert", stopped)
        with pytest.raises(KeyboardInterrupt):
            copy()
    assert everything(clickhouse) == before
    copy()
    assert [len(rows) for rows in everything(clickhouse).values()] == [3, 4, 4, 2]


def test_a_second_copy_at_the_same_time_is_refused(clickhouse: Client) -> None:
    three_securities()
    values = connection.settings_dict
    with psycopg.connect(
        host=values["HOST"],
        port=values["PORT"],
        user=values["USER"],
        password=values["PASSWORD"],
        dbname=values["NAME"],
    ) as other:
        other.execute("SELECT pg_advisory_xact_lock(%s)", [copying._LOCK])
        with pytest.raises(CommandError, match="another copy is running"):
            copy()
    assert clickhouse.command(f"EXISTS DATABASE {REFERENCE}") == 0


def test_the_record_has_the_rows_of_each_table_and_no_figi_or_cik_leaves_postgres(
    clickhouse: Client, settings: Settings, sent: Logfire
) -> None:
    settings.LOGFIRE_TOKEN = "invented-token"
    three_securities()
    call_command("universe", "copy", "--job", "daily", stdout=io.StringIO())
    [record] = sent.records()
    assert {key: record[key] for key in ("name", "job", "result", "rows")} == {
        "name": "copy run",
        "job": "daily",
        "result": "ok",
        "rows": {
            "securities": 3,
            "security_codes": 3,
            "universe_members": 3,
            "security_sectors": 2,
        },
    }
    left = f"{everything(clickhouse)}{b''.join(sent.bodies())!r}"
    assert "FIGI" not in left
    assert "CIK" not in left


@pytest.mark.parametrize("store", ["ClickHouse", "Postgres"])
def test_without_a_store_the_copy_fails_and_no_address_or_password_shows(
    clickhouse: Client,
    settings: Settings,
    sent: Logfire,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    store: str,
) -> None:
    three_securities()
    copy()
    before = everything(clickhouse)
    settings.LOGFIRE_TOKEN = "invented-token"
    if store == "ClickHouse":
        settings.CLICKHOUSE = {**settings.CLICKHOUSE, "port": 1, "password": PASSWORD}
    # The test's own connection is open, so without Postgres the copy gets another one.
    own = connections["default"]
    if store == "Postgres":
        other = own.copy()
        other.settings_dict = {**own.settings_dict, "PORT": 1, "PASSWORD": PASSWORD}
        connections["default"] = other
    try:
        with pytest.raises(CommandError) as failure:
            call_command("universe", "copy")
    finally:
        connections["default"] = own
    assert str(failure.value) == f"not copied: {store} failed (OperationalError)"
    [record] = sent.records()
    assert (record["name"], record["result"]) == ("copy run", "failed")
    assert record["error"] == str(failure.value)
    assert everything(clickhouse) == before
    printed = capfd.readouterr()
    shown = f"{printed.out}{printed.err}{caplog.text}{b''.join(sent.bodies())!r}"
    for secret in (PASSWORD, settings.CLICKHOUSE["host"], "http://"):
        assert secret not in shown

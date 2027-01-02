"""`poros adjusted`: our adjusted close, as dbt built it, against an invented series."""

import contextlib
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from clickhouse_connect.driver.client import Client
from django.core.management import CommandError, call_command

from poros.warehouse.capture.datasets import PRICE_SERIES
from poros.warehouse.capture.landing import load, security_captures
from poros.warehouse.identity.register import admit
from tests.conftest import KEY, REFERENCE, Provider
from tests.test_dbt import (
    ADJUSTED,
    HISTORY,
    LONG_AGO,
    MONDAY,
    MORNING,
    TUESDAY,
    WEDNESDAY,
    add_bars,
    add_dividend,
    add_split,
    build,
    closes,
    prices,
    store,  # noqa: F401
)

pytestmark = pytest.mark.django_db
THURSDAY = date(2027, 1, 7)
OLDER = HISTORY - timedelta(days=1)

type Days = Mapping[date, tuple[float, float]]


@pytest.fixture
def members(store: Client, archive: Path) -> Client:  # noqa: ARG001, F811
    """AAA is security 1 and BBB is 2, as in the table of prices."""
    for code in ("AAA", "BBB"):
        admit(code, figi=f"FIGI-{code}", cik=None, at=LONG_AGO)
    return store


def serve(provider: Provider, **series: Days) -> list[httpx.Request]:
    """Answer with each code's close and adjusted close by day, and keep the requests."""
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        code = request.url.path.split("/")[-1].removesuffix(".US")
        rows = [
            {"date": day.isoformat(), "close": close, "adjusted_close": adjusted, "volume": 1}
            for day, (close, adjusted) in series[code].items()
        ]
        return httpx.Response(200, content=json.dumps(rows))

    provider(answer)
    return asked


def test_a_security_that_agrees_and_one_that_differs_are_told_apart_and_both_answers_filed(
    members: Client,
    provider: Provider,
    archive: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Both split on Tuesday and pay 1 on Wednesday. The provider is a day ahead, with another split
    of AAA on Thursday, and it does not have the split of BBB."""
    for code in ("AAA", "BBB"):
        closes(members, (MONDAY, 150), (TUESDAY, 70), (WEDNESDAY, 69), code=code)
        add_split(members, TUESDAY, "2.000000/1.000000", code=code)
        add_dividend(members, WEDNESDAY, "1", code=code)
    build(tmp_path)
    halved = {MONDAY: (150, 36.9643), TUESDAY: (70, 34.5), WEDNESDAY: (69, 34.5)}
    unsplit = {MONDAY: (150, 147.8571), TUESDAY: (70, 69), WEDNESDAY: (69, 69)}
    asked = serve(provider, AAA={**halved, THURSDAY: (35, 35)}, BBB=unsplit)

    with pytest.raises(CommandError, match="1 of 2 securities differ, 0 not compared"):
        call_command("adjusted", since=MONDAY)
    printed = capsys.readouterr()
    assert printed.out.splitlines() == [
        "security 1: agrees on 3 days",
        "security 2: differs on 1 of 3 days, from 2027-01-04 to 2027-01-04, by 50.0000% at most,"
        " on 2027-01-04",
    ]
    assert [request.url.path for request in asked] == ["/api/eod/AAA.US", "/api/eod/BBB.US"]
    for security_id in (1, 2):
        [capture] = security_captures(archive, PRICE_SERIES, security_id)
        assert len(json.loads(load(capture))) == (4 if security_id == 1 else 3)
    assert KEY not in printed.out + printed.err
    files = [file for file in archive.rglob("*") if file.is_file()]
    assert files
    assert not any(KEY.encode() in file.read_bytes() for file in files)


@pytest.mark.parametrize(
    ("fetched", "after"),
    [
        pytest.param((72, 81), [72, 81], id="held"),
        pytest.param((80, 90), [72, 81], id="not held"),
        pytest.param((80, 81), [72, 81], id="taken up between the two fetches"),
        pytest.param((75, 81), None, id="neither"),
    ],
)
def test_an_event_in_doubt_is_settled_by_the_series_and_the_next_build_takes_the_answer(
    members: Client,
    provider: Provider,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fetched: tuple[int, int],
    after: list[int] | None,
) -> None:
    """The dividend of Tuesday takes a tenth. Two old days were fetched that morning, an hour apart,
    and are 72 and 81 once it is taken off."""
    for hour, (day, adjusted) in enumerate(zip((OLDER, HISTORY), fetched, strict=True)):
        arrived = MORNING + timedelta(hours=hour)
        add_bars(members, day, ("AAA", 95, 95, 95, 95, adjusted, 0), arrived=arrived)
    closes(members, (MONDAY, 100), (TUESDAY, 100))
    add_dividend(members, TUESDAY, "10")
    build(tmp_path)
    columns = "adjusted_close, adjusted_from"
    before = prices(members, columns)
    assert [row[1] for row in before[:2]] == ["provider_in_doubt"] * 2
    days = {OLDER: (95, 72), HISTORY: (95, 81), MONDAY: (100, 90), TUESDAY: (100, 100)}
    serve(provider, AAA=days)

    answers = f"SELECT count() FROM {REFERENCE}.provider_adjustments"
    if after is None:
        with pytest.raises(CommandError, match="1 of 1 securities differ"):
            call_command("adjusted", since=MONDAY)
        said = "stays in doubt on 2 days: 1 old days fit neither with it nor without it"
        assert f"security 1: the event of {TUESDAY} {said}" in capsys.readouterr().out
        assert members.command(answers) == 0
        return
    call_command("adjusted", since=MONDAY)
    assert "security 1: agrees on 4 days" in capsys.readouterr().out
    build(tmp_path)
    assert prices(members, columns)[:2] == [(value, "provider") for value in after]


@pytest.mark.parametrize(
    "priced",
    [
        pytest.param((MONDAY, TUESDAY), id="the later one is after our newest price"),
        pytest.param((MONDAY, TUESDAY, THURSDAY), id="the later one is between two prices"),
        pytest.param((MONDAY, WEDNESDAY), id="its own day has none"),
        pytest.param((MONDAY, THURSDAY), id="both days have none"),
    ],
)
def test_an_event_is_settled_also_when_we_have_no_price_of_its_day_or_of_a_later_events(
    members: Client,
    provider: Provider,
    tmp_path: Path,
    priced: tuple[date, ...],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A dividend of 10 on Tuesday, the day of the fetch, which the old price lacks, and one of 9 on
    Wednesday, which is a tenth of the close before."""
    days = {MONDAY: 100, TUESDAY: 90, WEDNESDAY: 81, THURSDAY: 81}
    add_bars(members, HISTORY, ("AAA", 100, 100, 100, 100, 100, 0), arrived=MORNING)
    closes(members, *((day, days[day]) for day in priced))
    add_dividend(members, TUESDAY, "10")
    add_dividend(members, WEDNESDAY, "9" if TUESDAY in priced else "10")
    build(tmp_path)
    series = {HISTORY: (100, 81), MONDAY: (100, 81), TUESDAY: (90, 81), WEDNESDAY: (81, 81)}
    serve(provider, AAA={**series, THURSDAY: (81, 81)})
    call_command("adjusted", since=MONDAY)
    assert f"the event of {TUESDAY} is settled for 1 days" in capsys.readouterr().out
    build(tmp_path)
    assert prices(members, "adjusted_close, adjusted_from")[0] == (81, "provider")


def two_old_events(client: Client, folder: Path) -> None:
    """A dividend of a tenth on Tuesday and a split on Wednesday, and an old day, 36 with both taken
    off, that was fetched on Friday with the split alone."""
    friday = datetime(2027, 1, 8, 13, tzinfo=UTC)
    add_bars(client, HISTORY, ("AAA", 95, 95, 95, 95, 40, 0), arrived=friday)
    closes(client, (MONDAY, 100), (TUESDAY, 90), (WEDNESDAY, 45))
    add_dividend(client, TUESDAY, "10")
    add_split(client, WEDNESDAY, "2.000000/1.000000")
    build(folder)
    assert prices(client, "adjusted_close, adjusted_from")[0] == (40, "provider_in_doubt")


def test_an_older_event_is_settled_as_missing_beside_a_newer_one_that_is_held(
    members: Client, provider: Provider, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    two_old_events(members, tmp_path)
    days = {HISTORY: (95, 36), MONDAY: (100, 45), TUESDAY: (90, 45), WEDNESDAY: (45, 45)}
    serve(provider, AAA=days)
    call_command("adjusted", since=MONDAY)
    said = "is settled for 1 days that were fetched soon after"
    assert capsys.readouterr().out.splitlines() == [
        f"security 1: the event of {TUESDAY} {said}: 0 were seen to hold it",
        f"security 1: the event of {WEDNESDAY} {said}: 1 were seen to hold it",
        "security 1: agrees on 4 days",
        "0 of 1 securities differ, 0 not compared",
    ]
    build(tmp_path)
    assert prices(members, "adjusted_close, adjusted_from")[0] == (36, "provider")


def test_an_event_that_the_providers_own_series_lacks_is_reported_and_not_settled(
    members: Client, provider: Provider, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The old day fits the series as it stands, because neither has the dividend."""
    two_old_events(members, tmp_path)
    days = {HISTORY: (95, 40), MONDAY: (100, 50), TUESDAY: (90, 45), WEDNESDAY: (45, 45)}
    serve(provider, AAA=days)
    with pytest.raises(CommandError, match="1 of 1 securities differ"):
        call_command("adjusted", since=MONDAY)
    printed = capsys.readouterr().out
    assert (
        f"the event of {TUESDAY} stays in doubt on 1 days: the provider's own series does not"
        " change by it, so a person has to decide" in printed
    )
    assert f"differs on 1 of 4 days, from {MONDAY} to {MONDAY}, by 10.0000%" in printed
    assert members.command(f"SELECT count() FROM {REFERENCE}.provider_adjustments") == 0


@pytest.mark.parametrize(("fetched", "held"), [(100, 0), (90, 2)])
def test_an_event_is_settled_where_every_price_of_ours_is_in_doubt(
    members: Client,
    provider: Provider,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fetched: int,
    held: int,
) -> None:
    """As of a security that left the universe before the ex-day. No price of ours can then be the
    footing, because each rests on the guess."""
    for day in (OLDER, HISTORY):
        bar = ("AAA", 100, 100, 100, 100, fetched, 0)
        add_bars(members, day, bar, arrived=MORNING)
    add_dividend(members, TUESDAY, "10")
    build(tmp_path)
    serve(provider, AAA={OLDER: (100, 90), HISTORY: (100, 90), TUESDAY: (90, 90)})
    call_command("adjusted", since=MONDAY)
    assert f"settled for 2 days that were fetched soon after: {held} " in capsys.readouterr().out
    build(tmp_path)
    assert prices(members, "adjusted_close, adjusted_from") == [(90, "provider")] * 2


@pytest.mark.parametrize("monday", [90, 81])
def test_an_event_on_whose_day_the_series_has_no_price_is_not_settled(
    members: Client,
    provider: Provider,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monday: int,
) -> None:
    """The series takes up one dividend of a tenth or both until Thursday, and cannot say which."""
    add_bars(members, HISTORY, ("AAA", 100, 100, 100, 100, 100, 0), arrived=MORNING)
    closes(members, (MONDAY, 100), (THURSDAY, 80))
    add_dividend(members, TUESDAY, "10")
    add_dividend(members, WEDNESDAY, "10")
    build(tmp_path)
    serve(provider, AAA={HISTORY: (100, monday), MONDAY: (100, monday), THURSDAY: (80, 80)})
    with contextlib.suppress(CommandError):
        call_command("adjusted", since=MONDAY)
    assert (
        f"the event of {TUESDAY} stays in doubt on 1 days: the provider's own series has no price"
        in capsys.readouterr().out
    )
    assert members.command(f"SELECT count() FROM {REFERENCE}.provider_adjustments") == 0


@pytest.mark.parametrize(
    ("fetched", "series", "held", "after"),
    [
        pytest.param("98.766", 98.766, 1, "98.766", id="both have it rounded"),
        pytest.param("100", 98.766, 0, "98.76551", id="the old price lacks it"),
        pytest.param("98.766", 98.7655, 1, "98.766", id="the series has it in full by now"),
    ],
)
def test_a_dividend_that_the_provider_first_rounds_to_three_decimals_is_settled_and_agrees(
    members: Client,
    provider: Provider,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fetched: str,
    series: float,
    held: int,
    after: str,
) -> None:
    """The dividend is 1.23449 after a close of 100, so 98.76551 is left, or 98.766 with 1.234."""
    bar = ("AAA", 100, 100, 100, 100, Decimal(fetched), 0)
    add_bars(members, HISTORY, bar, arrived=MORNING)
    closes(members, (MONDAY, 100), (TUESDAY, 100))
    add_dividend(members, TUESDAY, "1.23449")
    build(tmp_path)
    days = {HISTORY: (100, series), MONDAY: (100, series), TUESDAY: (100, 100)}
    serve(provider, AAA=days)
    call_command("adjusted", since=MONDAY)
    assert capsys.readouterr().out.splitlines()[:2] == [
        f"security 1: the event of {TUESDAY} is settled for 1 days that were fetched soon after:"
        f" {held} were seen to hold it",
        "security 1: agrees on 3 days",
    ]
    build(tmp_path)
    assert prices(members, "adjusted_close, adjusted_from")[0] == (Decimal(after), "provider")


@pytest.mark.parametrize(
    ("close", "paid", "adjusted"),
    [
        pytest.param(100, "1.23449", "100", id="no step"),
        pytest.param(900, "0.01", "900", id="no step for a cent on a high price"),
        pytest.param(100, "1.23449", "98.7665", id="a step that is off by a tenth of a cent"),
    ],
)
def test_a_step_that_rounding_to_three_decimals_does_not_explain_is_not_settled(
    members: Client,
    provider: Provider,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    close: int,
    paid: str,
    adjusted: str,
) -> None:
    """The old price is the series' own, so it looks right beside it."""
    bar = ("AAA", close, close, close, close, Decimal(adjusted), 0)
    add_bars(members, HISTORY, bar, arrived=MORNING)
    closes(members, (MONDAY, close), (TUESDAY, close))
    add_dividend(members, TUESDAY, paid)
    build(tmp_path)
    before = (close, float(adjusted))
    serve(provider, AAA={HISTORY: before, MONDAY: before, TUESDAY: (close, close)})
    with pytest.raises(CommandError, match="1 of 1 securities differ"):
        call_command("adjusted", since=MONDAY)
    assert (
        f"the event of {TUESDAY} stays in doubt on 1 days: the provider's own series does not"
        " change by it, so a person has to decide" in capsys.readouterr().out
    )
    assert members.command(f"SELECT count() FROM {REFERENCE}.provider_adjustments") == 0


def test_no_event_is_settled_beside_one_that_the_series_never_takes_up(
    members: Client, provider: Provider, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A dividend of 10 on the 16th is not in the series. One of 20 on the 29th is, and the provider
    took it up while the old days were being fetched."""
    first, second = date(2026, 12, 16), date(2026, 12, 29)
    fetched = {14: (23, 80), 15: (22, 80), 17: (11, 100), 18: (12, 100)}
    for day, (hour, adjusted) in fetched.items():
        bar = ("AAA", 100, 100, 100, 100, adjusted, 0)
        arrived = datetime(2026, 12, 29, hour, tzinfo=UTC)
        add_bars(members, date(2026, 12, day), bar, arrived=arrived)
    closes(members, (date(2026, 12, 28), 100), (second, 100))
    add_dividend(members, first, "10")
    add_dividend(members, second, "20")
    build(tmp_path)
    before = prices(members, ADJUSTED)
    series = {date(2026, 12, day): (100, 80) for day in (14, 15, 16, 17, 18, 28)}
    serve(provider, AAA={**series, second: (100, 100)})
    call_command("adjusted", since=first)
    printed = capsys.readouterr().out
    assert f"the event of {first} stays in doubt on 2 days: the provider's own series" in printed
    assert f"the event of {second} stays in doubt on 4 days: another event in doubt" in printed
    assert members.command(f"SELECT count() FROM {REFERENCE}.provider_adjustments") == 0
    build(tmp_path)
    assert prices(members, ADJUSTED) == before
    assert [row[2] for row in before[:4]] == ["provider_in_doubt"] * 4


def test_more_securities_than_at_most_are_refused_before_any_request(
    members: Client, provider: Provider, archive: Path, tmp_path: Path
) -> None:
    for code in ("AAA", "BBB"):
        closes(members, (MONDAY, 100), (TUESDAY, 100), code=code)
        add_dividend(members, TUESDAY, "1", code=code)
    build(tmp_path)
    asked = serve(provider)
    with pytest.raises(CommandError, match="2 securities had an event since 2027-01-05, more than"):
        call_command("adjusted", since=TUESDAY, at_most=1)
    assert asked == []
    assert security_captures(archive, PRICE_SERIES, 1) == []

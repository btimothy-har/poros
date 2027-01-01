"""The datasets that only tell today's state, run against a stand-in for EODHD with invented rows.

The clock is at 22:00 on Monday 11 January 2027 in New York, when it is the 12th in UTC.
"""

import io
import json
import os
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

import httpx
import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import captures, load, load_pages
from poros.warehouse.management.commands import capture as command
from tests.conftest import KEY, Logfire, Provider, land_news

TODAY = date(2027, 1, 11)
MAPPING = DATASETS["id-mapping"]
PRICES = ["bars", "splits", "dividends"]
CALENDAR = DATASETS["earnings-calendar"]
STATES = [
    "symbols",
    "symbol-changes",
    "earnings-calendar",
    "economic-events",
    "exchange-details",
    "id-mapping",
]
PATHS = {
    "/api/calendar/earnings": "earnings-calendar",
    "/api/economic-events": "economic-events",
    "/api/exchange-details/US": "exchange-details",
    "/api/exchange-symbol-list/US": "symbols",
    "/api/id-mapping": "id-mapping",
    "/api/news": "news",
    "/api/symbol-change-history": "symbol-changes",
}


def page(offset: int, total: int = 2500, said_offset: int | None = None, rows: int = 1000) -> bytes:
    """A page as EODHD sends it, with a link that nothing may follow."""
    count = max(0, min(rows, total - offset))
    answer = {
        "meta": {"total": total, "limit": 1000, "offset": said_offset or offset},
        "data": [{"symbol": f"AAA{offset + number}.US"} for number in range(count)],
        "links": {"next": "https://eodhd.com/api/never-followed"},
    }
    return json.dumps(answer, indent=1).encode()


def usual(name: str) -> bytes:
    """The invented answer of a dataset that answers in one piece."""
    rows = f'[{{"invented": "{name}"}}]'
    return (f'{{"earnings": {rows}}}' if name == "earnings-calendar" else rows).encode()


class Eodhd:
    """Answers every dataset, and keeps the parameters of each request, without the key."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, str]]] = []
        # What to answer in place of the usual, by dataset, or by dataset and offset.
        self.instead: dict[str, httpx.Response] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        assert params.pop("api_token") == KEY
        if request.url.path == "/api/eod-bulk-last-day/US":
            name = params.get("type", "bars")
        else:
            name = PATHS[request.url.path]
        self.asked.append((name, params))
        offset = params.get("page[offset]")
        for key in (name, f"{name} {offset or params.get('offset')}"):
            if key in self.instead:
                return self.instead[key]
        content = page(int(offset)) if offset else usual(name)
        return httpx.Response(200, content=content)

    def names(self) -> list[str]:
        """The datasets asked for since the last call of this."""
        asked, self.asked = self.asked, []
        return [name for name, _ in asked]


class Clock(datetime):
    moment = datetime(2027, 1, 12, 3, 0, tzinfo=UTC)

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
        # It moves on, since two captures cannot arrive in the same microsecond.
        cls.moment += timedelta(microseconds=1)
        return cls.moment.astimezone(tz)


@pytest.fixture(autouse=True)
def eodhd(
    archive: Path,  # noqa: ARG001
    provider: Provider,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> Eodhd:
    """One session is due for the datasets with a past: Friday 8 January."""
    monkeypatch.setattr(Clock, "moment", Clock.moment)
    monkeypatch.setattr(command, "datetime", Clock)
    settings.CAPTURE_START = date(2027, 1, 8)
    settings.CAPTURE_MAX_REQUESTS = None
    settings.LOGFIRE_TOKEN = "invented-token"
    eodhd = Eodhd()
    provider(eodhd)
    return eodhd


@pytest.fixture
def news_has_landed(archive: Path) -> None:
    """Runs of every dataset are about the others here."""
    land_news(archive, TODAY)


def capture(*arguments: str) -> str:
    output = io.StringIO()
    call_command("capture", *arguments, stdout=output)
    return output.getvalue()


def files(archive: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}


def landed(archive: Path) -> list[str]:
    """The datasets that have landed, but for news."""
    return [
        name for name, dataset in DATASETS.items() if name != "news" and captures(archive, dataset)
    ]


@pytest.mark.usefixtures("news_has_landed")
def test_a_run_lands_all_of_todays_state_for_the_day_in_new_york(
    archive: Path, eodhd: Eodhd
) -> None:
    said = capture("--missing", "--last", "10")
    assert eodhd.asked[3:] == [
        ("symbols", {"fmt": "json"}),
        ("symbol-changes", {"from": "2026-12-12", "to": "2027-01-11", "fmt": "json"}),
        ("earnings-calendar", {"from": "2026-12-12", "to": "2027-05-11", "fmt": "json"}),
        (
            "economic-events",
            {
                "from": "2026-12-12",
                "to": "2027-03-12",
                "limit": "1000",
                "offset": "0",
                "country": "US",
                "fmt": "json",
            },
        ),
        # The calendar's days are fixed at their start, and end with a year.
        ("exchange-details", {"from": "2005-01-01", "to": "2035-12-31", "fmt": "json"}),
        *(
            ("id-mapping", {"filter[ex]": "US", "page[limit]": "1000", "page[offset]": offset})
            for offset in ("0", "1000", "2000")
        ),
    ]
    for name in ("symbols", "symbol-changes", "earnings-calendar", "exchange-details"):
        [found] = captures(archive, DATASETS[name])
        assert found.session == TODAY
        assert load(found) == usual(name)
    [mapping] = captures(archive, MAPPING)
    assert mapping.session == TODAY
    assert load_pages(mapping) == [page(0), page(1000), page(2000)]
    assert said.splitlines()[-1] == (
        "landed 9, sessions still missing: 0 of bars, 0 of splits, 0 of dividends, "
        "0 of symbols, 0 of symbol-changes, 0 of earnings-calendar, 0 of economic-events, "
        "0 of exchange-details, "
        "0 of news, 0 of id-mapping"
    )


def test_the_calendars_manifest_has_its_window_and_neither_key_nor_address(
    archive: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level("DEBUG")
    said = capture("earnings-calendar", "--missing", "--job", "daily")
    [found] = captures(archive, CALENDAR)
    manifest: dict[str, Any] = json.loads(found.manifest.read_bytes())
    assert (manifest["manifest_version"], manifest["dataset"]) == (1, "earnings-calendar")
    assert manifest["request"] == {
        "provider": "eodhd",
        "path": "/calendar/earnings",
        "params": {"from": "2026-12-12", "to": "2027-05-11", "fmt": "json"},
    }
    shown = "".join([found.manifest.read_text(), said, caplog.text, *capfd.readouterr()])
    for secret in (KEY, "api_token", "eodhd.com"):
        assert secret not in shown


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"provider's words", id="not JSON"),
        pytest.param(b'[{"code": "AAA.US"}]', id="a plain list"),
        pytest.param(b'{"message": "words"}', id="no list"),
        pytest.param(b'{"earnings": {}}', id="no list under the name"),
        pytest.param(b'{"earnings": ["words"]}', id="not rows"),
    ],
)
@pytest.mark.usefixtures("news_has_landed")
def test_an_answer_that_is_not_the_calendar_is_not_landed_and_the_others_are(
    archive: Path, eodhd: Eodhd, content: bytes
) -> None:
    eodhd.instead["earnings-calendar"] = httpx.Response(200, content=content)
    with pytest.raises(CommandError) as failure:
        capture("--missing", "--last", "10")
    assert str(failure.value) == (
        "earnings-calendar for 2027-01-11: the answer is not a list of rows"
    )
    assert not (archive / "earnings-calendar").exists()
    assert landed(archive) == [*PRICES, *(n for n in STATES if n != "earnings-calendar")]


def test_the_manifest_of_many_pages_lists_each_with_its_request(archive: Path) -> None:
    capture("id-mapping", "--missing")
    [found] = captures(archive, MAPPING)
    name = found.manifest.name.removesuffix(".manifest.json")
    manifest: dict[str, Any] = json.loads(found.manifest.read_bytes())
    pages = manifest.pop("pages")
    assert manifest == {
        "manifest_version": 2,
        "poros_version": "0.9.0",
        "dataset": "id-mapping",
        "request": {"provider": "eodhd", "path": "/id-mapping"},
        "requested_at": pages[0]["requested_at"],
        "arrived_at": pages[-1]["arrived_at"],
    }
    assert datetime.fromisoformat(manifest["arrived_at"]) == found.arrived_at
    assert [listed["response"] for listed in pages] == [
        f"{name}.000{number}.response.gz" for number in (1, 2, 3)
    ]
    assert [listed["params"]["page[offset]"] for listed in pages] == ["0", "1000", "2000"]
    assert [listed["content_bytes"] for listed in pages] == [
        len(page(offset)) for offset in (0, 1000, 2000)
    ]


def test_a_second_capture_on_the_same_day_adds_files_and_changes_none(archive: Path) -> None:
    for name in STATES:
        capture(name, "--missing")
    first = files(archive)
    for name in STATES:
        capture(name, "--session", "2027-01-11")
    both = files(archive)
    assert len(both) == 2 * len(first) == 28
    assert {path: both[path] for path in first} == first
    assert [len(captures(archive, DATASETS[name])) for name in STATES] == [2, 2, 2, 2, 2, 2]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        pytest.param(httpx.Response(500, text="provider's words"), "HTTP 500", id="refused"),
        pytest.param(
            httpx.Response(200, text="provider's words"), "the answer is not a page", id="not JSON"
        ),
        pytest.param(
            httpx.Response(200, json={"meta": {"offset": 1000}, "data": []}),
            "the answer is not a page",
            id="no total",
        ),
        pytest.param(
            httpx.Response(200, content=page(1000, said_offset=2000)),
            "the answer is another page",
            id="another offset",
        ),
        pytest.param(
            httpx.Response(200, content=page(1000, rows=999)),
            "the page does not have the rows that its total implies",
            id="a row short",
        ),
    ],
)
def test_a_mapping_that_fails_at_a_middle_page_leaves_nothing_and_is_fetched_whole_next(
    archive: Path, eodhd: Eodhd, answer: httpx.Response, message: str
) -> None:
    eodhd.instead["id-mapping 1000"] = answer
    with pytest.raises(CommandError) as failure:
        capture("id-mapping", "--missing")
    assert str(failure.value) == f"id-mapping for 2027-01-11, page 2: {message}"
    assert files(archive) == {}

    eodhd.instead.clear()
    eodhd.asked.clear()
    capture("id-mapping", "--missing")
    assert [params["page[offset]"] for _, params in eodhd.asked] == ["0", "1000", "2000"]
    [found] = captures(archive, MAPPING)
    assert len(load_pages(found)) == 3


@pytest.mark.parametrize("stopped_at", [".0002.response.gz", ".manifest.json"])
def test_a_stop_while_the_pages_are_written_leaves_no_capture(
    archive: Path, monkeypatch: pytest.MonkeyPatch, stopped_at: str
) -> None:
    link = os.link

    def stop(source: Path, target: Path) -> None:
        if target.name.endswith(stopped_at):
            raise KeyboardInterrupt
        link(source, target)

    with monkeypatch.context() as stopped:
        stopped.setattr(os, "link", stop)
        with pytest.raises(KeyboardInterrupt):
            capture("id-mapping", "--missing")
    left = files(archive)
    assert left
    assert captures(archive, MAPPING) == []

    capture("id-mapping", "--missing")
    [found] = captures(archive, MAPPING)
    assert load_pages(found) == [page(0), page(1000), page(2000)]
    assert files(archive).items() >= left.items()


def test_missing_asks_for_today_once_and_never_for_a_day_that_was_missed(
    archive: Path, eodhd: Eodhd
) -> None:
    capture("symbols", "--missing")
    capture("symbols", "--missing")
    assert eodhd.names() == ["symbols"]

    Clock.moment += timedelta(days=3)  # The 12th and 13th were missed.
    capture("symbols", "--missing")
    assert eodhd.names() == ["symbols"]
    sessions = [found.session for found in captures(archive, DATASETS["symbols"])]
    assert sessions == [TODAY, TODAY + timedelta(days=3)]


def releases(count: int) -> bytes:
    """A page of the economic events: a plain list of `count` invented rows."""
    return json.dumps([{"id": f"invented-{number}"} for number in range(count)]).encode()


EVENTS = DATASETS["economic-events"]


def test_a_window_of_more_releases_than_a_page_holds_lands_both_pages(
    archive: Path, eodhd: Eodhd
) -> None:
    eodhd.instead["economic-events 0"] = httpx.Response(200, content=releases(1000))
    eodhd.instead["economic-events 1000"] = httpx.Response(200, content=releases(3))
    capture("economic-events", "--missing")
    assert [params["offset"] for _, params in eodhd.asked] == ["0", "1000"]
    [found] = captures(archive, EVENTS)
    assert load_pages(found) == [releases(1000), releases(3)]


def test_a_window_of_more_releases_than_the_provider_gives_lands_nothing_and_says_so(
    archive: Path, eodhd: Eodhd
) -> None:
    for offset in ("0", "1000"):
        eodhd.instead[f"economic-events {offset}"] = httpx.Response(200, content=releases(1000))
    with pytest.raises(CommandError) as failure:
        capture("economic-events", "--missing")
    assert str(failure.value) == (
        "economic-events for 2027-01-11: the answer has 2000 rows or more, the provider's limit"
        " for one answer, so it cannot be had whole"
    )
    assert len(eodhd.asked) == 2
    assert not (archive / "economic-events").exists()


@pytest.mark.usefixtures("news_has_landed")
def test_the_older_sessions_of_every_dataset_leave_todays_state_out(
    eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_START = date(2027, 1, 7)
    said = capture("--missing", "--before-last", "1")
    assert eodhd.names() == PRICES
    assert said.splitlines()[-1] == (
        "landed 3, sessions still missing: 0 of bars, 0 of splits, 0 of dividends, 0 of news"
    )


@pytest.mark.parametrize("name", STATES)
@pytest.mark.parametrize(
    "which",
    [
        ["--session", "2027-01-08"],
        ["--session", "2027-01-12"],
        ["--missing", "--before-last", "10"],
    ],
)
def test_another_day_than_today_is_refused_before_any_request(
    archive: Path, eodhd: Eodhd, name: str, which: list[str]
) -> None:
    with pytest.raises(CommandError, match=f"^{name} has no past: .* 2027-01-11, today"):
        capture(name, *which)
    assert eodhd.asked == []
    assert files(archive) == {}


@pytest.mark.parametrize("name", DATASETS)
def test_an_answer_that_holds_the_key_is_not_landed(
    archive: Path,
    eodhd: Eodhd,
    sent: Logfire,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    name: str,
) -> None:
    caplog.set_level("DEBUG")
    answer = json.loads(page(1000))
    answer["links"]["next"] = f"https://eodhd.com/api/id-mapping?api_token={KEY}"
    holds_the_key = httpx.Response(200, json=answer)
    eodhd.instead["id-mapping 1000" if name == "id-mapping" else name] = holds_the_key
    with pytest.raises(CommandError, match=f"^{name} for .*: the answer holds the key$") as failure:
        capture(name, "--missing")

    assert files(archive) == {}
    shown = [repr(failure.value), *capfd.readouterr(), caplog.text]
    cause = failure.value.__context__
    while cause:
        shown.append(repr(cause))
        cause = cause.__context__
    assert KEY not in "".join(shown)
    bodies = b"".join(sent.bodies())
    assert b"the answer holds the key" in bodies
    assert KEY.encode() not in bodies


@pytest.mark.usefixtures("news_has_landed")
def test_when_all_of_todays_state_fails_the_prices_land_and_the_run_fails(
    archive: Path, eodhd: Eodhd, sent: Logfire
) -> None:
    eodhd.instead = {name: httpx.Response(503) for name in STATES}
    with pytest.raises(CommandError) as failure:
        capture("--missing", "--last", "10", "--job", "daily")
    assert str(failure.value) == (
        "symbols for 2027-01-11: HTTP 503; symbol-changes for 2027-01-11: HTTP 503; "
        "earnings-calendar for 2027-01-11: HTTP 503; "
        "economic-events for 2027-01-11, page 1: HTTP 503; "
        "exchange-details for 2027-01-11: HTTP 503; "
        "id-mapping for 2027-01-11, page 1: HTTP 503"
    )
    assert landed(archive) == PRICES
    run = sent.records()[-1]
    assert (run["name"], run["result"], run["landed"]) == ("capture run", "failed", 3)
    assert run["still_missing"] == {name: int(name in STATES) for name in DATASETS}


@pytest.mark.usefixtures("news_has_landed")
def test_when_the_prices_fail_todays_state_lands_and_the_run_fails(
    archive: Path, eodhd: Eodhd
) -> None:
    eodhd.instead["bars"] = httpx.Response(503)
    with pytest.raises(CommandError, match=r"^bars for 2027-01-08: HTTP 503$"):
        capture("--missing", "--last", "10")
    assert landed(archive) == STATES

    # A retry repeats only what has not landed.
    eodhd.instead.clear()
    eodhd.names()
    capture("--missing", "--last", "10")
    assert eodhd.names() == PRICES


@pytest.mark.usefixtures("news_has_landed")
def test_each_of_todays_state_sends_one_record_and_the_mappings_has_its_pages(
    sent: Logfire,
) -> None:
    capture("--missing", "--job", "daily")
    records = [record for record in sent.records() if record.get("dataset") in STATES]
    assert [record["dataset"] for record in records] == STATES
    for record in records:
        assert (record["session"], record["job"], record["result"]) == ("2027-01-11", "daily", "ok")
    mapping = records[-1]
    assert mapping["pages"] == 3
    assert mapping["bytes"] == sum(len(page(offset)) for offset in (0, 1000, 2000))


def test_a_mapping_with_more_pages_than_the_run_may_ask_for_fails_after_its_first(
    archive: Path, eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_MAX_REQUESTS = 2
    message = r"page 1: 2 pages are still to come, more than the requests .* has left \(1\)$"
    with pytest.raises(CommandError, match=message):
        capture("id-mapping", "--missing")
    assert eodhd.names() == ["id-mapping"]
    assert files(archive) == {}

    settings.CAPTURE_MAX_REQUESTS = 3
    capture("id-mapping", "--missing")
    assert landed(archive) == ["id-mapping"]

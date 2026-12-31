"""The whole market's news, run against a stand-in for EODHD with invented articles.

The clock is at 08:00 on Monday 11 January 2027 in New York, when the daily run starts.
"""

import io
import json
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

import httpx
import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import captures, load_pages
from poros.warehouse.management.commands import capture as command
from tests.conftest import KEY, Provider, land_todays_state

NEWS = DATASETS["news"]
SUNDAY, MONDAY = "2027-01-10", "2027-01-11"


class Eodhd:
    """Keeps a list of articles for each day in the order in which they entered, one on a day that
    no test set, and answers prices with an empty list."""

    def __init__(self) -> None:
        self.entered: dict[str, list[str]] = {}
        self.asked: list[tuple[str, int]] = []
        self.params: list[dict[str, str]] = []
        self.refused: tuple[str, int] | None = None
        self.prices = 200
        # How many articles enter after each request for news.
        self.entering = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        assert params.pop("api_token") == KEY
        if request.url.path != "/api/news":
            return httpx.Response(self.prices, json=[])
        day, offset = params["from"], int(params["offset"])
        self.asked.append((day, offset))
        self.params.append(params)
        if self.refused == (day, offset):
            return httpx.Response(503)
        entered = self.entered.setdefault(day, articles(1))
        shown = entered if params["direction"] == "1" else entered[::-1]
        page = [{"title": title} for title in shown[offset : offset + int(params["limit"])]]
        entered += articles(self.entering, after=len(entered))
        return httpx.Response(200, json=page)

    def days(self) -> list[str]:
        """The days asked for since the last call of this."""
        asked, self.asked = self.asked, []
        return list(dict.fromkeys(day for day, _ in asked))


class Clock(datetime):
    moment = datetime(2027, 1, 11, 13, 0, tzinfo=UTC)

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
        # It moves on, since two captures cannot arrive in the same microsecond.
        cls.moment += timedelta(microseconds=1)
        return cls.moment.astimezone(tz)


@pytest.fixture(autouse=True)
def eodhd(
    archive: Path, provider: Provider, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> Eodhd:
    """Friday 8 January is the first day, and today's state has landed."""
    land_todays_state(archive, date(2027, 1, 11))
    monkeypatch.setattr(Clock, "moment", Clock.moment)
    monkeypatch.setattr(command, "datetime", Clock)
    settings.CAPTURE_START = date(2027, 1, 8)
    settings.CAPTURE_MAX_REQUESTS = None
    eodhd = Eodhd()
    provider(eodhd)
    return eodhd


def articles(count: int, after: int = 0) -> list[str]:
    return [f"Invented article {number}" for number in range(after, after + count)]


def capture(*arguments: str) -> str:
    """Run the command, and return its last line."""
    output = io.StringIO()
    call_command("capture", *arguments, stdout=output)
    return output.getvalue().splitlines()[-1]


def landed(archive: Path) -> list[str]:
    """The days that have a capture of news, once for each, in the order they landed."""
    return [found.session.isoformat() for found in captures(archive, NEWS)]


def titles(archive: Path) -> list[str]:
    """The articles of the only capture, over all its pages."""
    [found] = captures(archive, NEWS)
    return [article["title"] for page in load_pages(found) for article in json.loads(page)]


def test_a_day_of_several_pages_lands_whole_under_one_manifest(archive: Path, eodhd: Eodhd) -> None:
    eodhd.entered[SUNDAY] = articles(2300)
    capture("news", "--session", SUNDAY)

    assert titles(archive) == articles(2300)
    [found] = captures(archive, NEWS)
    manifest = json.loads(found.manifest.read_bytes())
    assert manifest["manifest_version"] == 2
    assert manifest["request"] == {"provider": "eodhd", "path": "/news"}
    a_page = {"from": SUNDAY, "to": SUNDAY, "limit": "1000", "direction": "1", "fmt": "json"}
    # Compared with what was sent too, where the key was taken out.
    asked = [{**a_page, "offset": offset} for offset in ("0", "1000", "2000")]
    assert [page["params"] for page in manifest["pages"]] == asked == eodhd.params


def test_a_last_page_that_is_full_is_followed_by_an_empty_one(archive: Path, eodhd: Eodhd) -> None:
    eodhd.entered[SUNDAY] = articles(1000)
    capture("news", "--session", SUNDAY)
    assert eodhd.asked == [(SUNDAY, 0), (SUNDAY, 1000)]
    assert titles(archive) == articles(1000)


def test_articles_that_enter_between_two_pages_move_none_that_was_there(
    archive: Path, eodhd: Eodhd
) -> None:
    eodhd.entered[MONDAY] = articles(1500)
    eodhd.entering = 30
    capture("news", "--session", MONDAY)
    # Thirty entered after the first page, and are on the second.
    assert titles(archive) == articles(1530)


def test_a_page_that_fails_lands_nothing_of_its_day(archive: Path, eodhd: Eodhd) -> None:
    eodhd.entered[SUNDAY] = articles(1500)
    eodhd.refused = (SUNDAY, 1000)
    with pytest.raises(CommandError, match=r"^news for 2027-01-10, page 2: HTTP 503$"):
        capture("news", "--session", SUNDAY)
    assert not (archive / "news").exists()


def test_an_answer_that_is_no_list_lands_nothing(archive: Path, provider: Provider) -> None:
    provider(lambda _request: httpx.Response(200, json={"message": "the provider's words"}))
    with pytest.raises(CommandError, match="page 1: the answer is not a page$"):
        capture("news", "--session", SUNDAY)
    assert not (archive / "news").exists()


def test_a_day_at_the_providers_limit_fails_and_the_older_days_still_land(
    archive: Path, eodhd: Eodhd
) -> None:
    eodhd.entered[SUNDAY] = articles(10_000)
    with pytest.raises(CommandError) as failure:
        capture("news", "--missing")
    assert str(failure.value) == (
        "news for 2027-01-10: the day has 10000 rows or more, the provider's limit for one day,"
        " so it cannot be had whole"
    )
    assert landed(archive) == [MONDAY, "2027-01-09", "2027-01-08"]


def test_a_day_just_under_the_limit_lands(archive: Path, eodhd: Eodhd) -> None:
    eodhd.entered[SUNDAY] = articles(9_999)
    capture("news", "--session", SUNDAY)
    assert len(titles(archive)) == 9_999


def test_today_and_every_missing_calendar_day_are_asked_for_once(eodhd: Eodhd) -> None:
    capture("--missing", "--last", "10")
    assert eodhd.days() == [MONDAY, SUNDAY, "2027-01-09", "2027-01-08"]
    capture("--missing", "--last", "10")
    assert eodhd.days() == []


@pytest.mark.parametrize(
    "last_page",
    [
        pytest.param(timedelta(0), id="in the morning"),
        # 15 hours and 59 minutes after 08:00, so its answer comes after midnight in New York.
        pytest.param(timedelta(hours=15, minutes=59, seconds=59, microseconds=999_997), id="late"),
    ],
)
def test_a_day_that_landed_so_far_is_asked_for_again_when_it_is_over(
    archive: Path, eodhd: Eodhd, last_page: timedelta
) -> None:
    Clock.moment += last_page
    capture("news", "--missing", "--last", "1")
    assert landed(archive)[0] == MONDAY
    eodhd.days()

    Clock.moment = datetime(2027, 1, 12, 13, 0, tzinfo=UTC)
    capture("news", "--missing", "--last", "1")
    assert eodhd.days() == ["2027-01-12", MONDAY]
    assert landed(archive).count(MONDAY) == 2

    capture("news", "--missing", "--last", "1")
    assert eodhd.days() == []


def test_the_last_days_and_those_before_them_share_none(eodhd: Eodhd, settings: Settings) -> None:
    settings.CAPTURE_START = date(2027, 1, 6)
    capture("news", "--missing", "--before-last", "2")
    assert eodhd.days() == ["2027-01-08", "2027-01-07", "2027-01-06"]
    capture("news", "--missing", "--last", "2")
    assert eodhd.days() == [MONDAY, SUNDAY, "2027-01-09"]


def test_a_backfill_begins_no_day_that_its_cap_could_cut(
    archive: Path, eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_START = date(2027, 1, 1)
    settings.CAPTURE_MAX_REQUESTS = 12
    for day in ("2027-01-08", "2027-01-07"):
        eodhd.entered[day] = articles(1500)
    said = capture("news", "--missing", "--before-last", "2")
    # Twelve requests are left, then ten, then eight, and a day can take ten.
    assert len(eodhd.asked) == 4
    assert landed(archive) == ["2027-01-08", "2027-01-07"]
    assert said == "landed 2, sessions still missing: 6 of news"


def test_news_that_fails_keeps_no_price_from_landing(archive: Path, eodhd: Eodhd) -> None:
    eodhd.refused = (MONDAY, 0)
    with pytest.raises(CommandError, match=r"^news for 2027-01-11, page 1: HTTP 503$"):
        capture("--missing")
    assert captures(archive, DATASETS["bars"])
    assert landed(archive) == [SUNDAY, "2027-01-09", "2027-01-08"]


def test_prices_that_fail_keep_no_news_from_landing(archive: Path, eodhd: Eodhd) -> None:
    eodhd.prices = 503
    with pytest.raises(CommandError, match=r"^bars for 2027-01-08: HTTP 503$"):
        capture("--missing")
    assert landed(archive) == [MONDAY, SUNDAY, "2027-01-09", "2027-01-08"]

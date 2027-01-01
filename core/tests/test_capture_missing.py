"""`poros capture --missing`, run against a stand-in for EODHD, with the clock at a fixed moment."""

import io
from datetime import UTC, date, datetime, tzinfo
from pathlib import Path

import httpx
import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from poros.warehouse.capture.datasets import DATASETS
from poros.warehouse.capture.landing import captures, load
from poros.warehouse.management.commands import capture as command
from tests.conftest import Provider, land_news, land_todays_state

pytestmark = pytest.mark.usefixtures("archive")

# Tuesday 12 January in UTC, and still Monday the 11th in New York, where it is 22:00.
NOW = datetime(2027, 1, 12, 3, 0, tzinfo=UTC)

# The end of a run's last line. Today's state and the news have landed in all of these tests.
TODAY = (
    ", 0 of symbols, 0 of symbol-changes, 0 of earnings-calendar, 0 of economic-events"
    ", 0 of exchange-details, 0 of news, 0 of id-mapping"
)


class Clock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
        return NOW.astimezone(tz)


class Eodhd:
    """Records each request as its dataset and date, and refuses the ones it is told to."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.refused = ""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        asked = f"{params.get('type', 'bars')} {params['date']}"
        self.asked.append(asked)
        return httpx.Response(429 if asked == self.refused else 200, content=asked.encode())

    def asked_since(self) -> list[str]:
        """The requests since the last call of this."""
        asked, self.asked = self.asked, []
        return asked


@pytest.fixture
def eodhd(
    archive: Path, provider: Provider, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> Eodhd:
    """The clock at NOW and a start on Thursday the 7th, so the 7th and the 8th are due."""
    land_todays_state(archive, date(2027, 1, 11))
    land_news(archive, date(2027, 1, 11))
    monkeypatch.setattr(command, "datetime", Clock)
    settings.CAPTURE_START = date(2027, 1, 7)
    settings.CAPTURE_MAX_REQUESTS = None
    eodhd = Eodhd()
    provider(eodhd)
    return eodhd


def capture(*arguments: str) -> list[str]:
    """Run the command, and return the lines it says."""
    output = io.StringIO()
    call_command("capture", *arguments, stdout=output)
    return output.getvalue().splitlines()


def landed(archive: Path) -> dict[str, bytes]:
    return {
        f"{name} {found.session}": load(found)
        for name, dataset in DATASETS.items()
        if not (dataset.today_only or dataset.every_day)
        for found in captures(archive, dataset)
    }


def test_the_missing_weekdays_are_fetched_newest_first_for_every_dataset(
    eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_START = date(2026, 12, 31)
    capture("bars", "--session", "2027-01-07")
    capture("splits", "--session", "2027-01-05")
    capture("dividends", "--session", "2027-01-06")
    eodhd.asked_since()

    said = capture("--missing")
    # The 9th and 10th, and the 2nd and 3rd, are weekends. The 1st is a holiday, and asked for.
    # Monday the 11th is not over in New York, although the date in UTC is the 12th.
    asked = [
        "bars 2027-01-08",
        "splits 2027-01-08",
        "dividends 2027-01-08",
        "splits 2027-01-07",
        "dividends 2027-01-07",
        "bars 2027-01-06",
        "splits 2027-01-06",
        "bars 2027-01-05",
        "dividends 2027-01-05",
        "bars 2027-01-04",
        "splits 2027-01-04",
        "dividends 2027-01-04",
        "bars 2027-01-01",
        "splits 2027-01-01",
        "dividends 2027-01-01",
        "bars 2026-12-31",
        "splits 2026-12-31",
        "dividends 2026-12-31",
    ]
    assert eodhd.asked == asked
    assert [line.split(":")[0].replace(" for", "") for line in said[:-1]] == asked
    assert (
        said[-1]
        == f"landed 18, sessions still missing: 0 of bars, 0 of splits, 0 of dividends{TODAY}"
    )


def test_sessions_with_bars_and_splits_are_completed_with_dividends_alone(
    archive: Path, eodhd: Eodhd
) -> None:
    capture("bars", "--missing")
    capture("splits", "--missing")
    before = {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}
    eodhd.asked_since()

    said = capture("--missing")
    assert eodhd.asked == ["dividends 2027-01-08", "dividends 2027-01-07"]
    assert (
        said[-1]
        == f"landed 2, sessions still missing: 0 of bars, 0 of splits, 0 of dividends{TODAY}"
    )
    after = {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}
    assert after.items() >= before.items()


def test_the_last_weekdays_alone_are_fetched_for_every_dataset(
    eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_START = date(2026, 12, 31)
    said = capture("--missing", "--last", "2")
    assert eodhd.asked == [
        "bars 2027-01-08",
        "splits 2027-01-08",
        "dividends 2027-01-08",
        "bars 2027-01-07",
        "splits 2027-01-07",
        "dividends 2027-01-07",
    ]
    assert (
        said[-1]
        == f"landed 6, sessions still missing: 0 of bars, 0 of splits, 0 of dividends{TODAY}"
    )


def test_before_the_last_weekdays_one_datasets_older_sessions_are_fetched_up_to_the_cap(
    eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_START = date(2026, 12, 31)
    settings.CAPTURE_MAX_REQUESTS = 3
    capture("bars", "--session", "2027-01-05")
    eodhd.asked_since()

    said = capture("bars", "--missing", "--before-last", "2")
    assert eodhd.asked == ["bars 2027-01-06", "bars 2027-01-04", "bars 2027-01-01"]
    assert said[-1] == "landed 3, sessions still missing: 1 of bars"


def test_a_dataset_name_limits_the_run_to_that_dataset(eodhd: Eodhd) -> None:
    said = capture("splits", "--missing")
    assert eodhd.asked == ["splits 2027-01-08", "splits 2027-01-07"]
    assert said[-1] == "landed 2, sessions still missing: 0 of splits"


def test_a_capped_run_stops_cleanly_and_the_next_one_carries_on(
    eodhd: Eodhd, settings: Settings
) -> None:
    settings.CAPTURE_MAX_REQUESTS = 4
    said = capture("--missing")
    assert eodhd.asked_since() == [
        "bars 2027-01-08",
        "splits 2027-01-08",
        "dividends 2027-01-08",
        "bars 2027-01-07",
    ]
    assert (
        said[-1]
        == f"landed 4, sessions still missing: 0 of bars, 1 of splits, 1 of dividends{TODAY}"
    )

    said = capture("--missing")
    assert eodhd.asked_since() == ["splits 2027-01-07", "dividends 2027-01-07"]
    assert (
        said[-1]
        == f"landed 2, sessions still missing: 0 of bars, 0 of splits, 0 of dividends{TODAY}"
    )

    said = capture("--missing")
    assert eodhd.asked_since() == []
    assert said == [
        f"landed 0, sessions still missing: 0 of bars, 0 of splits, 0 of dividends{TODAY}"
    ]


def test_a_response_without_a_manifest_is_fetched_again(archive: Path, eodhd: Eodhd) -> None:
    capture("--missing")
    [stopped] = (archive / "bars" / "2027-01-07").glob("*.manifest.json")
    stopped.unlink()
    # The run that stopped had an earlier moment, and so another name.
    [response] = stopped.parent.iterdir()
    response.rename(response.with_name("20270108T030000.000000Z.response.gz"))
    eodhd.asked_since()

    capture("--missing")
    assert eodhd.asked == ["bars 2027-01-07"]


def test_a_refused_request_stops_the_run_and_the_next_one_starts_there(
    archive: Path, eodhd: Eodhd
) -> None:
    eodhd.refused = "bars 2027-01-07"
    with pytest.raises(CommandError, match=r"^bars for 2027-01-07: HTTP 429$"):
        capture("--missing")
    assert eodhd.asked_since() == [
        "bars 2027-01-08",
        "splits 2027-01-08",
        "dividends 2027-01-08",
        "bars 2027-01-07",
    ]
    before = {
        "bars 2027-01-08": b"bars 2027-01-08",
        "splits 2027-01-08": b"splits 2027-01-08",
        "dividends 2027-01-08": b"dividends 2027-01-08",
    }
    assert landed(archive) == before

    eodhd.refused = ""
    capture("--missing")
    assert eodhd.asked == ["bars 2027-01-07", "splits 2027-01-07", "dividends 2027-01-07"]
    assert landed(archive).items() >= before.items()

"""The datasets that Poros captures. A new one is one more entry here."""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Dataset:
    """One request per session. `name` is its folder in landing, so it can never change."""

    name: str
    provider: str
    path: str
    params: Mapping[str, str]


DATASETS = {
    dataset.name: dataset
    for dataset in [
        # The whole US market's daily bars.
        Dataset("bars", "eodhd", "/eod-bulk-last-day/US", {"fmt": "json"}),
        # The splits of the whole US market that took effect that day.
        Dataset("splits", "eodhd", "/eod-bulk-last-day/US", {"type": "splits", "fmt": "json"}),
    ]
}

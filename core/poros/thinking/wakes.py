"""What wakes a seat beside a person: the day's prices, and a claim that it may rule on.

It is read from Poros's own stores, and no DAG tells it. Each function gives an update that is not
stored yet: the waker stores it together with its turn, so nothing waits in the queue and gets old.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime

import clickhouse_connect
from clickhouse_connect.driver.exceptions import ClickHouseError
from django.conf import settings
from django.db.models import Count, Max, Q

from poros.thinking import theses
from poros.thinking.models import Claim, Turn, Update
from poros.thinking.theses import ClaimToJudge, can_be_ruled_on, day_of, without_verdict
from poros.warehouse.raw.tables import full_name

# How many turns a claim gets at most while none of them ends with a verdict.
MOST_TURNS = 3


class PricesError(Exception):
    """The prices cannot be read. The message is safe to log."""


@dataclass(frozen=True)
class Prices:
    """The newest session that has prices, and when they arrived.

    Not the newest arrival of all: a backfill of old sessions arrives today too.
    """

    session: date
    arrived_at: datetime


def newest_prices() -> Prices | None:
    try:
        # Short, because nobody gets a turn meanwhile.
        with clickhouse_connect.get_client(
            **settings.CLICKHOUSE, connect_timeout=5, send_receive_timeout=30
        ) as client:
            table = full_name(client, "market_data", "daily_prices")
            rows = client.query(
                f"SELECT date, max(arrived_at) FROM {table} "  # noqa: S608
                "GROUP BY date ORDER BY date DESC LIMIT 1"
            ).result_rows
    except ClickHouseError as error:
        # Its own words can hold the address.
        raise PricesError(f"the prices cannot be read ({type(error).__name__})") from None
    if not rows:
        return None
    [(session, arrived_at)] = rows
    return Prices(session, arrived_at.replace(tzinfo=UTC))


def for_day(seat: str, prices: Prices) -> Update | None:
    """The day's update, once the newest session's prices have arrived on that day."""
    today = day_of(theses.now())
    if day_of(prices.arrived_at) != today:
        return None
    if Update.objects.filter(seat=seat, claim=None, woken_on=today).exists():
        return None
    text = (
        f"It is {today} in New York, and the day's prices are in. "
        f"The newest session that has prices is {prices.session}."
    )
    return Update(seat=seat, woken_on=today, text=text)


def for_claim(seats: Iterable[str], prices: Prices) -> Update | None:
    """The claim that has been due longest and that one of the seats may rule on.

    Of several seats it goes to the one whose last claim is longest ago.
    """
    now = theses.now()
    today = day_of(now)
    last = dict(
        Update.objects.filter(claim__isnull=False)
        .values_list("seat")
        .annotate(Max("id"))
        .values_list("seat", "id__max")
    )
    judges = sorted(seats, key=lambda seat: (last.get(seat, 0), seat))
    waiting = (
        without_verdict(now)
        .annotate(turns=Count("updates"), last_day=Max("updates__woken_on"))
        .filter(Q(last_day=None) | Q(last_day__lt=today), turns__lt=MOST_TURNS)
    )
    for claim in waiting:
        # An older session can arrive late, and has not the close that the claim waits for. By due
        # day, so the claims after it are not covered either.
        covered = prices.session >= claim.due
        if not covered or not can_be_ruled_on(claim.due, prices.arrived_at):
            break
        if seat := next((judge for judge in judges if judge != claim.thesis.seat), None):
            return Update(seat=seat, woken_on=today, claim=claim, text=_about(claim))
    return None


def state_of(turns: list[Turn]) -> str:
    """Of a claim without a verdict, by the turns that it had, oldest first."""
    if turns and turns[-1].state == Turn.State.RUNNING:
        return "has a turn now"
    return "given up" if len(turns) >= MOST_TURNS else "waits"


def _about(claim: Claim) -> str:
    # As JSON a statement stays on one line, whatever its writer put into it.
    known = ClaimToJudge.from_orm(claim).model_dump_json(indent=2)
    return f"Claim {claim.id} can be ruled on.\n\n{known}"

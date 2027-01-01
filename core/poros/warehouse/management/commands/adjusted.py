from argparse import ArgumentParser
from datetime import UTC, date, datetime
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import ClickHouseError
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from poros.warehouse.capture.datasets import PRICE_SERIES
from poros.warehouse.capture.landing import land_security
from poros.warehouse.identity.register import code_of
from poros.warehouse.management.comparing import (
    Answer,
    Event,
    Price,
    SeriesError,
    compare,
    scale,
    series,
    settle,
)
from poros.warehouse.management.records import clickhouse_failed
from poros.warehouse.providers import eodhd
from poros.warehouse.raw.tables import EODHD_RAW, REFERENCE, create_tables, full_name

_AT_MOST = 50


class Command(BaseCommand):
    help = (
        "Hold our adjusted close against the provider's own series, one request for each security"
        " that had a split or dividend, and settle the events that are in doubt."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--since",
            type=date.fromisoformat,
            required=True,
            metavar="DAY",
            help="the securities with a split or dividend on this day or later, YYYY-MM-DD",
        )
        parser.add_argument(
            "--at-most",
            type=int,
            default=_AT_MOST,
            metavar="N",
            help="ask for nothing when there are more securities than this. Each is a request that"
            f" costs {PRICE_SERIES.units} call unit. {_AT_MOST} unless given",
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        since, at_most = options["since"], options["at_most"]
        try:
            with clickhouse_connect.get_client(**settings.CLICKHOUSE) as client:
                create_tables(client)
                securities = _with_an_event(client, since)
                if len(securities) > at_most:
                    raise CommandError(
                        f"{len(securities)} securities had an event since {since}, more than"
                        f" --at-most {at_most}. Nothing was asked for"
                    )
                differ = failed = 0
                for security_id in securities:
                    try:
                        differ += self._differs(client, security_id)
                    except (eodhd.EodhdError, SeriesError) as error:
                        failed += 1
                        self.stderr.write(f"security {security_id}: not compared, {error}")
        except ClickHouseError as error:
            raise CommandError(f"not finished: {clickhouse_failed(error)}") from error
        said = f"{differ} of {len(securities)} securities differ, {failed} not compared"
        if differ or failed:
            raise CommandError(said)
        self.stdout.write(said)

    def _differs(self, client: Client, security_id: int) -> bool:
        sent = series(_fetched(security_id))
        prices = _prices(client, security_id)
        by = scale(prices, sent)
        prices, answers = settle(prices, sent, by)
        for answer in answers:
            self._tell(client, security_id, answer)
        both, difference = compare(prices, sent, by)
        if difference is None:
            self.stdout.write(f"security {security_id}: agrees on {both} days")
            return False
        days = difference.days
        self.stdout.write(
            f"security {security_id}: differs on {len(days)} of {both} days, from {days[0]} to"
            f" {days[-1]}, by {100 * difference.most:.4f}% at most, on {difference.worst}"
        )
        return True

    def _tell(self, client: Client, security_id: int, answer: Answer) -> None:
        which = f"security {security_id}: the event of {answer.ex_day}"
        if answer.held_since is None:
            self.stdout.write(f"{which} stays in doubt on {answer.rows} days: {answer.reason}")
            return
        client.insert(
            full_name(client, REFERENCE, "provider_adjustments"),
            [(security_id, answer.ex_day, answer.held_since.astimezone(UTC), datetime.now(UTC))],
            column_names=("security_id", "ex_day", "held_since", "settled_at"),
            settings={"async_insert": 0},
        )
        self.stdout.write(
            f"{which} is settled for {answer.rows} days that were fetched soon after:"
            f" {answer.held} were seen to hold it"
        )


def _with_an_event(client: Client, since: date) -> list[int]:
    """The securities that are in the table of prices."""
    splits, dividends = (full_name(client, EODHD_RAW, name) for name in ("splits", "dividends"))
    found = client.query(
        f"""
        SELECT DISTINCT code.security_id
        FROM (
            SELECT code, ifNull(date, session) AS day, arrived_at FROM {splits}
            UNION ALL
            SELECT code, ifNull(date, session) AS day, arrived_at FROM {dividends}
        ) AS event
        JOIN {full_name(client, REFERENCE, "security_codes")} AS code
            ON code.code = event.code
            AND code.arrived_since <= event.arrived_at AND event.arrived_at < code.arrived_until
        WHERE event.day >= {{since:Date}}
            AND code.security_id IN (SELECT security_id FROM {_ours(client)})
        ORDER BY code.security_id
        """,  # noqa: S608
        parameters={"since": since},
    )
    return [row[0] for row in found.result_rows]


def _prices(client: Client, security_id: int) -> list[Price]:
    found = client.query(
        "SELECT date, close, adjusted_close, provider_adjusted_close, adjusted_from = 'close',"
        " arrived_at, arrayMap(one -> (one.1, one.2, one.3), recent_events)"
        f" FROM {_ours(client)}"  # noqa: S608
        " WHERE security_id = {security_id:Int64} AND close > 0 AND adjusted_close IS NOT NULL"
        " ORDER BY date",
        parameters={"security_id": security_id},
    )
    return [
        Price(
            day,
            close,
            adjusted,
            provider,
            bool(own),
            arrived_at.replace(tzinfo=UTC),
            {Event(ex_day, factor): held for ex_day, factor, held in recent},
        )
        for day, close, adjusted, provider, own, arrived_at, recent in found.result_rows
    ]


def _ours(client: Client) -> str:
    return full_name(client, "market_data", "daily_prices")


def _fetched(security_id: int) -> bytes:
    """Ask for the security's series, and file the answer before anything reads it."""
    requested_at = datetime.now(UTC)
    code = code_of(security_id, requested_at)
    if code is None:
        raise SeriesError("it has no code now, or a person has to look at it first")
    content = eodhd.fetch(
        PRICE_SERIES.path_for(code),
        PRICE_SERIES.params,
        base_url=settings.EODHD_BASE_URL,
        api_key=settings.EODHD_API_KEY,
    )
    land_security(
        settings.ARCHIVE_DIR,
        PRICE_SERIES,
        security_id,
        code=code,
        requested_at=requested_at,
        arrived_at=datetime.now(UTC),
        content=content,
    )
    return content

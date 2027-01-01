import json
from argparse import ArgumentParser
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from django.core.management.base import BaseCommand

from poros.thinking import lookups
from poros.thinking.models import Lookup


class Command(BaseCommand):
    help = "Print what the seats looked up, oldest first, and the call units used today in GMT."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--day", type=date.fromisoformat, help="only this day in GMT. Without a seat, today"
        )
        parser.add_argument("--seat", help="only this seat's, of every day unless one is named")

    def handle(self, *_args: Any, **options: Any) -> None:
        now = lookups.now()
        day, seat = options["day"], options["seat"]
        found = Lookup.objects.select_related("turn__version").order_by("id")
        if seat:
            found = found.filter(turn__version__seat=seat)
        else:
            day = day or now.date()
        if day:
            start = datetime.combine(day, time(), UTC)
            found = found.filter(asked_at__gte=start, asked_at__lt=start + timedelta(days=1))
        for lookup in found:
            shown = {
                "lookup": lookup.id,
                "asked_at": lookup.asked_at.isoformat(),
                "seat": lookup.turn.version.seat,
                "version": lookup.turn.version.number,
                "turn": lookup.turn_id,
                "security": lookup.security,
                "part": lookup.part,
                "newest": lookup.newest,
                "source": lookup.source,
                "units": lookup.units,
                "capture": lookup.capture,
                "reason": lookup.reason,
            }
            self.stdout.write(json.dumps(shown))
        self.stdout.write(f"units used today: {lookups.units_used(now)}")

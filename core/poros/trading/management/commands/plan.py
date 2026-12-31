import json
import sys
from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from pydantic import ValidationError

from poros.trading.api import Plan as PlanAsRead
from poros.trading.models import Plan
from poros.trading.plans import NewPlan, PlanError, submit


class Command(BaseCommand):
    help = "Plans: submit one as a seat would, or show one with its events."

    def add_arguments(self, parser: ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("submit", help="write a plan, and print its number").add_argument(
            "file", metavar="FILE", help="a JSON file with what a seat writes, or - for the input"
        )
        actions.add_parser("show", help="print a plan and its events").add_argument(
            "plan", metavar="PLAN", type=int, help="the plan's number"
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        if options["action"] == "show":
            self._show(options["plan"])
            return
        try:
            source = options["file"]
            written = sys.stdin.read() if source == "-" else Path(source).read_text()
            plan = submit(NewPlan.model_validate_json(written))
        except (OSError, ValidationError, PlanError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(str(plan.id))

    def _show(self, number: int) -> None:
        plan = Plan.objects.filter(id=number).first()
        if plan is None:
            raise CommandError(f"there is no plan {number}")
        shown = PlanAsRead.from_orm(plan).model_dump(mode="json")
        shown["events"] = [
            {
                "id": event.id,
                "kind": event.kind,
                "written_at": event.written_at.isoformat(),
                **event.details,
            }
            for event in plan.events.order_by("id")
        ]
        self.stdout.write(json.dumps(shown, indent=2))

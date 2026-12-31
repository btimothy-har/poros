"""Plans, and what the engine says became of them.

A seat writes a plan once, through `plans.py`. The engine alone writes its state and its events,
through `api.py`. The migration has triggers that refuse to change what a seat wrote, and to delete
a row.
"""

from django.db import models
from django.db.models import Q

from poros.warehouse.identity.models import Security


class Plan(models.Model):
    """One position that a seat wants. A new version is another plan, which names the old one."""

    class Conviction(models.TextChoices):
        LOW = "low"
        MEDIUM = "medium"
        HIGH = "high"

    class State(models.TextChoices):
        WAITING = "waiting"
        OPEN = "open"
        CLOSED = "closed"
        REJECTED = "rejected"

    seat = models.TextField()
    submitted_at = models.DateTimeField(auto_now_add=True)
    security = models.ForeignKey(Security, models.PROTECT, related_name="+")
    thesis = models.TextField()
    conviction = models.TextField(choices=Conviction)
    # In sessions, both.
    horizon = models.PositiveIntegerField()
    entry_good_for = models.PositiveIntegerField()
    # As ClickHouse's Decimal(38, 18). Postgres rounds further places away, so plans.py refuses
    # them.
    target = models.DecimalField(max_digits=38, decimal_places=18, null=True)
    stop = models.DecimalField(max_digits=38, decimal_places=18, null=True)
    replaces = models.OneToOneField("self", models.PROTECT, null=True, related_name="replaced_by")

    # The engine's. Nothing changes them yet.
    state = models.TextField(choices=State, default=State.WAITING)
    reason = models.TextField(null=True)

    class Meta:
        db_table = "trading_plan"
        constraints = [
            models.CheckConstraint(
                condition=~Q(seat="") & ~Q(thesis=""), name="trading_plan_has_a_seat_and_a_thesis"
            ),
            models.CheckConstraint(
                condition=Q(conviction__in=["low", "medium", "high"]),
                name="trading_plan_conviction",
            ),
            models.CheckConstraint(
                condition=Q(horizon__gte=1, entry_good_for__gte=1), name="trading_plan_sessions"
            ),
            models.CheckConstraint(
                condition=(Q(target__isnull=True) | Q(target__gt=0))
                & (Q(stop__isnull=True) | Q(stop__gt=0)),
                name="trading_plan_prices_above_zero",
            ),
            models.CheckConstraint(
                condition=Q(state__in=["waiting", "open", "closed"])
                | Q(state="rejected", reason__isnull=False),
                name="trading_plan_state",
            ),
        ]


class Event(models.Model):
    """One thing that happened to a plan, as the engine told it. Never changed."""

    plan = models.ForeignKey(Plan, models.PROTECT, related_name="events")
    kind = models.TextField()
    written_at = models.DateTimeField(auto_now_add=True)
    # What is said depends on the kind. A price in it is a text.
    details = models.JSONField()

    class Meta:
        db_table = "trading_event"
        constraints = [
            models.CheckConstraint(condition=~Q(kind=""), name="trading_event_has_a_kind")
        ]

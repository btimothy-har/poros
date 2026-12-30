"""Named universes, the days on which a security is in one, and the sector of a security.

Only `loading.py` writes these tables. The migration has triggers that refuse to delete a row.
"""

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q

from poros.warehouse.identity.models import Security


class Days(Func):
    """From `since`, included, to `until`, not included. Without an `until` it has no end."""

    function = "DATERANGE"
    output_field = DateRangeField()


class Universe(models.Model):
    name = models.TextField(primary_key=True)
    # The days of its first and its newest file.
    first_day = models.DateField()
    last_day = models.DateField()

    class Meta:
        db_table = "universe_universe"
        constraints = [
            models.CheckConstraint(condition=~Q(name=""), name="universe_has_a_name"),
            models.CheckConstraint(
                condition=Q(last_day__gte=F("first_day")), name="universe_days_in_order"
            ),
        ]


class Member(models.Model):
    """A security in a universe, between two market dates.

    An `until` equal to its `since` means that it never was, which is how a mistake is taken back.
    """

    universe = models.ForeignKey(Universe, models.PROTECT, related_name="members")
    security = models.ForeignKey(Security, models.PROTECT, related_name="+")
    since = models.DateField()
    until = models.DateField(null=True)
    # When Poros came to know of the start and of the end. Only a record: no reader goes by it.
    written_at = models.DateTimeField()
    until_written_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "universe_member"
        constraints = [
            models.CheckConstraint(
                condition=Q(until__isnull=True) | Q(until__gte=F("since")),
                name="universe_member_days",
            ),
            models.CheckConstraint(
                condition=Q(until__isnull=True, until_written_at__isnull=True)
                | Q(until__isnull=False, until_written_at__isnull=False),
                name="universe_member_end_is_recorded",
            ),
            ExclusionConstraint(
                name="universe_has_a_security_once",
                expressions=[
                    ("universe", RangeOperators.EQUAL),
                    ("security", RangeOperators.EQUAL),
                    (Days("since", "until"), RangeOperators.OVERLAPS),
                ],
            ),
        ]


class Sector(models.Model):
    """The sector of a security from a day on, until its next row."""

    security = models.ForeignKey(Security, models.PROTECT, related_name="+")
    sector = models.TextField()
    since = models.DateField()
    written_at = models.DateTimeField()

    class Meta:
        db_table = "universe_sector"
        constraints = [
            models.CheckConstraint(condition=~Q(sector=""), name="universe_sector_is_a_sector"),
            models.UniqueConstraint(
                fields=["security", "since"], name="universe_security_has_one_sector_a_day"
            ),
        ]

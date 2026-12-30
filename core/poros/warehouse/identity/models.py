"""The register of security IDs, as the changes in the archive add up to it.

Only `register.py` writes these tables. The migration has triggers that refuse to delete a row.
"""

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q

from poros.warehouse.identity.rule import explain


class Period(Func):
    """From `since`, included, to `until`, not included. Without an `until` it has no end."""

    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


_PERIOD = Period("since", "until")
_ENDS_AFTER_IT_STARTS = Q(until__isnull=True) | Q(until__gte=F("since"))


class Change(models.Model):
    """One file in the archive, and with it one thing that happened to the register."""

    number = models.BigIntegerField(primary_key=True)
    sha256 = models.TextField()
    kind = models.TextField()
    at = models.DateTimeField(null=True)
    reason = models.TextField(null=True)
    effects = models.JSONField()

    class Meta:
        db_table = "identity_change"


class Security(models.Model):
    """One share class. The ID is Poros's own, and is never reused or issued again."""

    id = models.BigIntegerField(primary_key=True)
    admitted_at = models.DateTimeField()

    class Meta:
        db_table = "identity_security"
        constraints = [
            models.CheckConstraint(condition=Q(id__gte=1), name="identity_security_id_from_1")
        ]


class Key(models.Model):
    """A FIGI or a CIK that a security has or had."""

    class Kind(models.TextChoices):
        FIGI = "figi"
        CIK = "cik"

    security = models.ForeignKey(Security, models.PROTECT, related_name="keys")
    kind = models.TextField(choices=Kind)
    value = models.TextField()
    since = models.DateTimeField()
    until = models.DateTimeField(null=True)

    class Meta:
        db_table = "identity_key"
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["figi", "cik"]) & ~Q(value=""), name="identity_key_is_a_key"
            ),
            models.CheckConstraint(condition=_ENDS_AFTER_IT_STARTS, name="identity_key_period"),
            ExclusionConstraint(
                name="identity_figi_has_one_security_for_good",
                expressions=[
                    ("value", RangeOperators.EQUAL),
                    ("security", RangeOperators.NOT_EQUAL),
                ],
                condition=Q(kind="figi"),
            ),
            ExclusionConstraint(
                name="identity_security_has_one_key_of_a_kind",
                expressions=[
                    ("security", RangeOperators.EQUAL),
                    ("kind", RangeOperators.EQUAL),
                    (_PERIOD, RangeOperators.OVERLAPS),
                ],
            ),
        ]


class Code(models.Model):
    """A code of the provider's that a security has or had, between two moments of capture."""

    security = models.ForeignKey(Security, models.PROTECT, related_name="codes")
    code = models.TextField()
    since = models.DateTimeField()
    until = models.DateTimeField(null=True)

    class Meta:
        db_table = "identity_code"
        constraints = [
            models.CheckConstraint(condition=~Q(code=""), name="identity_code_is_a_code"),
            models.CheckConstraint(condition=_ENDS_AFTER_IT_STARTS, name="identity_code_period"),
            ExclusionConstraint(
                name="identity_code_has_one_security",
                expressions=[
                    ("code", RangeOperators.EQUAL),
                    (_PERIOD, RangeOperators.OVERLAPS),
                ],
            ),
            ExclusionConstraint(
                name="identity_security_has_one_code",
                expressions=[
                    ("security", RangeOperators.EQUAL),
                    (_PERIOD, RangeOperators.OVERLAPS),
                ],
            ),
        ]


class Flag(models.Model):
    """What the rule could not settle. Until a person closes it, it puts the code in doubt."""

    id = models.BigIntegerField(primary_key=True)
    security = models.ForeignKey(Security, models.PROTECT, related_name="flags")
    reason = models.TextField()
    details = models.JSONField()
    since = models.DateTimeField()
    until = models.DateTimeField(null=True)
    closed_by = models.ForeignKey(Change, models.PROTECT, null=True, related_name="+")

    class Meta:
        db_table = "identity_flag"
        constraints = [
            models.CheckConstraint(condition=_ENDS_AFTER_IT_STARTS, name="identity_flag_period"),
            models.UniqueConstraint(
                fields=["security"],
                condition=Q(until__isnull=True),
                name="identity_security_has_one_standing_flag",
            ),
        ]

    def __str__(self) -> str:
        return f"Security {self.security_id}: {explain(self.reason, self.details)}"

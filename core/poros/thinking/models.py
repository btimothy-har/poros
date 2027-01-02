"""The queue of updates, what the agent did with each, its turns and every message of them, the
notes that a seat keeps, and the theses, claims and verdicts of the seats.

The waker alone writes versions, turns and messages. What a seat writes comes through the API. The
agent never opens this database.
"""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Q

from poros.trading.models import Plan
from poros.warehouse.identity.models import Security


class Version(models.Model):
    """What a seat's file said from some turn on. The migration has a trigger that refuses to change
    or delete one."""

    seat = models.TextField()
    # Counted from 1 for each seat.
    number = models.PositiveIntegerField()
    model = models.TextField()
    effort = models.TextField()
    # Whether its turns go on with one conversation.
    resume = models.BooleanField()
    prompt = models.TextField()
    # What wakes it beside a person. Nothing did before there was such a list.
    wakes_on = ArrayField(models.TextField(), default=list)
    # Whose members its theses are on. None when any company will do.
    universe = models.TextField(null=True)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "thinking_version"
        constraints = [
            models.UniqueConstraint(fields=["seat", "number"], name="thinking_version_number")
        ]


class Update(models.Model):
    """Something that a seat is to hear of. Each gets one turn.

    One that a person left waits for it. One by which the waker wakes a seat is made together with
    its turn, and says what it is for, so that nothing is given twice.
    """

    seat = models.TextField()
    text = models.TextField()
    added_at = models.DateTimeField(auto_now_add=True)
    # The day in New York on which the waker woke the seat. None for one that a person left.
    woken_on = models.DateField(null=True)
    # The claim that the seat is to rule on. None with a day is the update of that day.
    claim = models.ForeignKey("Claim", models.PROTECT, null=True, related_name="updates")

    class Meta:
        db_table = "thinking_update"
        constraints = [
            models.CheckConstraint(condition=~Q(text=""), name="thinking_update_has_a_text"),
            models.CheckConstraint(
                condition=Q(claim__isnull=True) | Q(woken_on__isnull=False),
                name="thinking_update_claim_has_a_day",
            ),
            # Those that a person left have no day, and Postgres takes any number of them.
            models.UniqueConstraint(
                fields=["seat", "woken_on"],
                condition=Q(claim__isnull=True),
                name="thinking_update_one_a_day",
            ),
            models.UniqueConstraint(
                fields=["claim", "woken_on"], name="thinking_update_claim_once_a_day"
            ),
        ]


class Conversation(models.Model):
    """What Claude Code calls a session, which is a trading day in Poros. Poros chooses the ID."""

    id = models.UUIDField(primary_key=True)
    begun_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "thinking_conversation"


class Turn(models.Model):
    """One run of the agent's program, for a seat as one version defines it."""

    class State(models.TextChoices):
        RUNNING = "running"
        ENDED = "ended"
        FAILED = "failed"

    update = models.OneToOneField(Update, models.PROTECT, related_name="turn")
    conversation = models.ForeignKey(Conversation, models.PROTECT, related_name="turns")
    version = models.ForeignKey(Version, models.PROTECT, related_name="turns")
    # SHA-256 of what the sandbox proves itself with. The pass itself is kept nowhere.
    pass_hash = models.TextField(unique=True)
    state = models.TextField(choices=State, default=State.RUNNING)
    # Of a failed turn.
    reason = models.TextField(null=True)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True)
    # As the program counts them. None when it did not get to say.
    steps = models.PositiveIntegerField(null=True)
    # What the program was given: the seat's notes or their number, and the update. Without the
    # secrets. None for a turn from before this was kept.
    given = models.TextField(null=True)

    class Meta:
        db_table = "thinking_turn"
        constraints = [
            models.UniqueConstraint(
                fields=["state"], condition=Q(state="running"), name="thinking_turn_one_at_a_time"
            ),
            models.CheckConstraint(
                condition=Q(state="running", ended_at__isnull=True, reason__isnull=True)
                | Q(state="ended", ended_at__isnull=False, reason__isnull=True)
                | Q(state="failed", ended_at__isnull=False, reason__isnull=False),
                name="thinking_turn_state",
            ),
        ]


class Message(models.Model):
    """One line that the program wrote."""

    turn = models.ForeignKey(Turn, models.PROTECT, related_name="messages")
    # Counted from 1 in each turn.
    number = models.PositiveIntegerField()
    # The line's own `type`, or `text` for one that is not a JSON object.
    kind = models.TextField()
    # As it came, but for the secrets. Not a JSON column, which refuses an escaped zero byte.
    line = models.TextField()
    arrived_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "thinking_message"
        constraints = [
            models.UniqueConstraint(fields=["turn", "number"], name="thinking_message_number")
        ]


class Submission(models.Model):
    """Which turn submitted a plan. `trading` knows nothing of turns, so it is kept here."""

    plan = models.OneToOneField(Plan, models.PROTECT, related_name="+")
    turn = models.ForeignKey(Turn, models.PROTECT, related_name="submissions")

    class Meta:
        db_table = "thinking_submission"


class Note(models.Model):
    """A short text that a seat wrote. The migration has a trigger that refuses to delete one, and
    to change one but for striking it, once."""

    seat = models.TextField()
    text = models.TextField()
    written_at = models.DateTimeField(auto_now_add=True)
    written_turn = models.ForeignKey(Turn, models.PROTECT, related_name="+")
    struck_at = models.DateTimeField(null=True)
    struck_turn = models.ForeignKey(Turn, models.PROTECT, null=True, related_name="+")
    # Why it was struck.
    reason = models.TextField(null=True)

    class Meta:
        db_table = "thinking_note"
        constraints = [
            models.CheckConstraint(
                condition=Q(struck_at__isnull=True, struck_turn__isnull=True, reason__isnull=True)
                | Q(struck_at__isnull=False, struck_turn__isnull=False, reason__isnull=False),
                name="thinking_note_struck_whole",
            )
        ]


class Lookup(models.Model):
    """One question of a seat about a company, and where its answer came from."""

    class Source(models.TextChoices):
        PROVIDER = "provider"
        ARCHIVE = "archive"

    turn = models.ForeignKey(Turn, models.PROTECT, related_name="lookups")
    # Poros's ID as the seat gave it, which can be one that nobody has.
    security = models.BigIntegerField()
    # The keys that lead to the part. None when the seat asked for the list of all.
    part = models.JSONField(null=True)
    newest = models.PositiveIntegerField(null=True)
    asked_at = models.DateTimeField()
    # None when neither was asked, or there was nothing to take from the archive.
    source = models.TextField(choices=Source, null=True)
    # The provider's call units, also of a request that failed: nobody knows whether it counted.
    units = models.PositiveIntegerField(default=0)
    # The capture's manifest, as a path in the archive.
    capture = models.TextField(null=True)
    # Why the seat did not get what it asked for. None when it did.
    reason = models.TextField(null=True)

    class Meta:
        db_table = "thinking_lookup"
        indexes = [models.Index(fields=["asked_at"], name="thinking_lookup_asked_at")]


class Thesis(models.Model):
    """What a seat believes of one company. The migration has a trigger that refuses to change or
    delete one, and the same for a claim and a verdict."""

    seat = models.TextField()
    turn = models.ForeignKey(Turn, models.PROTECT, related_name="theses")
    security = models.ForeignKey(Security, models.PROTECT, related_name="+")
    # Given by the code that checks the claims' days against it, so that both are one moment.
    written_at = models.DateTimeField()
    # What the price of that day assumed. Like the horizon None for a thesis from before both were
    # asked for.
    price_assumes = models.TextField(null=True)
    # What the seat believes instead.
    view = models.TextField()
    # What would prove the view wrong.
    wrong_if = models.TextField()
    # The day in New York by when the price should have come round to the view.
    horizon = models.DateField(null=True)
    # An earlier one of the seat about the same security. One that is replaced is not current.
    replaces = models.OneToOneField("self", models.PROTECT, null=True, related_name="replaced_by")

    class Meta:
        db_table = "thinking_thesis"
        constraints = [
            models.CheckConstraint(
                condition=~Q(seat="") & ~Q(view="") & ~Q(wrong_if=""),
                name="thinking_thesis_has_its_texts",
            ),
            models.CheckConstraint(
                condition=Q(price_assumes__isnull=True, horizon__isnull=True)
                | Q(price_assumes__isnull=False, horizon__isnull=False) & ~Q(price_assumes=""),
                name="thinking_thesis_price_and_horizon",
            ),
            # With one first thesis, and each replaced once at most, they are one line with one end:
            # the current one.
            models.UniqueConstraint(
                fields=["seat", "security"],
                condition=Q(replaces=None),
                name="thinking_thesis_one_first",
            ),
        ]


class Claim(models.Model):
    """A statement of a thesis that somebody else can check from its own words."""

    thesis = models.ForeignKey(Thesis, models.PROTECT, related_name="claims")
    statement = models.TextField()
    # A day in New York. The claim can be ruled on once it has ended.
    due = models.DateField()
    # That it comes true, as the writer sees it. A judge is never shown it.
    probability = models.DecimalField(max_digits=5, decimal_places=4)

    class Meta:
        db_table = "thinking_claim"
        # As they stand in the thesis.
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(statement=""), name="thinking_claim_has_a_statement"
            ),
            models.CheckConstraint(
                condition=Q(probability__gt=0, probability__lt=1),
                name="thinking_claim_probability",
            ),
        ]


class Verdict(models.Model):
    """What another seat found of a claim."""

    class Outcome(models.TextChoices):
        CAME_TRUE = "came_true"
        DID_NOT = "did_not"
        CANNOT_TELL = "cannot_tell"

    claim = models.OneToOneField(Claim, models.PROTECT, related_name="verdict")
    seat = models.TextField()
    turn = models.ForeignKey(Turn, models.PROTECT, related_name="verdicts")
    ruled_at = models.DateTimeField()
    outcome = models.TextField(choices=Outcome)
    evidence = models.TextField()

    class Meta:
        db_table = "thinking_verdict"
        constraints = [
            models.CheckConstraint(
                condition=~Q(seat="") & ~Q(evidence=""), name="thinking_verdict_has_its_texts"
            ),
            models.CheckConstraint(
                condition=Q(outcome__in=["came_true", "did_not", "cannot_tell"]),
                name="thinking_verdict_outcome",
            ),
        ]

"""The register of security IDs: who is admitted, what is observed, and what a person decides.

The files in the archive are the register, and the tables are what they add up to. So each function
here works out what changes, and `_record` puts that into the tables and into a file.
"""

from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Exists, F, Max, Min, OuterRef, Q, QuerySet

from poros.warehouse.identity import changes, rule
from poros.warehouse.identity.changes import Effect, to_moment, to_text
from poros.warehouse.identity.models import Change, Code, Flag, Key, Security


class RefusedError(Exception):
    """The change does not fit the register, and nothing was changed. The message says why."""


class Check(StrEnum):
    """What a code can fail. A run's record counts the refused by these names."""

    NOT_LISTED = "not_listed"
    ANOTHER_TYPE = "another_type"
    ANOTHER_EXCHANGE = "another_exchange"
    NOT_IN_MAPPING = "not_in_mapping"
    NO_FIGI = "no_figi"
    TWO_FIGIS = "two_figis"
    FIGI_ON_TWO_CODES = "figi_on_two_codes"
    FIGI_OF_ANOTHER_SECURITY = "figi_of_another_security"
    CODE_OF_ANOTHER_SECURITY = "code_of_another_security"


class NotAdmittedError(RefusedError):
    """One code is not admitted, and that says nothing of the others."""

    def __init__(self, check: Check, message: str) -> None:
        super().__init__(message)
        self.check = check


@dataclass(frozen=True)
class Newcomer:
    """Who is to be admitted: a code, with the FIGI and CIK that the mapping shows for it."""

    code: str
    figi: str | None
    cik: str | None


@dataclass(frozen=True)
class Known:
    """The moments of capture that the register knows of, each None when there is none."""

    first: datetime | None
    observed: datetime | None  # The last one observed.
    newest: datetime | None  # The last one of any change, a person's decision included.


def known() -> Known:
    """Say what the register knows, after applying the files that the database lacks."""
    with _locked():
        _catch_up()
        return Known(
            **Change.objects.aggregate(
                first=Min("at"),
                observed=Max("at", filter=Q(kind="observation")),
                newest=Max("at"),
            )
        )


def resolve(code: str, at: datetime) -> int | None:
    """Return the security that a code meant in a capture that arrived at `at`, or None.

    None also when the code was in doubt: a flag stood on the security at that moment, and no
    person has closed it.
    """
    return _trusted(at).filter(code=code).values_list("security_id", flat=True).first()


def code_of(security_id: int, at: datetime) -> str | None:
    """Return the code that a security held at `at`, or None, as when that code was in doubt."""
    return _trusted(at).filter(security=security_id).values_list("code", flat=True).first()


def _trusted(at: datetime) -> QuerySet[Code]:
    """The codes held at `at` that were not in doubt then."""
    holds = Q(since__lte=at) & (Q(until__isnull=True) | Q(until__gt=at))
    doubts = Flag.objects.filter(holds, security=OuterRef("security"), closed_by=None)
    return Code.objects.filter(holds, ~Exists(doubts))


def admit(
    code: str,
    *,
    figi: str | None,
    cik: str | None,
    at: datetime,
    since: datetime | None = None,
    reason: str | None = None,
    without_figi: bool = False,
) -> int:
    """Issue the next ID to one security, as `admit_all` does to many.

    Without a FIGI the rule cannot follow it, so that has to be asked for.
    """
    if (figi is None) != without_figi:
        raise RefusedError(
            "without a FIGI the rule cannot follow it, so that has to be asked for"
            if figi is None
            else "it has a FIGI, and was to be admitted without one"
        )
    [result] = admit_all([Newcomer(code, figi, cik)], at=at, since=since, reason=reason)
    if isinstance(result, NotAdmittedError):
        raise result
    return result


def admit_all(
    newcomers: Sequence[Newcomer],
    *,
    at: datetime,
    since: datetime | None = None,
    reason: str | None = None,
    look: bool = False,
) -> list[int | NotAdmittedError]:
    """Issue the next IDs in this order, as the capture that arrived at `at` showed the securities.

    Returns for each its ID, or why it has none. All of them are one change, so either all that fit
    are admitted or nobody is. `since` says that the codes were these securities' from an earlier
    moment on, and needs a reason. With `look` nothing is admitted, and the IDs are those that
    would be issued.
    """
    _check_moment(at)
    if since is None:
        since = at
    elif since > at:
        raise RefusedError("the code cannot start after the moment of admission")
    elif not reason:
        raise RefusedError("an earlier start needs a reason")
    if any(not new.code or new.figi == "" or new.cik == "" for new in newcomers):
        raise RefusedError("a code, FIGI or CIK is empty")
    with _writing():
        results = _issue(newcomers, since)
        effects: list[Effect] = []
        for new, security_id in zip(newcomers, results, strict=True):
            if isinstance(security_id, NotAdmittedError):
                continue
            effects.append(
                {"effect": "security_admitted", "security_id": security_id, "at": to_text(at)}
            )
            for kind, value in (("figi", new.figi), ("cik", new.cik)):
                if value is not None:
                    effects.append(_key("key_given", security_id, kind, value, since=at))
            effects.append(_code("code_opened", security_id, new.code, since=since))
        if effects and not look:
            _record("admission", at, reason, effects)
    return results


def observe(observation: rule.Observation) -> list[rule.Outcome]:
    """Run the rule on what the whole market showed at one moment, and return what followed."""
    at = observation.at
    _check_moment(at)
    with _writing():
        newest = Change.objects.aggregate(
            any=Max("at"), observed=Max("at", filter=Q(kind="observation"))
        )
        if newest["any"] and at < newest["any"]:
            raise RefusedError(f"the register already knows of {newest['any']}, which is later")
        owners = dict(Key.objects.filter(kind="figi").values_list("value", "security_id"))
        outcomes = rule.decide(_securities(), owners, observation)
        # Also when nothing follows, so that the register knows the last moment it saw.
        if outcomes or newest["observed"] != at:
            _record("observation", at, None, _effects(outcomes, at))
    return outcomes


def give_figi(
    security_id: int, figi: str, *, at: datetime, reason: str, flags: Collection[int]
) -> None:
    """Give a security a new FIGI from `at` on. The one it had stays its own for good."""
    _give_key(security_id, "figi", figi, at=at, reason=reason, flags=flags)


def give_cik(
    security_id: int, cik: str, *, at: datetime, reason: str, flags: Collection[int]
) -> None:
    """Give a security a new CIK from `at` on."""
    _give_key(security_id, "cik", cik, at=at, reason=reason, flags=flags)


def close_code(
    security_id: int, code: str, *, at: datetime, reason: str, flags: Collection[int]
) -> None:
    """End a security's code at `at`. One that has ended can be made to end earlier."""
    with _deciding(at, reason, flags) as effects:
        held = Code.objects.filter(
            Q(until__isnull=True) | Q(until__gt=at),
            security=security_id,
            code=code,
            since__lte=at,
        )
        if not held.exists():
            raise RefusedError(f"security {security_id} does not hold {code} at {at}")
        effects.append(_code("code_closed", security_id, code, until=at))


def open_code(
    security_id: int, code: str, *, at: datetime, reason: str, flags: Collection[int]
) -> None:
    """Give a security, which must have no code from `at` on, this one."""
    with _deciding(at, reason, flags) as effects:
        _check_admitted(security_id)
        if not code:
            raise RefusedError("the code is empty")
        if held := _held_from(at).filter(security=security_id).first():
            raise RefusedError(f"security {security_id} still has {held.code} after {at}")
        _check_code_is_free(code, at)
        effects.append(_code("code_opened", security_id, code, since=at))


def close_flag(flag_id: int, *, reason: str) -> None:
    """Close a flag that needs no other change."""
    with _deciding(None, reason, [flag_id]):
        pass


def rebuild() -> int:
    """Fill an empty database from the archive's files, and return the number of the last one."""
    with _locked():
        if Security.objects.exists() or Change.objects.exists():
            raise RefusedError("the database already holds a register")
        _catch_up()
        last = _last_change()
        if last is None:
            raise RefusedError(f"there is no change in {settings.ARCHIVE_DIR}")
        return last[0]


@contextmanager
def _locked() -> Iterator[None]:
    """One writer at a time. Never inside another transaction, which could undo what is on file."""
    with transaction.atomic(durable=True):
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE identity_change IN SHARE ROW EXCLUSIVE MODE")
        yield


@contextmanager
def _writing() -> Iterator[None]:
    # On its own first, so that a refusal does not undo it.
    with _locked():
        _catch_up()
    with _locked():
        _catch_up()
        yield


def _catch_up() -> None:
    """Apply the files that the database lacks: a change whose commit failed, or an old backup."""
    for change in changes.after(settings.ARCHIVE_DIR, _last_change()):
        _apply(change)


def _last_change() -> tuple[int, str] | None:
    return Change.objects.order_by("-number").values_list("number", "sha256").first()


def _record(kind: str, at: datetime | None, reason: str | None, effects: list[Effect]) -> None:
    """Make a change: in the tables first, which may refuse it, and then as a file."""
    content = changes.encode(_last_change(), kind=kind, at=at, reason=reason, effects=effects)
    change = changes.decode(content)
    _apply(change)
    # Django checks foreign keys only at the commit, which is too late for the file.
    connection.check_constraints()
    changes.write(settings.ARCHIVE_DIR, change.number, content)


def _apply(change: changes.Change) -> None:
    Change.objects.create(
        number=change.number,
        sha256=change.sha256,
        kind=change.kind,
        at=change.at,
        reason=change.reason,
        effects=change.effects,
    )
    for effect in change.effects:
        _apply_effect(change, dict(effect))


def _apply_effect(change: changes.Change, fields: dict[str, Any]) -> None:
    effect = fields.pop("effect")
    for name in ("at", "since", "until"):
        if name in fields:
            fields[name] = to_moment(fields[name])
    match effect:
        case "security_admitted":
            Security.objects.create(id=fields["security_id"], admitted_at=fields["at"])
            return
        case "key_given":
            Key.objects.create(**fields)
            return
        case "code_opened":
            Code.objects.create(**fields)
            return
        case "flag_raised":
            Flag.objects.create(id=fields.pop("flag_id"), **fields)
            return
        case "key_ended":
            until = fields.pop("until")
            changed = Key.objects.filter(**fields, until=None).update(until=until)
        case "code_closed":
            until = fields.pop("until")
            ends_later = Q(until__isnull=True) | Q(until__gt=until)
            held = Code.objects.filter(ends_later, **fields, since__lte=until)
            changed = held.update(until=until)
        case "flag_ended":
            standing = Flag.objects.filter(id=fields["flag_id"], until=None)
            changed = standing.update(until=fields["until"])
        case "flag_closed":
            is_open = Flag.objects.filter(id=fields["flag_id"], closed_by=None)
            changed = is_open.update(closed_by=change.number)
        case _:
            raise changes.ChangesError(f"change {change.number} has an unknown effect, {effect}")
    if changed != 1:
        raise changes.ChangesError(f"change {change.number}: {effect} fits {changed} rows, not 1")


def _securities() -> list[rule.Security]:
    figis = dict(Key.objects.filter(kind="figi", until=None).values_list("security_id", "value"))
    # The last one recorded, not the one that starts last: a person can take a code back and open
    # one from an earlier moment. While one is open no other can be opened, so an open one is last.
    last_codes = {code.security_id: code for code in Code.objects.order_by("id")}
    flags = {
        flag.security_id: rule.Standing(flag.id, flag.reason, flag.details)
        for flag in Flag.objects.filter(until=None)
    }
    return [
        rule.Security(
            id=security_id,
            figi=figis.get(security_id),
            code=last.code if last.until is None else None,
            last_code=last.code,
            since=last.since,
            flag=flags.get(security_id),
        )
        for security_id, last in sorted(last_codes.items())
    ]


def _effects(outcomes: list[rule.Outcome], at: datetime) -> list[Effect]:
    """Put what ends before what begins, since two securities can swap codes."""
    ending: list[Effect] = []
    beginning: list[Effect] = []
    flag_id = _next_id(Flag)
    for outcome in outcomes:
        match outcome:
            case rule.Followed(security_id, old_code, new_code):
                if old_code is not None:
                    ending.append(_code("code_closed", security_id, old_code, until=at))
                beginning.append(_code("code_opened", security_id, new_code, since=at))
            case rule.Ended(ended_id):
                ending.append({"effect": "flag_ended", "flag_id": ended_id, "until": to_text(at)})
            case rule.Raised(security_id, reason, details):
                beginning.append(
                    {
                        "effect": "flag_raised",
                        "flag_id": flag_id,
                        "security_id": security_id,
                        "reason": reason,
                        "details": details,
                        "since": to_text(at),
                    }
                )
                flag_id += 1
    return ending + beginning


@contextmanager
def _deciding(at: datetime | None, reason: str, flags: Collection[int]) -> Iterator[list[Effect]]:
    """Record a person's decision: the effects that the caller adds, and the flags it settles."""
    if at is not None:
        _check_moment(at)
    if not reason.strip():
        raise RefusedError("a decision needs a reason")
    with _writing():
        effects: list[Effect] = []
        yield effects
        for flag_id in sorted(set(flags)):
            if not Flag.objects.filter(id=flag_id, closed_by=None).exists():
                raise RefusedError(f"there is no open flag {flag_id}")
            effects.append({"effect": "flag_closed", "flag_id": flag_id})
        _record("decision", at, reason, effects)


def _give_key(
    security_id: int,
    kind: str,
    value: str,
    *,
    at: datetime,
    reason: str,
    flags: Collection[int],
) -> None:
    with _deciding(at, reason, flags) as effects:
        _check_admitted(security_id)
        if not value:
            raise RefusedError(f"the {kind} is empty")
        if kind == "figi":
            _check_figi_is_free(value, security_id=security_id)
        current = Key.objects.filter(security=security_id, kind=kind, until=None).first()
        if current:
            if current.value == value:
                raise RefusedError(f"security {security_id} already has {value}")
            if at < current.since:
                raise RefusedError(f"{current.value} was given at {current.since}, which is later")
            effects.append(_key("key_ended", security_id, kind, current.value, until=at))
        effects.append(_key("key_given", security_id, kind, value, since=at))


def _key(effect: str, security_id: int, kind: str, value: str, **moment: datetime) -> Effect:
    fields = {"effect": effect, "security_id": security_id, "kind": kind, "value": value}
    return fields | {name: to_text(at) for name, at in moment.items()}


def _code(effect: str, security_id: int, code: str, **moment: datetime) -> Effect:
    fields = {"effect": effect, "security_id": security_id, "code": code}
    return fields | {name: to_text(at) for name, at in moment.items()}


def _issue(newcomers: Sequence[Newcomer], since: datetime) -> list[int | NotAdmittedError]:
    """The next IDs for those whose FIGI and code are free. It asks once for all of them."""
    owners = _figi_owners([new.figi for new in newcomers if new.figi])
    holders = _code_holders([new.code for new in newcomers], since)
    next_id = _next_id(Security)
    results: list[int | NotAdmittedError] = []
    for new in newcomers:
        if new.figi in owners:
            message = _figi_is_taken(new.figi, owners[new.figi])
            results.append(NotAdmittedError(Check.FIGI_OF_ANOTHER_SECURITY, message))
        elif new.code in holders:
            message = _code_is_taken(holders[new.code])
            results.append(NotAdmittedError(Check.CODE_OF_ANOTHER_SECURITY, message))
        else:
            results.append(next_id)
            next_id += 1
    return results


def _next_id(model: type[Security] | type[Flag]) -> int:
    """The highest plus one. No row is ever deleted, and the lock keeps other writers out."""
    highest: int | None = model.objects.aggregate(highest=Max("id"))["highest"]
    return (highest or 0) + 1


def _held_from(at: datetime) -> Any:
    """The codes held at `at` or at any moment after it, without those that never held."""
    return Code.objects.filter(
        Q(until__isnull=True) | Q(until__gt=at) & Q(until__gt=F("since"))
    ).order_by("since")


def _check_moment(at: datetime) -> None:
    if at.tzinfo is None:
        raise RefusedError("the moment has no time zone")
    if at > datetime.now(UTC):
        raise RefusedError(f"{at} is in the future")


def _check_admitted(security_id: int) -> None:
    if not Security.objects.filter(id=security_id).exists():
        raise RefusedError(f"there is no security {security_id}")


def _check_figi_is_free(figi: str, *, security_id: int) -> None:
    owner = _figi_owners([figi]).get(figi, security_id)
    if owner != security_id:
        raise RefusedError(_figi_is_taken(figi, owner))


def _check_code_is_free(code: str, since: datetime) -> None:
    if held := _code_holders([code], since).get(code):
        raise RefusedError(_code_is_taken(held))


def _figi_owners(figis: Collection[str]) -> dict[str | None, int]:
    """The security that each of these FIGIs is or was."""
    keys = Key.objects.filter(kind="figi", value__in=figis)
    return dict(keys.values_list("value", "security_id"))


def _code_holders(codes: Collection[str], since: datetime) -> dict[str, Code]:
    """Who first holds each of these codes at `since` or at any moment after it."""
    return {held.code: held for held in _held_from(since).filter(code__in=codes).reverse()}


def _figi_is_taken(figi: str | None, owner: int) -> str:
    return f"{figi} is or was security {owner}'s"


def _code_is_taken(held: Code) -> str:
    until = f"until {held.until}" if held.until else "now"
    return f"security {held.security_id} holds {held.code} {until}"

"""Loading a member file into its universe. `references/universe.md` says how the days follow.

The first file of a universe reaches back to the day that each member was added. A later one changes
the universe from its own day on, so the answer for an earlier day stays as it was.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time

from django.db import connection, transaction
from django.db.models import F, Q, QuerySet

from poros.warehouse.identity.changes import to_text
from poros.warehouse.identity.models import Code, Flag
from poros.warehouse.identity.register import known, resolve
from poros.warehouse.universe.member_file import MemberFile, Row
from poros.warehouse.universe.models import Member, Sector, Universe


class OlderFileError(Exception):
    """The universe has a newer file already, so nothing was loaded."""


@dataclass(frozen=True)
class SectorChange:
    code: str
    security_id: int
    old: str
    new: str


@dataclass
class Loaded:
    """What a file changed. A member is given by its security ID, and a new one by its code too."""

    started: list[tuple[str, Member]] = field(default_factory=list)
    ended: list[Member] = field(default_factory=list)
    taken_back: list[Member] = field(default_factory=list)
    already_there: int = 0
    sectors_written: int = 0
    sector_changes: list[SectorChange] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)  # A code, and why.
    # Not listed any more, and still a member because a code was refused.
    kept: list[int] = field(default_factory=list)


class _RefusedError(Exception):
    pass


def load(file: MemberFile) -> Loaded:
    """Load each code that has a security, and say why the others have none."""
    known()  # So that the database has every change that the register's files have.
    now = datetime.now(UTC)
    loaded = Loaded()
    with transaction.atomic():
        with connection.cursor() as cursor:  # One writer at a time.
            cursor.execute("LOCK TABLE universe_universe IN SHARE ROW EXCLUSIVE MODE")
        universe = Universe.objects.filter(name=file.universe).first()
        if universe and file.day < universe.last_day:
            raise OlderFileError(
                f"{file.universe} has a file of {universe.last_day} already, "
                f"so one of {file.day} is too old"
            )
        listed = _securities(file, now, loaded.refused)
        if universe and loaded.refused:
            loaded.kept = _seem_gone(universe, file, listed, loaded.refused)
        if not listed:
            return loaded
        if universe is None:
            universe = Universe(name=file.universe, first_day=file.day)
        universe.last_day = file.day
        universe.save()
        _load_members(universe, listed, now, loaded)
        for security_id, row in listed.items():
            if row.sector:
                _load_sector(security_id, row, file.day, now, loaded)
    return loaded


def _securities(file: MemberFile, now: datetime, refused: dict[str, str]) -> dict[int, Row]:
    listed = {}
    for row in file.rows:
        try:
            listed[_security(row.code, file.day, now)] = row
        except _RefusedError as error:
            refused[row.code] = str(error)
    return listed


def _security(code: str, day: date, now: datetime) -> int:
    """The security that a code means now: most get their ID only after the day of the list."""
    held = _holders(code)
    security_id = resolve(code, now)
    if security_id is None:
        last = held.last()
        if last is None:
            raise _RefusedError("no security has it, so it has to be admitted first")
        if last.until is not None:
            raise _RefusedError(
                f"no security has it now. Security {last.security_id} "
                f"had it until {to_text(last.until)}"
            )
        flag = Flag.objects.get(security=last.security_id, until=None)
        raise _RefusedError(
            f"it is in doubt: flag {flag.id} is open on security {flag.security_id}"
        )
    # The list may be older than a change of hands, and then means the one that had it before.
    other = held.filter(_ended_after(day)).exclude(security=security_id).last()
    if other and other.until:
        raise _RefusedError(
            f"security {security_id} has it now, but security {other.security_id} "
            f"had it until {to_text(other.until)}, which is after the day of the list"
        )
    return security_id


def _seem_gone(
    universe: Universe, file: MemberFile, listed: dict[int, Row], refused: dict[str, str]
) -> list[int]:
    """The members that the file does not list, neither by a security nor by a refused code."""
    may_be_listed = set(listed)
    for code in refused:
        # Whoever had the code since the day of the list, or else the last one that had it.
        held = _holders(code)
        since_the_list = held.filter(Q(until__isnull=True) | _ended_after(file.day))
        may_be_listed.update(holder.security_id for holder in since_the_list or held.reverse()[:1])
    current = universe.members.filter(until=None).values_list("security_id", flat=True)
    return sorted(set(current) - may_be_listed)


def _holders(code: str) -> QuerySet[Code]:
    """Each time that a security had the code, oldest first."""
    return Code.objects.filter(code=code).exclude(until=F("since")).order_by("since")


def _ended_after(day: date) -> Q:
    return Q(until__gt=datetime.combine(day, time.min, UTC))


def _load_members(
    universe: Universe, listed: dict[int, Row], now: datetime, loaded: Loaded
) -> None:
    day = universe.last_day
    is_first = day == universe.first_day
    current = {member.security_id: member for member in universe.members.filter(until=None)}

    # One of the refused codes may be the new name of a security that seems to be gone.
    if not loaded.refused:
        for security_id in sorted(current.keys() - listed.keys()):
            _end(current[security_id], day, now, loaded, is_mistake=is_first)

    for security_id, row in listed.items():
        since = row.added if is_first else day
        member = current.get(security_id)
        if member and is_first and member.since != since:
            _end(member, day, now, loaded, is_mistake=True)
        elif member:
            loaded.already_there += 1
            continue
        new = universe.members.create(security_id=security_id, since=since, written_at=now)
        loaded.started.append((row.code, new))


def _end(member: Member, day: date, now: datetime, loaded: Loaded, *, is_mistake: bool) -> None:
    """End a member on `day`. One that a corrected first file no longer has never was a member."""
    member.until = member.since if is_mistake else day
    member.until_written_at = now
    member.save()
    # Also one that an earlier load of this same file had started.
    never_was = member.until == member.since
    (loaded.taken_back if never_was else loaded.ended).append(member)


def _load_sector(security_id: int, row: Row, day: date, now: datetime, loaded: Loaded) -> None:
    before = Sector.objects.filter(security=security_id, since__lte=day).order_by("since").last()
    if before and before.sector == row.sector:
        return
    if before:
        change = SectorChange(row.code, security_id, before.sector, row.sector)
        loaded.sector_changes.append(change)
    Sector.objects.update_or_create(
        security_id=security_id, since=day, defaults={"sector": row.sector, "written_at": now}
    )
    loaded.sectors_written += 1

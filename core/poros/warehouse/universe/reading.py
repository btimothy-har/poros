"""Who is in a universe on a day. `references/universe.md` has the same in SQL."""

from collections.abc import Collection
from datetime import date

from django.db.models import Q

from poros.warehouse.universe.models import Member, Universe


class UnknownUniverseError(LookupError):
    """There is no universe of this name. An empty answer would hide a misspelt one."""


def members(universe: str, day: date) -> set[int]:
    """Return the IDs of the securities that are in a universe on a market date."""
    found = Universe.objects.filter(name=universe).first()
    if found is None:
        raise UnknownUniverseError(f"there is no universe {universe}")
    return set(found.members.filter(_on(day)).values_list("security_id", flat=True))


def universes_of(security_ids: Collection[int], day: date) -> dict[int, list[str]]:
    """Return the universes that each of these securities is in on a market date, if any."""
    found: dict[int, list[str]] = {}
    for member in Member.objects.filter(_on(day), security__in=security_ids).order_by("universe"):
        found.setdefault(member.security_id, []).append(member.universe_id)
    return found


def _on(day: date) -> Q:
    return Q(since__lte=day) & (Q(until__isnull=True) | Q(until__gt=day))

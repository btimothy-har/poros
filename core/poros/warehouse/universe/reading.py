"""Who is in a universe on a day. `references/universe.md` has the same in SQL."""

from datetime import date

from django.db.models import Q

from poros.warehouse.universe.models import Universe


class UnknownUniverseError(LookupError):
    """There is no universe of this name. An empty answer would hide a misspelt one."""


def members(universe: str, day: date) -> set[int]:
    """Return the IDs of the securities that are in a universe on a market date."""
    found = Universe.objects.filter(name=universe).first()
    if found is None:
        raise UnknownUniverseError(f"there is no universe {universe}")
    on_the_day = Q(since__lte=day) & (Q(until__isnull=True) | Q(until__gt=day))
    return set(found.members.filter(on_the_day).values_list("security_id", flat=True))

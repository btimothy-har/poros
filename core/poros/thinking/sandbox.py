"""Where the agent's program runs. The container is not built yet, so the waker cannot start."""

from django.core.management.base import CommandError

from poros.thinking.turns import Program


def configured() -> Program:
    raise CommandError("there is no sandbox yet")


def secrets() -> list[str]:
    return []

"""The `poros` command: Django's own command runner with Poros's settings."""

import os
import sys

from django.core.management import execute_from_command_line


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "poros.project.settings")
    execute_from_command_line(sys.argv)

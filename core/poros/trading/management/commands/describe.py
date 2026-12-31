import json
from typing import Any

from django.core.management.base import BaseCommand

from poros.trading.api import api


class Command(BaseCommand):
    help = "Print the API's description, which `make api` keeps in trade/api.json."

    def handle(self, *_args: Any, **_options: Any) -> None:
        self.stdout.write(json.dumps(api.get_openapi_schema(path_prefix="/api/"), indent=2))

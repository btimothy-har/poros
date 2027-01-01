"""What holds for every answer of the pages' service."""

import re
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed

# The shapes of secrets that could be in a stored text. The service holds none of the values, so it
# cannot look for them. The waker takes the sandbox's own out before it stores a line, and this is
# behind that: an encoded secret, or one of another shape, is not found.
_SECRETS = [
    # The program's login, and a key of the model's host.
    (re.compile(rb"sk-ant-[A-Za-z0-9_-]{8,}"), b"[masked]"),
    (re.compile(rb"(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), rb"\1[masked]"),
    # A key in a URL's query, as the market data provider takes it.
    (re.compile(rb"((?:api_token|api_key|apikey|access_token)=)[^&\s\"'<\\]+"), rb"\1[masked]"),
    # A password in a URL.
    (re.compile(rb"(://[^/\s:@\"'<>]*:)[^/\s@\"'<>]+@"), rb"\1[masked]@"),
]


def masked(content: bytes) -> bytes:
    for pattern, replacement in _SECRETS:
        content = pattern.sub(replacement, content)
    return content


def guard(
    get_response: Callable[[HttpRequest], HttpResponse],
) -> Callable[[HttpRequest], HttpResponse]:
    """Only reading is answered, and the login's form. No answer holds what looks like a secret,
    and none is to be kept by a browser."""

    def answer(request: HttpRequest) -> HttpResponse:
        if request.method == "GET" or (request.method == "POST" and request.path == "/login/"):
            response = get_response(request)
        else:
            response = HttpResponseNotAllowed(["GET"])
        # Here, over the whole body, so that no page can forget it.
        response.content = masked(response.content)
        response["Cache-Control"] = "no-store"
        return response

    return answer

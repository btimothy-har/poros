"""What holds for every answer of the pages' service."""

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed

from poros.thinking.pages.secrets import masked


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
        # CommonMiddleware counted what was there before.
        if response.has_header("Content-Length"):
            response["Content-Length"] = str(len(response.content))
        response["Cache-Control"] = "no-store"
        return response

    return answer

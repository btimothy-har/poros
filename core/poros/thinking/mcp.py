"""The tools of `tools.py` as an MCP server: one address that takes one JSON-RPC message in a POST
and answers it in JSON.

It speaks the protocol's revisions that begin with `initialize`, of which a server with tools alone
needs four methods. It keeps nothing between two requests: the turn's pass says whose each is. A
client that knows the newer revision, which has no `initialize`, asks for that first, and by our 400
knows to fall back. Decision 76 says why it is written by hand.
"""

import json
from http import HTTPStatus
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse

from poros.thinking.models import Turn
from poros.thinking.tools import TOOLS, ToolError

# The newest first, which is what a client gets that asks for one we do not know.
REVISIONS = ("2025-11-25", "2025-06-18")
# JSON-RPC's own numbers.
_NO_JSON, _NO_REQUEST, _NO_METHOD, _WRONG_PARAMS = -32700, -32600, -32601, -32602


class _RefusedError(Exception):
    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def answer(request: HttpRequest, turn: Turn) -> HttpResponse:
    origin = request.headers.get("Origin")
    # Only a browser sends one. The protocol wants a strange one refused.
    if origin and urlsplit(origin).hostname not in settings.ALLOWED_HOSTS:
        return _refusal(None, _NO_REQUEST, "this Origin is not served", HTTPStatus.FORBIDDEN)
    try:
        message = json.loads(request.body)
    except (ValueError, RecursionError):
        return _refusal(None, _NO_JSON, "the body is not JSON", HTTPStatus.BAD_REQUEST)
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return _refusal(None, _NO_REQUEST, "not one request", HTTPStatus.BAD_REQUEST)
    number, method = message.get("id"), message["method"]
    revision = request.headers.get("MCP-Protocol-Version", REVISIONS[0])
    if method != "initialize" and revision not in REVISIONS:
        reason = f"this server speaks {' and '.join(REVISIONS)}"
        return _refusal(number, _NO_REQUEST, reason, HTTPStatus.BAD_REQUEST)
    if number is None:
        # A notification, such as that the client is ready. Nothing waits for one.
        return HttpResponse(status=HTTPStatus.ACCEPTED)
    try:
        result = _result(turn, method, message.get("params") or {})
    except _RefusedError as error:
        return _refusal(number, error.code, str(error), HTTPStatus.OK)
    return JsonResponse({"jsonrpc": "2.0", "id": number, "result": result})


def _result(turn: Turn, method: str, params: Any) -> dict[str, Any]:
    if not isinstance(params, dict):
        raise _RefusedError(_WRONG_PARAMS, "params is not an object")
    match method:
        case "initialize":
            asked = params.get("protocolVersion")
            return {
                "protocolVersion": asked if asked in REVISIONS else REVISIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "poros", "version": "1"},
            }
        case "ping":
            return {}
        case "tools/list":
            return {"tools": [_described(name) for name in TOOLS]}
        case "tools/call":
            return _called(turn, params.get("name"), params.get("arguments") or {})
    raise _RefusedError(_NO_METHOD, "there is no such method")


def _described(name: str) -> dict[str, Any]:
    tool = TOOLS[name]
    schema = tool.asked.model_json_schema()
    # Of the class, and so for who reads the code.
    for ours in ("title", "description"):
        schema.pop(ours, None)
    return {
        "name": name,
        "description": tool.description,
        "inputSchema": schema,
        "annotations": {"readOnlyHint": tool.only_reads},
    }


def _called(turn: Turn, name: object, arguments: object) -> dict[str, Any]:
    if not isinstance(name, str) or name not in TOOLS:
        raise _RefusedError(_WRONG_PARAMS, f"Unknown tool: {name}")
    if not isinstance(arguments, dict):
        raise _RefusedError(_WRONG_PARAMS, "arguments is not an object")
    try:
        text, failed = TOOLS[name].call(turn, arguments), False
    except ToolError as error:
        text, failed = str(error), True
    return {"content": [{"type": "text", "text": text}], "isError": failed}


def _refusal(number: object, code: int, reason: str, status: HTTPStatus) -> HttpResponse:
    error = {"code": code, "message": reason}
    return JsonResponse({"jsonrpc": "2.0", "id": number, "error": error}, status=status)

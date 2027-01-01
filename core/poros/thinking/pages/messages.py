"""A message, which is one line that the program wrote, made readable.

What the program writes is not ours and changes with its version. So nothing here fails on a line:
what cannot be read is shown as it is.
"""

import json
from dataclasses import dataclass
from typing import Any

from poros.thinking.pages.secrets import masked

# The most of a text that is shown before a click, in characters and in lines.
SHOWN_CHARACTERS = 1_500
SHOWN_LINES = 25


@dataclass(frozen=True)
class Text:
    whole: str

    @property
    def start(self) -> str:
        """What is shown before a click: all of it, when it is short."""
        return "\n".join(self.whole.split("\n")[:SHOWN_LINES])[:SHOWN_CHARACTERS]

    @property
    def cut(self) -> bool:
        return self.start != self.whole


@dataclass(frozen=True)
class Part:
    label: str
    text: Text
    error: bool = False


def text_of(value: str) -> Text:
    """A stored text, to be shown. Masked whole, before any cut: a secret that a cut goes through
    has no longer the shape that it is known by."""
    # JSON can name half of a pair of surrogates, which no page can be written with.
    return Text(masked(value.encode("utf-8", "replace")).decode("utf-8", "replace"))


def parts_of(line: str) -> list[Part]:
    """What the line says, in order."""
    try:
        return _read(json.loads(line)) or [Part("line, as it is", text_of(line))]
    except (ValueError, RecursionError):
        return [Part("line, as it is", text_of(line))]


def _read(message: Any) -> list[Part]:
    """The parts of a message of a known kind and shape, and none of another."""
    if not isinstance(message, dict):
        return []
    if message.get("type") == "result" and isinstance(message.get("result"), str):
        label = f"the end: {message.get('subtype')}"
        error = bool(message.get("is_error"))
        return [Part(label, text_of(message["result"]), error)]
    if message.get("type") not in ("assistant", "user"):
        return []
    inner = message.get("message")
    content = inner.get("content") if isinstance(inner, dict) else None
    who = "the model" if message["type"] == "assistant" else "given to the model"
    if message.get("parent_tool_use_id"):
        who = f"{who}, in a subagent"
    if isinstance(content, str):
        return [Part(who, text_of(content))]
    if not isinstance(content, list):
        return []
    return [_block(block, who) for block in content]


def _block(block: Any, who: str) -> Part:
    if isinstance(block, dict):
        kind = block.get("type")
        if kind == "text" and isinstance(block.get("text"), str):
            return Part(who, text_of(block["text"]))
        if kind == "thinking" and isinstance(block.get("thinking"), str) and block["thinking"]:
            return Part(f"{who}, thinking", text_of(block["thinking"]))
        if kind == "tool_use":
            return Part(f"tool call: {block.get('name')}", _input(block.get("input")))
        if kind == "tool_result":
            error = bool(block.get("is_error"))
            label = "tool result: an error" if error else "tool result"
            return Part(label, _result(block.get("content")), error)
    return Part(f"{who}, as it is", text_of(_json(block)))


def _input(given: Any) -> Text:
    """Each field on its own, so that a command of several lines reads as one."""
    if not isinstance(given, dict):
        return text_of(_json(given))
    return text_of(
        "\n".join(
            f"{name}: {value if isinstance(value, str) else _json(value)}"
            for name, value in given.items()
        )
    )


def _result(content: Any) -> Text:
    if isinstance(content, str):
        return text_of(content)
    if isinstance(content, list) and all(
        isinstance(block, dict) and isinstance(block.get("text"), str) for block in content
    ):
        return text_of("\n".join(block["text"] for block in content))
    return text_of(_json(content))


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)

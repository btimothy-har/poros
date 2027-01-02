"""The tools that a seat's agent is given, each with its fields and what it runs.

A tool is one entry of `TOOLS`. What its fields say here is what the agent reads, so a rule stands
on the field that it is about. The rules themselves stay where the seats' API has them too.
`mcp.py` hands the tools out.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_core import PydanticCustomError, to_json

from poros.thinking.models import Turn
from poros.thinking.notes import LONGEST_NOTE, MOST_NOTES, Kept, NoteError, notes_of, write
from poros.thinking.query import MOST_CHARACTERS, SECONDS, QueryError, ask


class ToolError(Exception):
    """The agent does not get what it asked for. The message says why, and is safe to show."""


class Input(BaseModel):
    # Strict: a number in place of a text is refused, and not made into one.
    model_config = ConfigDict(extra="forbid", strict=True)


@dataclass(frozen=True)
class Tool[Asked: Input]:
    description: str
    input: type[Asked]
    run: Callable[[Turn, Asked], str]
    only_reads: bool = False

    def call(self, turn: Turn, arguments: dict[str, Any]) -> str:
        try:
            asked = self.input.model_validate(arguments)
        except ValidationError as error:
            raise ToolError(_faults(error)) from None
        return self.run(turn, asked)


def _faults(error: ValidationError) -> str:
    """Each field that is wrong, with the reason, and not what was in it."""
    return "\n".join(
        f"{'.'.join(map(str, fault['loc']))}: {fault['msg']}" for fault in error.errors()
    )


class NotesInput(Input):
    action: Literal["write", "list"] = Field(
        description="`write` keeps a new note. `list` gives your notes, oldest first."
    )
    text: str = Field(
        "",
        description=f"With `write` only: the note, {LONGEST_NOTE:,} characters at most. It can "
        "never be changed.",
    )
    struck: bool = Field(
        default=False,
        description="With `list` only: true gives the struck notes too, with their reasons.",
    )

    @field_validator("text", "struck")
    @classmethod
    def _of_its_action(cls, value: str | bool, info: Any) -> str | bool:  # noqa: FBT001
        action = "write" if info.field_name == "text" else "list"
        if value and info.data.get("action", action) != action:
            raise PydanticCustomError("another_action", f"Only `{action}` takes it")
        return value


def _notes(turn: Turn, asked: NotesInput) -> str:
    if asked.action == "list":
        listed = notes_of(turn.version.seat, struck=asked.struck)
        return _json([Kept.from_orm(note) for note in listed])
    try:
        return _json(Kept.from_orm(write(turn, asked.text)))
    except NoteError as error:
        raise ToolError(str(error)) from None


class QueryInput(Input):
    sql: str = Field(
        description="One statement in ClickHouse's SQL, such as SELECT, SHOW TABLES FROM "
        "market_data or DESCRIBE TABLE. Without a FORMAT, the answer has a line with the columns' "
        "names and then a line for each row, separated by tabs."
    )


def _query(_turn: Turn, asked: QueryInput) -> str:
    try:
        return ask(asked.sql)
    except QueryError as error:
        raise ToolError(str(error)) from None


def _json(value: object) -> str:
    return to_json(value, indent=2).decode()


TOOLS: dict[str, Tool[Any]] = {
    "notes": Tool(
        "Your notes: short texts that you keep for your later turns. Nobody else's are here. At "
        f"most {MOST_NOTES} stand at a time.",
        NotesInput,
        _notes,
    ),
    "query": Tool(
        "Reads Poros's market data, the database `market_data` in ClickHouse. It can only read. An "
        f"answer has {MOST_CHARACTERS:,} characters at most, and one that was cut says so in its "
        f"first line. A query may take {SECONDS} seconds.",
        QueryInput,
        _query,
        only_reads=True,
    ),
}

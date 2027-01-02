"""The tools that a seat's agent is given: each door of the seats' API but the plan's, and
ClickHouse.

A tool is one entry of `TOOLS`. What the agent is told of a field stands on the field, in the schema
that the API's request has too, beside the rule that holds it. `mcp.py` hands the tools out.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from ninja import Schema
from pydantic import ConfigDict, Field, ValidationError

from poros.thinking.lookups import AT_ONCE, Found, LookupRefusedError, Question, look_up
from poros.thinking.models import Turn
from poros.thinking.notes import (
    LONGEST_NOTE,
    MOST_NOTES,
    Kept,
    NewNote,
    NoteError,
    Strike,
    notes_of,
    strike,
    write,
)
from poros.thinking.query import MOST_CHARACTERS, SECONDS, QueryError, about, ask
from poros.thinking.theses import (
    ClaimToJudge,
    NewThesis,
    OwnThesis,
    Ruled,
    Ruling,
    ThesisError,
    claim_of,
    hand_in,
    rule,
    theses_of,
)


class ToolError(Exception):
    """The agent does not get what it asked for. The message says why, and is safe to show."""


@dataclass(frozen=True)
class Tool[Asked: Schema]:
    description: str
    asked: type[Asked]
    run: Callable[[Turn, Asked], str]
    # Whether it leaves everything as it was.
    only_reads: bool = True

    def call(self, turn: Turn, arguments: dict[str, Any]) -> str:
        try:
            # Strict: a number in place of a text is refused, and not made into one.
            asked = self.asked.model_validate_json(json.dumps(arguments), strict=True)
        except ValidationError as error:
            raise ToolError(_faults(error)) from None
        try:
            return self.run(turn, asked)
        except LookupRefusedError as error:
            at = error.fetched_at
            of = f" (by the answer of {at:%Y-%m-%d %H:%M} UTC)" if at else ""
            raise ToolError(f"{error}{of}") from None
        except (NoteError, QueryError, ThesisError) as error:
            raise ToolError(str(error)) from None


def _faults(error: ValidationError) -> str:
    """Each field that is wrong, with the reason, and not what was in it."""
    return "\n".join(
        f"{'.'.join(map(str, fault['loc'])) or 'the input'}: {fault['msg']}"
        for fault in error.errors()
    )


class Input(Schema):
    model_config = ConfigDict(extra="forbid")


class Statement(Input):
    sql: str = Field(
        description="One statement in ClickHouse's SQL, such as a SELECT. Without a FORMAT the "
        "answer has a line with the columns' names and then a line for each row, with tabs between."
    )


class WhichTable(Input):
    table: str | None = Field(
        None,
        description="A table's name, such as daily_prices, for what each of its columns means. "
        "Left out, you get every table with what it holds.",
    )


class WhichNotes(Input):
    struck: bool = Field(default=False, description="True gives the struck ones too.")


class StrikeNote(Strike):
    note: int = Field(description="The note's `id`.")


class WhichTheses(Input):
    replaced: bool = Field(default=False, description="True gives the replaced ones too.")


class WhichClaim(Input):
    claim: int = Field(description="The claim's `id`.")


class RuleOnClaim(Ruling):
    claim: int = Field(description="The claim's `id`.")


def _shown(shape: type[Schema], found: object) -> str:
    """As the API's door gives it, on lines that a person can read."""
    return json.dumps(_plain(shape, found), indent=2, ensure_ascii=False)


def _all_shown(shape: type[Schema], found: Iterable[object]) -> str:
    return json.dumps([_plain(shape, one) for one in found], indent=2, ensure_ascii=False)


def _plain(shape: type[Schema], found: object) -> Any:
    return shape.from_orm(found).model_dump(mode="json")


def _look_up(turn: Turn, asked: Question) -> str:
    # On one line: a statement goes many levels deep, and the spaces would be half of the answer.
    return Found.of(look_up(turn, asked.security, asked.part, asked.newest)).model_dump_json()


TOOLS: dict[str, Tool[Any]] = {
    "query": Tool[Statement](
        "Reads Poros's market data in ClickHouse, the database `market_data`. It cannot write. An "
        f"answer has {MOST_CHARACTERS:,} characters at most, and one that was cut says so in its "
        f"first line. A query may take {SECONDS} seconds.",
        Statement,
        lambda _turn, asked: ask(asked.sql),
    ),
    "tables": Tool[WhichTable](
        "Says which tables `query` can read, what each holds and what its columns mean.",
        WhichTable,
        lambda _turn, asked: about(asked.table),
    ),
    "fundamentals": Tool[Question](
        "Looks a company up at the data provider: statements, ratios, its profile and more, as the "
        "provider has them today, so a past period shows what is said of it now. Every number is a "
        "text. A part that is too large comes as the list of its own parts. A lookup can use up a "
        f"day's budget, which all seats share, and {AT_ONCE} can be asked at once.",
        Question,
        _look_up,
    ),
    "list_theses": Tool[WhichTheses](
        "Your current theses, oldest first, each with its claims and the verdicts on them.",
        WhichTheses,
        lambda turn, asked: _all_shown(
            OwnThesis, theses_of(turn.version.seat, replaced=asked.replaced)
        ),
    ),
    "hand_in_thesis": Tool[NewThesis](
        "Hands in a thesis about one company, with its claims. It is taken whole or not at all, "
        "and then never changed or deleted. You have one current thesis about a company, and a "
        "later one takes its place.",
        NewThesis,
        lambda turn, asked: _shown(OwnThesis, hand_in(turn, asked)),
        only_reads=False,
    ),
    "list_notes": Tool[WhichNotes](
        "Your standing notes, oldest first. Nobody else's are here.",
        WhichNotes,
        lambda turn, asked: _all_shown(Kept, notes_of(turn.version.seat, struck=asked.struck)),
    ),
    "write_note": Tool[NewNote](
        f"Keeps a note for your later turns, of {LONGEST_NOTE:,} characters at most. It is never "
        f"changed, only struck. {MOST_NOTES} can stand at a time.",
        NewNote,
        lambda turn, asked: _shown(Kept, write(turn, asked.text)),
        only_reads=False,
    ),
    "strike_note": Tool[StrikeNote](
        "Strikes one of your standing notes, for good.",
        StrikeNote,
        lambda turn, asked: _shown(Kept, strike(turn, asked.note, asked.reason)),
        only_reads=False,
    ),
    "read_claim": Tool[WhichClaim](
        "One claim of any seat, as whoever rules on it gets it: the statement, the company, the "
        "day it was written, the day it is due, and the verdict if there is one.",
        WhichClaim,
        lambda _turn, asked: _shown(ClaimToJudge, claim_of(asked.claim)),
    ),
    "rule_on_claim": Tool[RuleOnClaim](
        "Rules on another seat's claim, once its due day has ended in New York. A claim gets one "
        "verdict, which is never changed.",
        RuleOnClaim,
        lambda turn, asked: _shown(Ruled, rule(turn, asked.claim, asked.outcome, asked.evidence)),
        only_reads=False,
    ),
}

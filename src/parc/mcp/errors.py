"""The structured error of the MCP tools (Task A4).

Every failure a tool can have reaches the client as a `ToolError` body, `{code, message, hint}`,
never as a stack trace, a file path or the SDK's own validation text. `code` is a `RefusalCode`
or `INVALID_ARGUMENT`; two server-side codes are added because no refusal code fits them:
`UNAVAILABLE` (a dependency the tool needs is not there: the embedding model, the rules index, the
language model) and `INTERNAL_ERROR` (anything unexpected; the detail stays in the server's log).

`to_tool_error` is the one mapping from an exception to a `ToolError`.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from parc.core import RefusalCode
from parc.data.models import RaceNotEligible
from parc.mcp.views import LapNotVisible
from parc.strategy.protocol import FutureOrPastLap

ECHO_LIMIT = 40  # the most characters of a user's text a message or hint repeats

ServerCode = Literal["INVALID_ARGUMENT", "UNAVAILABLE", "INTERNAL_ERROR"]


class ToolError(BaseModel):
    """What a tool returns on failure. `hint` is never empty: it says what to do next."""

    model_config = ConfigDict(frozen=True)

    code: RefusalCode | ServerCode
    message: str
    hint: str


class ToolFailure(Exception):  # noqa: N818 - a signal carrying a ToolError, not a fault
    """Raised inside a tool to end it with a chosen `ToolError`."""

    def __init__(self, error: ToolError):
        super().__init__(error.message)
        self.error = error


def invalid(message: str, hint: str) -> ToolFailure:
    return ToolFailure(ToolError(code="INVALID_ARGUMENT", message=message, hint=hint))


def refused(code: RefusalCode, message: str, hint: str) -> ToolFailure:
    return ToolFailure(ToolError(code=code, message=message, hint=hint))


def unavailable(message: str, hint: str) -> ToolFailure:
    return ToolFailure(ToolError(code="UNAVAILABLE", message=message, hint=hint))


# A Windows path (drive, UNC or relative with backslashes; folder names may hold spaces), a POSIX
# absolute path, or a "File ..., line N" traceback line never reaches a client.
_PATH = re.compile(
    r"""(
    \\\\(?:[^\\/'",;:*?<>|\r\n]+\\)*[^\s\\/'",;)]*
    |[A-Za-z]:[\\/](?:[^\\/'",;:*?<>|\r\n]+[\\/])*[^\s\\/'",;)]*
    |(?<![\w.\\])(?:\.{1,2}\\|[\w\-]+\\)(?:[^\\/'",;:*?<>|\r\n]+\\)*[\w.\-]+
    |(?<![\w.])/(?:[\w.\-]+/)+[\w.\-]*
    )""",
    re.VERBOSE,
)
_TRACE = re.compile(r"Traceback \(most recent call last\)|File \"[^\"]*\", line \d+")


def sanitise(text: str, limit: int = 400) -> str:
    """`text` without paths or traceback lines, on one line, at most `limit` characters."""
    text = _TRACE.sub("<trace removed>", _PATH.sub("<path>", text))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def validation_error(exc: ValidationError, tool: str) -> ToolError:
    """A pydantic validation failure as INVALID_ARGUMENT, naming each field and what is wrong
    with it (pydantic's own message, never the rejected value)."""
    problems = sorted(
        {
            f"{'.'.join(sanitise(str(p), ECHO_LIMIT) for p in err['loc']) or 'arguments'}: "
            f"{err['msg']}"
            for err in exc.errors()
        }
    )
    return ToolError(
        code="INVALID_ARGUMENT",
        message=f"The arguments of {tool} are not valid.",
        hint="Fix and call again. " + "; ".join(problems) + ". See the tool's input schema.",
    )


def to_tool_error(exc: BaseException, tool: str = "the tool") -> ToolError:
    """The `ToolError` for an exception raised while a tool ran.

    - `ToolFailure`: its own error;
    - `RaceNotEligible`: its refusal code (the race is refused at every cut, D54);
    - `LapNotVisible` (a lap not yet ended at the cut): FUTURE_LAP_BLOCKED;
    - `FutureOrPastLap` (D52) and any other `ValueError`: INVALID_ARGUMENT with a hint;
    - an unreadable dependency (a missing file): UNAVAILABLE;
    - anything else: INTERNAL_ERROR, with no detail (the server logs it).
    """
    if isinstance(exc, ToolFailure):
        return exc.error
    if isinstance(exc, RaceNotEligible):
        code = RefusalCode(exc.code)
        return ToolError(
            code=code,
            message=f"The race is refused ({code.value}); no part of it is answered.",
            hint="Pick another race. A wet, red-flagged or thin-data race is never approximated.",
        )
    if isinstance(exc, ValidationError):
        return validation_error(exc, tool)
    if isinstance(exc, LapNotVisible):
        return ToolError(
            code=RefusalCode.FUTURE_LAP_BLOCKED,
            message="A selected lap is not visible at the cut.",
            hint="Select laps that had ended by the leader's end of the largest selected lap.",
        )
    if isinstance(exc, FutureOrPastLap):
        return ToolError(
            code="INVALID_ARGUMENT",
            message=sanitise(str(exc)),
            hint="Give a stop lap after the cut and a decision lap not after the view lap.",
        )
    if isinstance(exc, ValueError):
        return ToolError(
            code="INVALID_ARGUMENT",
            message=sanitise(str(exc)) or "An argument is not valid.",
            hint="Check the arguments against the tool's input schema and the race's lap count.",
        )
    if isinstance(exc, FileNotFoundError | OSError):
        return ToolError(
            code="UNAVAILABLE",
            message="Data the tool needs is not available on this server.",
            hint="Ask the person running the server to check its data folders.",
        )
    return ToolError(
        code="INTERNAL_ERROR",
        message="The tool failed unexpectedly.",
        hint="This is a fault in the server, not in the request. Retry once; if it repeats, report it.",
    )

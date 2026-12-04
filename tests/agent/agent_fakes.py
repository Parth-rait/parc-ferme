"""Doubles of the A6 agent tests (imported as parc_agent_fakes; conftest.py loads it by path).

`InProcTools` is a `ToolClient` over the five tool bodies of `parc.mcp.tools` with the server's real
argument checks and error mapping (`to_tool_error`) and no subprocess: realistic payloads (a 200 KB
race state, a real audit). `FakeTools` returns canned payloads or errors and counts calls.
`FailingLLM` is a model that is down. No network, no model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from parc.agent.llm import ToolCallError
from parc.agent.policy import RaceScope

MONZA = "2024_monza"
SCOPE = RaceScope(race_id=MONZA, season=2024)
CLEAN_REPLY = "The figures in the data show the situation at this lap and are modelled."


@dataclass
class _Sel:
    driver: str
    lap: int


class InProcTools:
    """`ToolClient` over `parc.mcp.tools`, with the server's error mapping. `calls` records every
    call, so a test can assert that nothing was called."""

    def __init__(self, service: Any):
        self.service = service
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        from parc.mcp import tools
        from parc.mcp.errors import to_tool_error

        self.calls.append((name, dict(args)))
        try:
            if name == "compare_laps":
                sel = [_Sel(**s) for s in args["selections"]]
                return tools.compare_laps(self.service, args["race_id"], sel)
            return getattr(tools, name)(self.service, **args)
        except Exception as exc:  # noqa: BLE001 - the server maps every failure
            e = to_tool_error(exc, name)
            raise ToolCallError(str(e.code), e.message, e.hint) from exc


class FakeTools:
    """Canned payloads by tool name (a payload, or an exception to raise)."""

    def __init__(self, payloads: dict[str, Any] | None = None):
        self.payloads = dict(payloads or {})
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, dict(args)))
        out = self.payloads[name]
        if isinstance(out, Exception):
            raise out
        return out


class FailingLLM:
    """A model that is down."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        from parc.agent.llm import LLMUnavailable

        self.prompts.append(prompt)
        raise LLMUnavailable("down")

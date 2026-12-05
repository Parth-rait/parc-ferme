"""Doubles the spawned server loads by name (`--index-factory mcp_fakes:make_index`,
`--llm-factory mcp_fakes:make_llm`): a hash embedder over a tiny synthetic rules corpus and a model
that always cites one article. No network and no model; nothing here is a real FIA document."""

from __future__ import annotations

import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

REPLY = "Two different compounds must be used [Fixture Sporting Regulations, Art. 30.5]."
MID = datetime(2023, 4, 1, 14, 0, tzinfo=UTC)  # issue 2 of the fixture rules is in force


class FixedLLM:
    def __init__(self, reply: str = REPLY):
        self.reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.reply


def make_llm() -> FixedLLM:
    return FixedLLM()


class LLMUnavailable(RuntimeError):  # noqa: N818 - mirrors parc.agent.llm.LLMUnavailable
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class RaisingLLM:
    def complete(self, prompt: str) -> str:
        raise LLMUnavailable(r"the model endpoint failed at C:\secret\path Traceback (most recent)")


def make_raising_llm() -> RaisingLLM:
    return RaisingLLM()


def make_index():
    return make_index_with_starts({(2023, "2023_mid"): MID})


def make_index_with_starts(event_starts):
    import importlib.util

    # By file path: the repository root is not on sys.path (it would shadow tests/data and others).
    spec = importlib.util.spec_from_file_location(
        "parc_mcp_fia_fixtures", ROOT / "tests" / "rules" / "fia_fixtures.py"
    )
    fixtures = importlib.util.module_from_spec(spec)
    sys.modules["parc_mcp_fia_fixtures"] = fixtures
    spec.loader.exec_module(fixtures)
    HashEmbedder, three_issues = fixtures.HashEmbedder, fixtures.three_issues

    from parc.rules.index import build_index
    from parc.rules.pdfs import parse_pdfs, version_articles

    root = three_issues(Path(tempfile.mkdtemp(prefix="mcp_rules_")))
    versions = version_articles(parse_pdfs(root))
    return build_index(versions, root / "m", embedder=HashEmbedder(), event_starts=event_starts)

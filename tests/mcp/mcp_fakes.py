"""Doubles the spawned server loads by name (`--index-factory mcp_fakes:make_index`,
`--llm-factory mcp_fakes:make_llm`): a hash embedder over a tiny synthetic rules corpus and a model
that always cites one article. No network and no model; nothing here is a real FIA document."""

from __future__ import annotations

import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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


def make_index():
    from tests.rules.fia_fixtures import HashEmbedder, three_issues

    from parc.rules.index import build_index
    from parc.rules.pdfs import parse_pdfs, version_articles

    root = three_issues(Path(tempfile.mkdtemp(prefix="mcp_rules_")))
    versions = version_articles(parse_pdfs(root))
    return build_index(
        versions, root / "m", embedder=HashEmbedder(), event_starts={(2023, "2023_mid"): MID}
    )

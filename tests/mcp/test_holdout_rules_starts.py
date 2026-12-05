"""The rules index knows the 2025 race starts exactly when the holdout is open (D48).

`Service._build_index` asks `check_holdout` (no second freeze check) and skips 2025 when it
refuses; with the starts present a 2025 rules call with `event` answers as of that race, not as of
the end of the season. No network, no model."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from parc.mcp import server as server_mod
from parc.mcp import tools
from parc.mcp.server import ServerConfig, Service

sys.path.insert(0, str(Path(__file__).resolve().parent))  # mcp_fakes, beside this file

START_2025 = datetime(2025, 9, 7, 13, 0, tzinfo=UTC)
START_2024 = datetime(2024, 9, 1, 13, 0, tzinfo=UTC)
Q = "How many different compounds must be used"


@pytest.fixture
def built(monkeypatch, tmp_path):
    """Service whose `_build_index` runs for real, with the corpus, cache and embedder faked."""
    captured: dict = {}
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "manifest.yaml").write_text("x: 1\n", encoding="utf-8")
    seen_seasons: list[int] = []

    def fake_starts(season, cache_root, **_kw):
        seen_seasons.append(season)
        return {f"{season}_mid": START_2025 if season == 2025 else START_2024}

    def fake_assemble(versions, vectors, embedder, starts):
        captured["starts"] = dict(starts)
        return "index"

    monkeypatch.setattr(server_mod, "load_index_cache", lambda *_a: ([], np.zeros((0, 1))))
    monkeypatch.setattr(server_mod, "index_key", lambda *_a: "k")
    monkeypatch.setattr(server_mod, "model_identity", lambda *_a: "m")
    monkeypatch.setattr(server_mod, "FastembedEmbedder", lambda *_a: object())
    monkeypatch.setattr(server_mod, "race_starts", fake_starts)
    monkeypatch.setattr(server_mod, "assemble_index", fake_assemble)

    def make(freeze_path):
        cfg = ServerConfig(
            data_root=tmp_path, rules_root=tmp_path / "rules", freeze_path=freeze_path
        )
        return Service(cfg)

    return make, captured, seen_seasons


def test_the_index_holds_2025_starts_when_the_freeze_is_valid(built, tmp_path):
    make, captured, seen = built
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("Frozen.\n", encoding="utf-8")
    make(freeze)._build_index()
    assert captured["starts"][(2025, "2025_mid")] == START_2025
    assert captured["starts"][(2024, "2024_mid")] == START_2024


def test_the_index_skips_2025_when_the_freeze_is_missing(built, tmp_path):
    make, captured, seen = built
    make(tmp_path / "FREEZE.md")._build_index()  # no such file
    assert not any(season == 2025 for season, _ in captured["starts"])
    assert 2025 not in seen  # never even asked for its starts
    assert (2024, "2024_mid") in captured["starts"]


def test_a_valid_freeze_with_no_2025_cache_skips_only_that_season(built, tmp_path, monkeypatch):
    make, captured, seen = built

    def starts(season, cache_root, **_kw):
        if season == server_mod.HOLDOUT_SEASON:
            raise server_mod.ScheduleError("no 2025 cache")
        return {f"{season}_mid": START_2024}

    monkeypatch.setattr(server_mod, "race_starts", starts)
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("Frozen.\n", encoding="utf-8")
    make(freeze)._build_index()
    assert (2024, "2024_mid") in captured["starts"]
    assert not any(season == 2025 for season, _ in captured["starts"])


def test_a_schedule_error_for_another_season_still_fails_the_build(built, tmp_path, monkeypatch):
    make, captured, seen = built

    def starts(season, cache_root, **_kw):
        raise server_mod.ScheduleError("no cache")

    monkeypatch.setattr(server_mod, "race_starts", starts)
    with pytest.raises(server_mod.ScheduleError):
        make(tmp_path / "FREEZE.md")._build_index()


def test_a_2025_rules_call_with_event_answers_as_of_that_race(tmp_path):
    import mcp_fakes

    index = mcp_fakes.make_index_with_starts({(2025, "2025_mid"): mcp_fakes.MID})
    service = Service(
        ServerConfig(
            data_root=tmp_path,
            index_factory=lambda: index,
            llm_factory=mcp_fakes.make_llm,
        )
    )
    with_event = tools.get_rules(service, Q, 2025, "2025_mid")
    assert with_event["as_of"].startswith("2023-04-01T14:00:00")  # the start, not season end
    end_of_season = tools.get_rules(service, Q, 2025)
    assert end_of_season["as_of"].startswith("2025-12-31")


def test_a_2024_rules_answer_is_unchanged(tmp_path):
    import mcp_fakes

    service = Service(
        ServerConfig(
            data_root=tmp_path,
            index_factory=mcp_fakes.make_index,
            llm_factory=mcp_fakes.make_llm,
        )
    )
    a = tools.get_rules(service, Q, 2023, "2023_mid")
    assert a["as_of"].startswith("2023-04-01T14:00:00") and a["citations"][0]["issue"] == 2

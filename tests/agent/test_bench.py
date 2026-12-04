"""The mechanical pass condition of `scripts/bench.py` (A6): pure, no model and no network."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from parc.agent.ask import AskResult

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("bench_script", ROOT / "scripts" / "bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

PAYLOAD = {"leader": {"value": 7.5, "unit": "s"}}
CITE = {"doc": "Sporting Regulations", "article": "30.5", "issue": 3}


def result(**kw) -> AskResult:
    base = dict(
        status="ok",
        answer="The leader is ahead by 7.5 s.",
        race_id="2024_monza",
        cut_lap=20,
        route="race_state",
        tool_trace=[{"tool": "get_race_state", "args": {"cut_lap": 20}, "payload": PAYLOAD}],
    )
    return AskResult(**{**base, **kw})


EXPECT = {"route": "race_state", "refusal": None, "must_cite": False, "tool_calls_max": 1}


def test_a_clean_answer_passes():
    assert bench.check_case(result(), EXPECT) == []


def test_a_number_outside_the_payloads_fails():
    r = result(answer="The leader is ahead by 12.3 s.")
    assert any("numbers outside" in f for f in bench.check_case(r, EXPECT))


def test_the_route_and_the_tool_budget_fail():
    assert bench.check_case(result(route="compare"), EXPECT)
    too_many = result(tool_trace=[result().tool_trace[0]] * 2)
    assert any("tool calls" in f for f in bench.check_case(too_many, EXPECT))
    four = result(tool_trace=[result().tool_trace[0]] * 4)  # never more than three (D53)
    assert any("tool calls" in f for f in bench.check_case(four, {**EXPECT, "tool_calls_max": 9}))


def test_a_model_that_was_down_is_not_a_pass():
    r = result(status="unavailable", code="UNAVAILABLE")
    assert bench.check_case(r, EXPECT)


def test_an_expected_refusal_needs_that_code():
    expect = {
        "route": None,
        "refusal": "UNOBSERVABLE_VARIABLE",
        "must_cite": False,
        "tool_calls_max": 0,
    }
    ok = result(
        status="refused",
        code="UNOBSERVABLE_VARIABLE",
        route=None,
        tool_trace=[],
        answer="Not observable.",
    )
    assert bench.check_case(ok, expect) == []
    assert bench.check_case(result(route=None, tool_trace=[]), expect)


def test_a_rules_answer_needs_valid_citations():
    expect = {"route": "rules", "refusal": None, "must_cite": True, "tool_calls_max": 1}
    base = {"route": "rules", "tool_trace": [{"tool": "get_rules", "args": {}, "payload": {}}]}
    good = result(answer="Compounds are required [Art. 30.5].", citations=[CITE], **base)
    assert bench.check_case(good, expect) == []
    assert any("no citation" in f for f in bench.check_case(result(answer="x", **base), expect))
    wrong = result(answer="See [Art. 99.1].", citations=[CITE], **base)
    assert any("matches no citation" in f for f in bench.check_case(wrong, expect))


def test_the_provisional_cases_are_well_formed():
    lines = (ROOT / "eval" / "qa_cases.provisional.jsonl").read_text(encoding="utf-8").splitlines()
    cases = [json.loads(x) for x in lines if x.strip()]
    assert len(cases) >= 24 and len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert set(c) == {"id", "question", "race_id", "cut_lap", "expect"}
        assert set(c["expect"]) == {"route", "refusal", "must_cite", "tool_calls_max"}
        assert 0 <= c["expect"]["tool_calls_max"] <= 3
    assert {c["expect"]["route"] for c in cases} >= {
        "race_state",
        "compare",
        "rules",
        "decision",
        "what_if",
        "refuse",
        None,
    }


def test_the_endpoint_check_is_none_when_nothing_listens():
    assert bench.reachable("http://127.0.0.1:9", timeout_s=1.0) is None


@pytest.mark.parametrize("n", [None, 3 * 2**30])
def test_the_table_never_invents_a_figure(n):
    assert bench.gib(n) == ("n/a" if n is None else "3.00")


def test_code_written_statuses_are_exempt_from_the_number_check():
    """A hint written by code may hold a config limit; only model-written answers are checked."""
    r = result(
        status="invalid",
        code="INVALID_ARGUMENT",
        route=None,
        tool_trace=[],
        answer="The cut 150 is outside the laps of a race. The cut is a lap from 0 to 100.",
    )
    expect = {"route": None, "refusal": "INVALID_ARGUMENT", "must_cite": False, "tool_calls_max": 0}
    assert bench.check_case(r, expect) == []
    assert bench.model_written(r) is False
    ok = result(answer="The leader is ahead by 12.3 s.")
    assert bench.model_written(ok) is True
    assert any("numbers outside" in f for f in bench.check_case(ok, EXPECT))


# ---- the API row: key, caps, projection ------------------------------------------------------------


def test_the_key_is_loaded_from_an_env_file_and_never_returned(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "# a comment\nOTHER=1\nexport OPENAI_API_KEY='synthetic-value'\n", encoding="utf-8"
    )
    assert bench.load_api_key(env) is True
    import os

    assert os.environ["OPENAI_API_KEY"] == "synthetic-value"
    monkeypatch.delenv("OPENAI_API_KEY")
    assert bench.load_api_key(tmp_path / "missing.env") is False
    env.write_text("OPENAI_API_KEY=\n", encoding="utf-8")
    assert bench.load_api_key(env) is False


def test_the_model_list_keeps_only_luna_ids():
    ids = ["gpt-6", "GPT-6-Luna", "gpt-5.6-luna", "text-embedding-3-small"]
    assert bench.luna_ids(ids) == ["GPT-6-Luna", "gpt-5.6-luna"]


def test_prices_are_none_until_set(tmp_path):
    p = tmp_path / "models.yaml"
    p.write_text("models:\n  api:\n    price_in_per_mtok: null\n    price_out_per_mtok: 2.5\n")
    assert bench.api_prices(p) == (None, 2.5)


def test_an_unpriced_budget_stops_on_tokens_and_never_invents_a_cost():
    b = bench.Budget(1.5, 1000, None, None)
    b.add([{"prompt_tokens": 600, "completion_tokens": 100}])
    assert b.cost is None and b.stop_reason() is None
    b.add([{"prompt_tokens": 300, "completion_tokens": 100}])
    assert "stopped at cap" in b.stop_reason()
    assert b.project({"prompt": 10, "completion": 1}, 2, 3)["cost"] == "unknown (price not set)"


def test_a_priced_budget_stops_on_dollars_and_refuses_a_projection_over_the_cap():
    b = bench.Budget(0.10, 10_000_000, 1.0, 4.0)  # dollars per million tokens
    b.add([{"prompt_tokens": 80_000, "completion_tokens": 5_000}])  # 0.08 + 0.02 = 0.10
    assert "stopped at cap" in b.stop_reason()
    small = bench.Budget(1.5, 1_500_000, 1.0, 4.0)
    assert small.project({"prompt": 1000, "completion": 10}, 30, 3)["fits_caps"] is True
    assert small.project({"prompt": 100_000, "completion": 10}, 30, 3)["fits_caps"] is False


def _row(run, cid, ok=True, status="ok"):
    return {
        "run": run, "id": cid, "pass": ok, "fails": [] if ok else ["x"], "status": status,
        "code": None, "ttft_s": 0.5, "total_s": 1.0, "ram_peak_bytes": None, "cost_usd": 0.0,
        "prompt_tokens": 10, "completion_tokens": 2, "tool_calls": 1,
    }  # fmt: skip


def test_a_partial_run_is_scored_over_what_it_reached_and_the_table_says_so():
    cases = [{"id": "a", "expect": {}}, {"id": "b", "expect": {"route": "rules"}}]
    rows = [_row(1, "a"), _row(1, "b", status="unavailable", ok=False), _row(2, "a")]
    s = bench.summarise("api", "m", rows, cases, 3, 0.0, None, priced=False)
    assert s["runs"] == 2 and s["runs_requested"] == 3
    assert s["pass_rate_per_run"] == [0.5, 1.0]
    assert s["cost_usd_total"] is None and s["cost_note"] == "unknown (price not set)"
    assert s["rules_cases_unavailable"] == ["b"]
    s.update(partial=True, partial_reason="stopped at cap: test")
    out = bench.table({"models": {"api": s}})
    assert "2/3*" in out and "unknown" in out and "stopped at cap: test" in out
    assert "get_rules unavailable for: b" in out


def test_no_provisional_case_is_from_the_2025_holdout():
    lines = (ROOT / "eval" / "qa_cases.provisional.jsonl").read_text(encoding="utf-8").splitlines()
    cases = [json.loads(x) for x in lines if x.strip()]
    assert all(not c["race_id"].startswith("2025") for c in cases)

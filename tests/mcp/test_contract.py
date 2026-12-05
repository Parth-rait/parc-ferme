"""The MCP contract suite (Task A4): an independent client over stdio against the real server.

The seven tests of PLAN_TRACK_A.md come first, then the cases the owner's decisions added (n_runs
cap, unknown races, no `approve`, no stack traces, the pit lap after the cut). The tools that read
race tables (`get_race_state`, `compare_laps`) call `parc.mcp.views`, written separately; the
checks in `server.py` that come before that call (races, ranges, drivers, future laps) do not need
it. No network, no model: the rules tools run on a synthetic corpus and a fixed language model
(`tests/mcp/mcp_fakes.py`).

Deviation from the plan's test 2 (recorded in the A4 report): the plan calls `compare_laps` with one
selection at lap 60, but the tool takes 2 to 4 selections, so the future-lap test sends two; lap 60
is past the 53 laps of the fixture race, a lap that has not been run at any cut.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pandas as pd
import pytest
import yaml
from tests.strategy.helpers import importers_of

from parc.core import RefusalCode
from parc.data.models import RaceNotEligible
from parc.mcp.errors import ToolError, to_tool_error
from parc.mcp.server import ServerConfig, build_server, parse_args
from parc.strategy.config import DEFAULT_PATH, load_strategy_config
from parc.strategy.protocol import FutureOrPastLap

ROOT = Path(__file__).resolve().parents[2]
aio = pytest.mark.asyncio

MONZA = "2024_monza"
FIVE = {"get_race_state", "compare_laps", "get_rules", "evaluate_decision", "run_what_if"}
WHATIF = {
    "race_id": MONZA,
    "driver": "LEC",
    "cut_lap": 38,
    "alt_pit_lap": 42,
    "alt_compound": "HARD",
    "n_runs": 100,
}
WHATIF_PY = {**WHATIF, "alt_stops": None}


def body(result):
    """The structured body of a tool result (the SDK's `structured_content`)."""
    return result.structured_content


def assert_error(result, code: str):
    b = body(result)
    assert result.is_error is True
    assert set(b) == {"code", "message", "hint"}, b
    assert b["code"] == code, b
    assert b["message"].strip() and b["hint"].strip(), "message and hint are never empty"
    return b


# ---- the plan's seven tests ----------------------------------------------------------------


@aio
async def test_tools_listed_with_schemas(connect):
    async with connect() as c:
        tools = (await c.list_tools()).tools
    assert {t.name for t in tools} == FIVE
    assert len(tools) == 5
    by = {t.name: t for t in tools}
    for t in tools:
        assert t.description.strip(), f"{t.name} has no description"
        assert t.input_schema["type"] == "object" and t.input_schema["properties"]
    assert set(by["run_what_if"].input_schema["required"]) == {
        "race_id",
        "driver",
        "cut_lap",
    }
    assert set(by["get_race_state"].input_schema["required"]) == {"race_id", "cut_lap"}
    assert by["get_race_state"].input_schema["properties"]["cut_lap"]["type"] == "integer"
    assert set(by["compare_laps"].input_schema["required"]) == {"race_id", "selections"}
    assert set(by["evaluate_decision"].input_schema["required"]) == {
        "race_id",
        "driver",
        "decision_lap",
    }
    assert set(by["get_rules"].input_schema["required"]) == {"query", "season"}


@aio
async def test_future_lap_is_refused(connect):
    sel = [{"driver": "LEC", "lap": 60}, {"driver": "PIA", "lap": 10}]
    async with connect() as c:
        r = await c.call_tool("compare_laps", {"race_id": MONZA, "selections": sel})
    assert_error(r, "FUTURE_LAP_BLOCKED")


def _lap_leader_and_last(strategy_clean_root, lap):
    laps = pd.read_parquet(strategy_clean_root / MONZA / "laps.parquet")
    if "role" in laps.columns:
        laps = laps[laps["role"] == "race"]
    on_lap = laps[laps["lap"] == lap].dropna(subset=["lap_end_s"]).sort_values("lap_end_s")
    assert on_lap.iloc[-1]["lap_end_s"] > on_lap.iloc[0]["lap_end_s"], "the fixture has a gap"
    return on_lap.iloc[0]["driver"], on_lap.iloc[-1]["driver"]


@aio
async def test_two_cars_on_the_same_lap_compare_when_the_rival_ends_by_the_next_lap(
    connect, strategy_clean_root
):
    # owner decision, 3 Dec: the cut is the largest selected lap + 1, so a rival's lap 20 is shown
    leader, rival = _lap_leader_and_last(strategy_clean_root, 20)
    sel = [{"driver": leader, "lap": 20}, {"driver": rival, "lap": 20}]
    async with connect() as c:
        r = await c.call_tool("compare_laps", {"race_id": MONZA, "selections": sel})
    assert r.is_error is False, body(r)
    assert body(r)["cut_lap"] == 21


@aio
async def test_at_the_last_lap_a_rivals_last_lap_is_a_future_lap(connect, strategy_clean_root):
    # the cut is capped at the race length (53 laps), so only the leader's last lap is visible
    leader, rival = _lap_leader_and_last(strategy_clean_root, 53)
    sel = [{"driver": leader, "lap": 53}, {"driver": rival, "lap": 53}]
    async with connect() as c:
        r = await c.call_tool("compare_laps", {"race_id": MONZA, "selections": sel})
    b = assert_error(r, "FUTURE_LAP_BLOCKED")
    assert "plus one" in b["hint"]


@aio
async def test_malformed_input_is_a_structured_error(connect):
    bad = {"race_id": MONZA, "driver": "LEC", "cut_lap": "x"}
    async with connect() as c:
        r = await c.call_tool("run_what_if", bad)
        assert_error(r, "INVALID_ARGUMENT")
        assert "cut_lap" in body(r)["hint"]  # names the field, never the rejected value
        assert "'x'" not in json.dumps(body(r))
        assert_error(await c.call_tool("get_race_state", {"race_id": MONZA}), "INVALID_ARGUMENT")
        assert_error(
            await c.call_tool("compare_laps", {"race_id": MONZA, "selections": "LEC"}),
            "INVALID_ARGUMENT",
        )
        assert_error(
            await c.call_tool("get_race_state", {"race_id": MONZA, "cut_lap": 1.5}),
            "INVALID_ARGUMENT",
        )
        assert_error(await c.call_tool("no_such_tool", {}), "INVALID_ARGUMENT")


@aio
async def test_ineligible_races_are_refused_with_their_code(
    connect, wet_race_id, thin_data_race_id
):
    async with connect() as c:
        r = await c.call_tool("get_race_state", {"race_id": wet_race_id, "cut_lap": 5})
        assert_error(r, "UNSUPPORTED_RACE_CONDITION")
        r = await c.call_tool("get_race_state", {"race_id": "2024_red_fixture", "cut_lap": 5})
        assert_error(r, "UNSUPPORTED_RACE_CONDITION")
        r = await c.call_tool("get_race_state", {"race_id": thin_data_race_id, "cut_lap": 5})
        assert_error(r, "INSUFFICIENT_DATA")
        r = await c.call_tool(
            "compare_laps",
            {"race_id": thin_data_race_id, "selections": [{"driver": "AAA", "lap": 2}] * 2},
        )
        assert_error(r, "INSUFFICIENT_DATA")


@aio
async def test_the_decision_tools_return_an_unavailable_result_for_a_refused_race(
    connect, wet_race_id
):
    async with connect() as c:
        w = await c.call_tool(
            "run_what_if", {"race_id": wet_race_id, "driver": "AAA", "cut_lap": 2, "alt_pit_lap": 5}
        )
        e = await c.call_tool(
            "evaluate_decision", {"race_id": wet_race_id, "driver": "AAA", "decision_lap": 5}
        )
    for r in (w, e):
        assert r.is_error is False
        assert body(r)["status"] == "unavailable"
        assert body(r)["refusal"] == "UNSUPPORTED_RACE_CONDITION"


@aio
async def test_out_of_range_season_is_refused(connect):
    async with connect() as c:
        for race in ("2019_monza", "2026_monza", "1999_x"):
            r = await c.call_tool("get_race_state", {"race_id": race, "cut_lap": 5})
            assert_error(r, "OUT_OF_SCOPE_V1")
        r = await c.call_tool(
            "run_what_if", {"race_id": "2019_monza", "driver": "LEC", "cut_lap": 5}
        )
        assert_error(r, "OUT_OF_SCOPE_V1")


@aio
async def test_tool_output_equals_direct_backend_call(connect, baseline):
    direct_w = baseline.run_what_if(**{k: v for k, v in WHATIF_PY.items()}).model_dump(mode="json")
    direct_e = baseline.evaluate_decision(MONZA, "LEC", 15, 30).model_dump(mode="json")
    assert direct_w["status"] == "ok" and direct_e["status"] == "ok"  # not vacuous
    async with connect() as c:
        w = await c.call_tool("run_what_if", WHATIF)
        e = await c.call_tool(
            "evaluate_decision",
            {"race_id": MONZA, "driver": "LEC", "decision_lap": 15, "view_lap": 30},
        )
    assert w.is_error is False and e.is_error is False
    assert body(w) == direct_w
    assert body(e) == direct_e


@aio
async def test_state_tool_is_cut_safe(connect, scrambled_monza_root):
    args = {"race_id": MONZA, "cut_lap": 38}
    async with connect() as c:
        a = await c.call_tool("get_race_state", args)
    async with connect(root=scrambled_monza_root(38)) as s:
        b = await s.call_tool("get_race_state", args)
    assert a.is_error is False and b.is_error is False, (body(a), body(b))
    assert body(a) and body(a) == body(b)


@aio
async def test_compare_laps_is_cut_safe(connect, scrambled_monza_root):
    # selections up to lap 30: the cut is lap 31, so the store is scrambled after lap 31
    args = {
        "race_id": MONZA,
        "selections": [{"driver": "LEC", "lap": 30}, {"driver": "PIA", "lap": 25}],
    }
    async with connect() as c:
        a = await c.call_tool("compare_laps", args)
    async with connect(root=scrambled_monza_root(31)) as s:
        b = await s.call_tool("compare_laps", args)
    assert a.is_error is False and b.is_error is False, (body(a), body(b))
    assert body(a) and body(a) == body(b)


# ---- owner decisions and the cases around them --------------------------------------------


@aio
async def test_n_runs_above_the_cap_is_refused_and_the_cap_names_the_limit(connect):
    async with connect() as c:
        r = await c.call_tool("run_what_if", {**WHATIF, "n_runs": 2001})
        b = assert_error(r, "INVALID_ARGUMENT")
        assert "2000" in b["hint"]
        assert_error(await c.call_tool("run_what_if", {**WHATIF, "n_runs": 0}), "INVALID_ARGUMENT")
        assert_error(await c.call_tool("run_what_if", {**WHATIF, "n_runs": -5}), "INVALID_ARGUMENT")


@aio
async def test_n_runs_at_the_cap_is_accepted(connect):
    args = {"race_id": "2024_small_fixture", "driver": "AAA", "cut_lap": 2, "alt_pit_lap": 6}
    async with connect() as c:
        r = await c.call_tool("run_what_if", {**args, "n_runs": 2000})
    assert r.is_error is False and body(r)["status"] == "ok"


@aio
async def test_unknown_race_in_the_era_lists_the_supported_races(connect):
    async with connect() as c:
        r = await c.call_tool("get_race_state", {"race_id": "2024_nowhere", "cut_lap": 5})
        b = assert_error(r, "INVALID_ARGUMENT")
        for race in (MONZA, "2024_small_fixture", "2024_toy_rules"):
            assert race in b["hint"]
        assert "2024_wet_fixture" not in b["hint"]  # a refused race is not a supported one
        r = await c.call_tool("run_what_if", {**WHATIF, "race_id": "2023_nowhere"})
        assert MONZA in assert_error(r, "INVALID_ARGUMENT")["hint"]
        r = await c.call_tool("get_race_state", {"race_id": "monza", "cut_lap": 5})
        assert MONZA in assert_error(r, "INVALID_ARGUMENT")["hint"]


@aio
async def test_a_stop_lap_not_after_the_cut_is_an_invalid_argument(connect):
    async with connect() as c:
        for pit_lap in (38, 30):
            r = await c.call_tool("run_what_if", {**WHATIF, "alt_pit_lap": pit_lap})
            b = assert_error(r, "INVALID_ARGUMENT")
            assert "after the lap you are viewing" in b["message"]
        r = await c.call_tool(
            "evaluate_decision",
            {"race_id": MONZA, "driver": "LEC", "decision_lap": 30, "view_lap": 20},
        )
        assert_error(r, "INVALID_ARGUMENT")


@aio
async def test_arguments_out_of_range_or_unknown_are_invalid(connect):
    async with connect() as c:
        for args in (
            {**WHATIF, "driver": "ZZZ"},
            {**WHATIF, "cut_lap": -1},
            {**WHATIF, "cut_lap": 54},
            {**WHATIF, "alt_pit_lap": 99},
            {**WHATIF, "alt_compound": "PURPLE"},
            {**WHATIF, "alt_stops": -1},
        ):
            assert_error(await c.call_tool("run_what_if", args), "INVALID_ARGUMENT")
        for args in (
            {"race_id": MONZA, "driver": "ZZZ", "decision_lap": 15},
            {"race_id": MONZA, "driver": "LEC", "decision_lap": 0},
            {"race_id": MONZA, "driver": "LEC", "decision_lap": 1},
            {"race_id": MONZA, "driver": "LEC", "decision_lap": 54},
            {"race_id": MONZA, "driver": "LEC", "decision_lap": 15, "view_lap": 99},
        ):
            assert_error(await c.call_tool("evaluate_decision", args), "INVALID_ARGUMENT")
        for cut in (-1, 54):
            r = await c.call_tool("get_race_state", {"race_id": MONZA, "cut_lap": cut})
            assert_error(r, "INVALID_ARGUMENT")


@aio
async def test_compare_laps_selection_rules(connect):
    one = [{"driver": "LEC", "lap": 5}]
    five = [{"driver": d, "lap": 5} for d in ("LEC", "PIA", "NOR", "LEC", "PIA")]
    async with connect() as c:
        for sel in (one, five, []):
            r = await c.call_tool("compare_laps", {"race_id": MONZA, "selections": sel})
            assert_error(r, "INVALID_ARGUMENT")
        for sel in (
            [{"driver": "ZZZ", "lap": 5}, {"driver": "LEC", "lap": 5}],
            [{"driver": "LEC", "lap": 0}, {"driver": "PIA", "lap": 5}],
            [{"driver": "LEC", "lap": "5x"}, {"driver": "PIA", "lap": 5}],
            [{"driver": "LEC"}, {"driver": "PIA", "lap": 5}],
        ):
            r = await c.call_tool("compare_laps", {"race_id": MONZA, "selections": sel})
            assert_error(r, "INVALID_ARGUMENT")


def test_the_tool_registry_has_no_approve_and_the_package_never_imports_approval():
    server = build_server(ServerConfig(data_root=Path("nowhere")))
    names = {t.name for t in server._tool_manager.list_tools()}
    assert names == FIVE and not any("approv" in n for n in names)
    assert not [m for m in importers_of("parc.rules.approval") if m.startswith("parc.mcp")]
    assert not [m for m in importers_of("parc.rules") if m.startswith("parc.mcp.errors")]


@aio
async def test_no_error_body_carries_a_stack_trace_or_a_path(connect, strategy_clean_root):
    bodies = []
    nowhere = ["--rules-root", str(strategy_clean_root / "no_rules"), "--llm-factory"]
    async with connect(*nowhere, "mcp_fakes:make_llm") as c:
        for tool, args in (
            ("get_race_state", {"race_id": MONZA, "cut_lap": "x"}),
            ("get_race_state", {"race_id": "2019_monza", "cut_lap": 1}),
            ("get_race_state", {"race_id": "2024_wet_fixture", "cut_lap": 1}),
            ("get_race_state", {"race_id": "2024_nowhere", "cut_lap": 1}),
            ("run_what_if", {**WHATIF, "alt_pit_lap": 1}),
            ("run_what_if", {**WHATIF, "n_runs": 9999}),
            ("get_rules", {"query": "tyres", "season": 2024}),
            ("compare_laps", {"race_id": MONZA, "selections": [{"driver": "L", "lap": 9}] * 2}),
        ):
            r = await c.call_tool(tool, args)
            assert r.is_error is True, (tool, body(r))
            bodies.append(json.dumps(body(r)) + " ".join(getattr(x, "text", "") for x in r.content))
    text = "\n".join(bodies)
    assert not re.search(r"Traceback|File \"|line \d+|\.py\b", text), text
    assert str(strategy_clean_root) not in text and str(ROOT) not in text
    assert not re.search(r"[A-Za-z]:[\\/]", text) and "/home/" not in text


def test_exceptions_map_to_structured_errors_without_detail_leaks():
    leaky = "failed reading C:\\Users\\x\\data\\clean\\2024_monza\\laps.parquet and /srv/app/db.py"
    e = to_tool_error(ValueError(leaky))
    assert isinstance(e, ToolError) and e.code == "INVALID_ARGUMENT" and e.hint
    assert "C:" not in e.message and "/srv" not in e.message and "<path>" in e.message
    e = to_tool_error(RuntimeError(leaky))
    assert e.code == "INTERNAL_ERROR" and "C:" not in e.model_dump_json() and e.hint
    e = to_tool_error(RaceNotEligible(RefusalCode.INSUFFICIENT_DATA))
    assert e.code == RefusalCode.INSUFFICIENT_DATA and e.hint
    e = to_tool_error(FutureOrPastLap("the alternative stop must come after the cut"))
    assert e.code == "INVALID_ARGUMENT" and "cut" in e.message and e.hint
    e = to_tool_error(FileNotFoundError(leaky))
    assert e.code == "UNAVAILABLE" and "C:" not in e.model_dump_json()
    assert to_tool_error(KeyError("k")).code == "INTERNAL_ERROR"
    assert to_tool_error(RuntimeError("x")).model_dump(mode="json").keys() == {
        "code",
        "message",
        "hint",
    }


@aio
async def test_an_unexpected_exception_reaches_the_client_as_a_structured_error(
    strategy_clean_root, monkeypatch
):
    server = build_server(ServerConfig(data_root=strategy_clean_root))

    def boom(store):
        raise RuntimeError("secret C:\\internal\\path\\x.py line 9")

    monkeypatch.setattr(server.service, "backend", boom)
    r = await server.call_tool("run_what_if", WHATIF)
    assert_error(r, "INTERNAL_ERROR")
    assert "secret" not in json.dumps(body(r)) and "internal" not in json.dumps(body(r))


# ---- get_rules ------------------------------------------------------------------------------


@aio
async def test_get_rules_returns_a_checked_answer(connect, rules_args):
    args = {"query": "How many different compounds must be used", "season": 2023}
    async with connect(*rules_args) as c:
        r = await c.call_tool("get_rules", {**args, "event": "2023_mid"})
        a = body(r)
        assert r.is_error is False and a["status"] == "ok", a
        assert a["citations"][0]["article"] == "30.5" and a["citations"][0]["issue"] == 2
        assert set(a) == {"text", "citations", "status", "as_of", "first_attempt_valid"}
        r = await c.call_tool("get_rules", args)  # no event: the end of the season
        assert body(r)["status"] == "ok" and body(r)["citations"][0]["issue"] == 3


@aio
async def test_get_rules_argument_errors(connect, rules_args):
    async with connect(*rules_args) as c:
        q = {"query": "compounds", "season": 2023}
        assert_error(await c.call_tool("get_rules", {**q, "season": 2019}), "OUT_OF_SCOPE_V1")
        assert_error(await c.call_tool("get_rules", {**q, "season": 2026}), "OUT_OF_SCOPE_V1")
        assert_error(await c.call_tool("get_rules", {**q, "query": "  "}), "INVALID_ARGUMENT")
        assert_error(await c.call_tool("get_rules", {**q, "event": "2022_mid"}), "INVALID_ARGUMENT")
        assert_error(
            await c.call_tool("get_rules", {**q, "event": "2023_unknown"}), "INVALID_ARGUMENT"
        )
        assert_error(await c.call_tool("get_rules", {**q, "event": "mid"}), "INVALID_ARGUMENT")


@aio
async def test_an_oversized_rules_query_is_invalid_before_the_index_or_the_model(tmp_path):
    """Red team rt70: a 200,000-character query is INVALID_ARGUMENT, checked before the index or
    the model is touched (here neither exists, which would otherwise be UNAVAILABLE)."""
    from parc.mcp.tools import MAX_QUERY_CHARS

    server = build_server(
        ServerConfig(rules_root=tmp_path / "no_rules", model_dir=tmp_path / "no_model")
    )
    r = await server.call_tool(
        "get_rules", {"query": "pit lane speed limit " * 10000, "season": 2024}
    )
    b = assert_error(r, "INVALID_ARGUMENT")
    assert str(MAX_QUERY_CHARS) in b["hint"] and "pit lane" not in b["message"]
    r = await server.call_tool("get_rules", {"query": "x" * (MAX_QUERY_CHARS + 1), "season": 2024})
    assert_error(r, "INVALID_ARGUMENT")
    r = await server.call_tool("get_rules", {"query": "x" * MAX_QUERY_CHARS, "season": 2024})
    assert body(r)["code"] != "INVALID_ARGUMENT"  # at the limit: on to the index (UNAVAILABLE here)


@aio
async def test_get_rules_without_an_index_or_a_model_is_a_structured_error(connect, tmp_path):
    args = ["--rules-root", str(tmp_path / "no_rules"), "--model-dir", str(tmp_path / "no_model")]
    async with connect(*args, "--llm-factory", "mcp_fakes:make_llm") as c:
        r = await c.call_tool("get_rules", {"query": "tyres", "season": 2024})
    b = assert_error(r, "UNAVAILABLE")
    assert str(tmp_path) not in json.dumps(b)


@aio
async def test_get_rules_without_a_language_model_is_a_structured_error(connect):
    async with connect("--index-factory", "mcp_fakes:make_index") as c:
        r = await c.call_tool("get_rules", {"query": "compounds", "season": 2023})
    assert_error(r, "UNAVAILABLE")


@aio
async def test_a_language_model_failure_in_get_rules_is_unavailable_without_detail(connect):
    args = [
        "--index-factory",
        "mcp_fakes:make_index",
        "--llm-factory",
        "mcp_fakes:make_raising_llm",
    ]
    async with connect(*args) as c:
        r = await c.call_tool("get_rules", {"query": "compounds", "season": 2023})
    b = assert_error(r, "UNAVAILABLE")
    assert b["message"] == "The language model did not answer."
    assert b["hint"] == "Try again in a moment."  # the hint is not the message again
    assert "secret" not in json.dumps(b) and "Traceback" not in json.dumps(b)


# ---- config, CLI, metrics -------------------------------------------------------------------


def test_the_backend_is_named_in_the_strategy_config():
    assert yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))["backend"] == "baseline_v1"
    assert load_strategy_config().backend == "baseline_v1"


@aio
async def test_a_backend_the_server_cannot_build_is_unavailable(strategy_clean_root, tmp_path):
    cfg = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))
    cfg["backend"] = "advanced_ecm_v1"  # Track B's name: Track A never imports it
    path = tmp_path / "strategy.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    server = build_server(ServerConfig(data_root=strategy_clean_root, strategy_config=path))
    r = await server.call_tool("run_what_if", WHATIF)
    b = assert_error(r, "UNAVAILABLE")
    assert "advanced_ecm_v1" in b["message"]


def test_the_command_line_and_the_environment_set_the_paths(tmp_path):
    cfg = parse_args(["--data-root", str(tmp_path / "a"), "--rules-root", str(tmp_path / "r")], {})
    assert cfg.data_root == tmp_path / "a" and cfg.rules_root == tmp_path / "r"
    assert cfg.metrics_path is None  # off by default
    env = {"PARC_DATA_ROOT": str(tmp_path / "e"), "PARC_MCP_METRICS": str(tmp_path / "m.jsonl")}
    cfg = parse_args([], env)
    assert cfg.data_root == tmp_path / "e" and cfg.metrics_path == tmp_path / "m.jsonl"
    cfg = parse_args(["--data-root", str(tmp_path / "a")], env)  # the command line wins
    assert cfg.data_root == tmp_path / "a"


@aio
async def test_metrics_are_off_by_default_and_a_jsonl_line_per_call_when_on(connect, tmp_path):
    path = tmp_path / "metrics.jsonl"
    async with connect(env={"PARC_MCP_METRICS": str(path)}) as c:
        await c.call_tool("run_what_if", {**WHATIF, "n_runs": 50})
        await c.call_tool("get_race_state", {"race_id": "2019_monza", "cut_lap": 1})
    lines = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()]
    assert [ln["tool"] for ln in lines] == ["run_what_if", "get_race_state"]
    assert [ln["outcome"] for ln in lines] == ["ok", "OUT_OF_SCOPE_V1"]
    for ln in lines:
        assert ln["duration_ms"] >= 0 and ln["response_bytes"] > 0
        assert ln["tokens_estimate"] == (ln["response_chars"] + 3) // 4
        assert "ESTIMATE" in ln["tokens_basis"]
    assert not (tmp_path / "other.jsonl").exists()
    other = tmp_path / "off.jsonl"
    async with connect() as c:  # no variable: nothing is written anywhere
        await c.call_tool("get_race_state", {"race_id": "2019_monza", "cut_lap": 1})
    assert not other.exists() and len(path.read_text(encoding="utf-8").splitlines()) == 2


@aio
async def test_one_quality_report_is_built_per_race_and_given_to_the_view(
    synthetic_race, tmp_path, monkeypatch
):
    import shutil

    import parc.mcp.server as srv
    from parc.core import Cut
    from parc.data.store import RaceStore
    from parc.mcp import views

    rid = synthetic_race.race_id
    shutil.copytree(synthetic_race.root, tmp_path / rid)  # this race has car data
    built, seen = [], []
    real = srv.quality_report

    def counting(root, races):
        built.append(tuple(races))
        return real(root, races)

    monkeypatch.setattr(srv, "quality_report", counting)
    real_view = views.compare_laps
    monkeypatch.setattr(
        views,
        "compare_laps",
        lambda store, sels, quality=None: seen.append(quality) or real_view(store, sels, quality),
    )
    shown = RaceStore(tmp_path / rid).table("laps", Cut(race_id=rid, lap=8))
    on_4 = shown[shown["lap"] == 4].sort_values("lap_end_s")
    drivers = list(on_4["driver"])[:2]  # the leader of lap 4 first: its lap sets the cut
    sel = [{"driver": drivers[0], "lap": 4}, {"driver": drivers[1], "lap": 3}]
    args = {"race_id": rid, "selections": sel}
    server = build_server(ServerConfig(data_root=tmp_path))
    for _ in range(2):
        r = await server.call_tool("compare_laps", args)
        assert r.is_error is False, body(r)
    assert built == [(rid,)]
    assert len(seen) == 2 and seen[0] is not None and seen[0] is seen[1]


def test_a_lap_not_visible_maps_to_future_lap_blocked():
    from parc.mcp.views import LapNotVisible

    e = to_tool_error(LapNotVisible("lap 30 of PIA had not ended"))
    assert e.code == RefusalCode.FUTURE_LAP_BLOCKED and e.hint


# ---- review fixes: cut bounds, length limits, no arguments, paths, the roster ----------------


@aio
async def test_what_if_cut_is_from_1_to_the_laps_minus_1(connect):
    async with connect() as c:
        b = assert_error(
            await c.call_tool("run_what_if", {**WHATIF, "cut_lap": 0, "alt_pit_lap": None}),
            "INVALID_ARGUMENT",
        )
        assert b["message"] == "The race has not started at lap 0."
        assert b["hint"] == "Move the dashboard to lap 1 or later."
        b = assert_error(
            await c.call_tool("run_what_if", {**WHATIF, "cut_lap": 53, "alt_pit_lap": None}),
            "INVALID_ARGUMENT",
        )
        assert "race is over" in b["message"] and "1 to 52" in b["hint"]
        b = assert_error(
            await c.call_tool("run_what_if", {**WHATIF, "cut_lap": 20, "alt_pit_lap": 20}),
            "INVALID_ARGUMENT",
        )
        assert b["hint"] == "Ask about a stop from lap 21 on."
        assert not re.search(r"\b[a-z]+_[a-z_]+\b", b["message"] + b["hint"])  # no parameter names


@aio
async def test_a_lap_1_decision_is_refused_in_plain_words(connect):
    async with connect() as c:
        args = {"race_id": MONZA, "driver": "LEC", "decision_lap": 1}
        b = assert_error(await c.call_tool("evaluate_decision", args), "INVALID_ARGUMENT")
        assert b["message"] == (
            "A lap-1 stop can't be judged: nothing about the race was known before it."
        )
        assert b["hint"] == "Ask about a stop from lap 2 on."
        args = {"race_id": MONZA, "driver": "LEC", "decision_lap": 54}
        b = assert_error(await c.call_tool("evaluate_decision", args), "INVALID_ARGUMENT")
        assert not re.search(r"\b[a-z]+_[a-z_]+\b", b["message"] + b["hint"])
        r = await c.call_tool("run_what_if", {**WHATIF, "cut_lap": 52, "alt_pit_lap": 53})
        assert r.is_error is False
        by = {t.name: t for t in (await c.list_tools()).tools}
        assert (
            "total_laps-1" in by["run_what_if"].input_schema["properties"]["cut_lap"]["description"]
        )


@aio
async def test_no_arguments_at_all_is_an_invalid_argument(strategy_clean_root):
    server = build_server(ServerConfig(data_root=strategy_clean_root))
    for tool in ("get_race_state", "run_what_if", "get_rules"):
        b = assert_error(await server.call_tool(tool, None), "INVALID_ARGUMENT")
        assert "Field required" in b["hint"] and b["message"].startswith("The arguments of")


@aio
async def test_echoed_user_text_is_capped(strategy_clean_root):
    server = build_server(ServerConfig(data_root=strategy_clean_root))
    long_id = "2024_" + "a" * 100_000
    r = await server.call_tool("get_race_state", {"race_id": long_id, "cut_lap": 1})
    b = assert_error(r, "INVALID_ARGUMENT")
    assert "a" * 50 not in b["message"] and len(b["message"]) < 200
    key = "k" * 100_000
    sel = [{"driver": "LEC", "lap": 3, key: 1}, {"driver": "PIA", "lap": 3}]
    r = await server.call_tool("compare_laps", {"race_id": MONZA, "selections": sel})
    b = assert_error(r, "INVALID_ARGUMENT")
    assert "k" in b["hint"] and "k" * 50 not in b["hint"] and len(b["hint"]) < 600


def test_the_sanitiser_strips_traceback_text_and_every_kind_of_path():
    from parc.mcp.errors import sanitise

    trace = 'Traceback (most recent call last):\n  File "x.py", line 3, in f\nValueError: bad'
    out = sanitise(trace)
    assert "Traceback" not in out and "File" not in out and "line 3" not in out
    for leaky in (
        r"C:\Users\John Smith\data\clean\x.parquet",
        "\\\\host\\share\\data dir\\x.parquet",
        r"data\clean\2024_monza\laps.parquet",
        r"..\data\my files\x.parquet",
        "C:/Program Files/app/x.parquet",
    ):
        out = sanitise(f"cannot read {leaky} now")
        assert out == "cannot read <path> now", (leaky, out)


def test_a_future_or_past_lap_message_with_a_path_is_sanitised():
    e = to_tool_error(FutureOrPastLap(r"stop lap 3 in C:\Users\John Smith\data\x.parquet is early"))
    assert e.code == "INVALID_ARGUMENT" and "<path>" in e.message
    assert "Smith" not in e.model_dump_json() and "C:" not in e.model_dump_json()


@aio
async def test_the_driver_roster_lists_only_drivers_with_a_lap_at_the_cut(
    strategy_clean_root,
):
    laps = pd.read_parquet(strategy_clean_root / MONZA / "laps.parquet")
    if "role" in laps.columns:
        laps = laps[laps["role"] == "race"]
    first = laps[laps["lap"] == 1].sort_values("lap_end_s")
    everyone = set(laps["driver"])
    leader_end = first.iloc[0]["lap_end_s"]
    shown = set(first[first["lap_end_s"] <= leader_end]["driver"])
    assert shown < everyone, "the fixture has a driver whose first lap ends after the cut"
    server = build_server(ServerConfig(data_root=strategy_clean_root))
    r = await server.call_tool("run_what_if", {**WHATIF, "driver": "ZZZ", "cut_lap": 1})
    b = assert_error(r, "INVALID_ARGUMENT")
    listed = set(re.findall(r"\b[A-Z]{3}\b", b["hint"].split(":", 1)[1]))
    assert listed == shown, (listed, shown)


@aio
async def test_get_rules_with_no_index_cache_is_unavailable_at_once_with_a_hint(tmp_path):
    from tests.rules.fia_fixtures import three_issues

    rules = three_issues(tmp_path / "fia")
    cfg = ServerConfig(
        data_root=tmp_path,
        rules_root=rules,
        model_dir=tmp_path / "no_model",
        index_cache=tmp_path / "no_cache",
        llm_factory=lambda: object(),
    )
    start = time.perf_counter()
    r = await build_server(cfg).call_tool("get_rules", {"query": "tyres", "season": 2023})
    b = assert_error(r, "UNAVAILABLE")
    assert time.perf_counter() - start < 5  # nothing was parsed or embedded
    assert "scripts/build_rules_index.py" in b["hint"]
    assert str(tmp_path) not in json.dumps(b)

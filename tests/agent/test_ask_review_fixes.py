"""The review fixes of the ask agent (headline wording, routing, parsing, defaults, refusals).

No network and no real model: `ScriptedLLM`, canned payloads and the real tool bodies on the
synthetic strategy root.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from parc_agent_fakes import MONZA, FailingLLM

from parc.agent import ask as ask_module
from parc.agent import playbooks
from parc.agent.ask import TEMPLATE_INTRO, UNAVAILABLE_MODEL, build_ask_handler
from parc.agent.playbooks import Playbook, decide_route, drivers_in, plan, summarise
from parc.agent.policy import SUPPORTED_SEASONS, number_guard
from parc.core import Cut, ScriptedLLM

CUT = Cut(race_id=MONZA, lap=38)


def _plan(pb, question, cut=CUT, **kw):
    return plan(pb, question, MONZA, cut, what_if_runs=40, **kw)


def _fig(v, unit="pts"):
    return {"value": v, "unit": unit, "evidence": "MODELLED", "source": "sim", "mode": "ex_ante"}


def _what_if_payload(delta=2.5, distinguishable=True, base_laps=(30,), alt_laps=()):
    return {
        "status": "ok",
        "driver": "HUL",
        "baseline_action": {"pit_laps": list(base_laps), "compounds": ["HARD"] * len(base_laps)},
        "alt_action": {"pit_laps": list(alt_laps), "compounds": ["HARD"] * len(alt_laps)},
        "delta_pts": _fig(delta),
        "distinguishable": distinguishable,
        "caveats": ["modelled"],
    }


def assert_clean(r):
    args = [{"race_id": r.race_id, "cut_lap": r.cut_lap}, list(SUPPORTED_SEASONS)]
    text = "\n".join([r.answer, *r.evidence_notes])
    assert number_guard(text, r.tool_trace, args) == [], text


# ---- A1: the what-if headline names both plans ---------------------------------------------------


def test_what_if_headline_names_both_plans_and_the_different_stop_count():
    s = summarise(Playbook.WHAT_IF, [_what_if_payload(delta=2.5, distinguishable=True)])
    h = s.headline
    assert "the simulation's best plan with a different number of stops" in h
    assert "staying out to the end with no further stop scores more expected points" in h
    assert "pitting on lap 30 onto HARD and running to the end (a single stop)" in h
    assert "HUL" in h and "by more than simulation noise" in h
    assert "the simulation's best plan from the cut" not in h
    assert "baseline" not in h.lower() and "alternative" not in h.lower()


def test_what_if_headline_within_noise_and_fewer_points():
    s = summarise(Playbook.WHAT_IF, [_what_if_payload(delta=-1.0, distinguishable=True)])
    assert "scores fewer expected points" in s.headline
    s = summarise(Playbook.WHAT_IF, [_what_if_payload(delta=0.1, distinguishable=False)])
    assert "within simulation noise" in s.headline and "different number of stops" in s.headline


def test_what_if_headline_more_stops():
    p = _what_if_payload(base_laps=(), alt_laps=(41,))
    s = summarise(Playbook.WHAT_IF, [p])
    assert "pitting on lap 41 onto HARD and running to the end (a single stop)" in s.headline
    assert "staying out to the end with no further stop" in s.headline
    assert "makes more further stops than the comparison plan" in " ".join(s.facts)


# ---- A2: the headline first, then the intro or the unavailable note ------------------------------


def test_template_and_unavailable_answers_put_the_headline_first(tools, run_ask):
    q = "What if Leclerc pits on lap 42 for hards?"
    r = run_ask(q, 38, tools=tools, llm=ScriptedLLM(["x", "x"]))
    assert r.answer.startswith("In the simulation,") and TEMPLATE_INTRO in r.answer
    assert r.answer.index(TEMPLATE_INTRO) > r.answer.index("In the simulation,")
    r = run_ask(q, 38, tools=tools, llm=FailingLLM())
    assert r.answer.startswith("In the simulation,") and UNAVAILABLE_MODEL in r.answer
    assert_clean(r)


# ---- #1 decision routing -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "q",
    [
        "Was HUL's pit call at lap 1 a good one?",
        "Was the stop on lap 20 good?",
        "Why did NOR pit on lap 20?",
        "Rate the stop of PIA on lap 30",
        "Was LEC's stop on lap 15 wrong?",
    ],
)
def test_decision_questions_route_by_rules(q):
    r = decide_route(q, CUT, None)
    assert (r.playbook, r.source) == (Playbook.DECISION, "rules")


# ---- #2 a decision with no lap uses the pinned stop ----------------------------------------------


def test_decision_with_no_lap_uses_decision_lap_and_says_so():
    p = _plan(Playbook.DECISION, "Was NOR's stop good?", decision_lap=22)
    assert p.clarification is None
    call = p.calls[0]
    assert call.args["decision_lap"] == 22 and call.args["view_lap"] == 38
    assert any("Reviewing the stop at lap 22" in n for n in p.notes)


def test_decision_lap_in_the_question_wins_and_no_lap_at_all_still_asks():
    p = _plan(Playbook.DECISION, "Was NOR's stop on lap 15 good?", decision_lap=22)
    assert p.calls[0].args["decision_lap"] == 15 and not p.notes
    p = _plan(Playbook.DECISION, "Was NOR's stop good?")
    assert p.clarification and p.clarification.startswith("Which stop?")


def test_the_handler_passes_decision_lap(tools, models_config):
    seen = {}

    class Spy:
        def __init__(self, inner):
            self.inner = inner

        def call(self, name, args):
            seen[name] = dict(args)
            return self.inner.call(name, args)

    class Svc:
        def store(self, race_id):
            return SimpleNamespace(eligibility="ok", total_laps=53)

    handler = build_ask_handler(
        tools=Spy(tools), llm=ScriptedLLM(["x", "x"] * 2), config=models_config
    )
    req = SimpleNamespace(
        race_id=MONZA, cut_lap=38, question="Was Leclerc's stop good?", driver=None, decision_lap=15
    )
    body = handler(Svc(), req)
    assert seen["evaluate_decision"]["decision_lap"] == 15
    assert any("Reviewing the stop at lap 15" in n for n in body["evidence_notes"])


# ---- #3 now / next lap ---------------------------------------------------------------------------


@pytest.mark.parametrize("phrase", ["next lap", "now", "this lap"])
def test_pit_now_proposes_a_stop_on_the_next_lap(phrase):
    p = _plan(Playbook.WHAT_IF, f"What if NOR pits {phrase} for hards?")
    assert p.calls[0].args["alt_pit_lap"] == 39 and p.read_laps == ()


def test_stay_out_now_is_not_a_stop():
    p = _plan(Playbook.WHAT_IF, "What if NOR does not pit now?")
    assert "alt_pit_lap" not in p.calls[0].args and p.calls[0].args["alt_stops"] == 0


# ---- #5 parsing ----------------------------------------------------------------------------------


def test_lowercase_known_codes_are_drivers_but_english_words_are_not():
    assert drivers_in("what if ham pits on lap 40?") == ["HAM"]
    assert drivers_in("compare ver and lec") == ["VER", "LEC"]
    assert drivers_in("what if nor pits") == ["NOR"]
    assert drivers_in("what is the gap per lap, and the gas and law") == []
    assert drivers_in("who had a bot") == []


def test_instead_of_compound_and_lap_use_the_other_one():
    p = _plan(Playbook.WHAT_IF, "What if NOR pits for hards instead of mediums?")
    assert p.calls[0].args["alt_compound"] == "HARD"
    p = _plan(Playbook.WHAT_IF, "What if NOR pits instead of mediums, for hards?")
    assert p.calls[0].args["alt_compound"] == "HARD"
    p = _plan(Playbook.WHAT_IF, "What if NOR pits on lap 45 instead of lap 41?")
    assert p.calls[0].args["alt_pit_lap"] == 45


def test_once_more_and_n_stop():
    p = _plan(Playbook.WHAT_IF, "What if NOR pits once more?")
    assert p.calls[0].args["alt_stops"] == 1
    p = _plan(Playbook.WHAT_IF, "What if NOR makes one more stop?")
    assert p.calls[0].args["alt_stops"] == 1
    p = _plan(Playbook.WHAT_IF, "What if NOR went for a two-stop?")
    assert p.clarification and "how many more stops" in p.clarification


@pytest.mark.parametrize(
    "q",
    [
        "What is HUL pitted on lap 40 for hards?",
        "What was NOR pitted on lap 40 to hards?",
        "Pitted on lap 40 onto hards for NOR",
    ],
)
def test_pitted_phrasings_route_as_what_if(q):
    assert decide_route(q, CUT, None).playbook is Playbook.WHAT_IF


# ---- #6 the refusal text for a lap after the cut -------------------------------------------------


def test_a_lap_after_the_cut_outside_compare_is_not_called_a_comparison(tools, run_ask):
    r = run_ask("Who led at lap 45?", 38, tools=tools, llm=ScriptedLLM(["x"]))
    assert r.status == "refused"
    assert "comparison" not in r.answer
    assert "Lap 45 is after the lap you are viewing (38)" in r.answer
    assert "Move the dashboard to lap 45 or later" in r.answer
    r = run_ask("Compare NOR lap 45 and PIA lap 20", 38, tools=tools, llm=ScriptedLLM(["x"]))
    assert "That comparison would read past lap 38" in r.answer


# ---- #7 / #13 race state -------------------------------------------------------------------------


def _state_payload(n_rows=14, cut=20):
    def f(v, unit):
        return {"label": "x", "figure": {"value": v, "unit": unit, "evidence": "MEASURED"}}

    codes = [f"D{chr(65 + i)}{chr(65 + i)}" for i in range(n_rows)]
    rows = [
        {
            "driver": d,
            "status": "running",
            "position": f(i + 1, "place"),
            "lap": f(cut, "lap"),
            "gap_to_leader": f(float(i) * 1.5, "s"),
            "last_lap_time": f(80.1, "s"),
            "compound": f("HARD", "compound"),
            "tyre_age": f(7 + i, "laps"),
        }
        for i, d in enumerate(codes)
    ]
    stints = [
        {
            "driver": d,
            "stints": [
                {
                    "compound": f("HARD", "compound"),
                    "first_lap": f(1, "lap"),
                    "last_lap_at_cut": f(cut, "lap"),
                }
            ],
        }
        for d in codes
    ]
    return {
        "race_id": MONZA,
        "cut_lap": cut,
        "race_laps": f(53, "lap"),
        "timing_tower": {"kind": "race", "label": "Tower", "rows": rows},
        "stints": stints,
        "track_status": {
            "code": f("1", "status code"),
            "meaning": ["green"],
            "history": [
                {"lap": 1, "code": "1", "meaning": ["green"]},
                {"lap": 5, "code": "4", "meaning": ["safety car"]},
                {"lap": 6, "code": "4", "meaning": ["safety car"]},
                {"lap": 7, "code": "6", "meaning": ["virtual safety car deployed"]},
            ],
        },
    }


def test_a_named_driver_outside_the_tower_rows_is_in_the_facts_and_the_headline():
    p = _state_payload()
    s = summarise(Playbook.RACE_STATE, [p], focus="DMM")  # the 13th row
    text = "\n".join(s.facts)
    assert "DMM (" in text and "Stints of DMM" in text
    assert s.headline.startswith("At the end of lap 20, DMM was in position 13")
    assert "tyre" in s.headline and "behind the leader" in s.headline
    assert number_guard(text, [p]) == []


def test_without_a_named_driver_the_headline_is_the_leader():
    s = summarise(Playbook.RACE_STATE, [_state_payload()])
    assert "DAA was leading" in s.headline


def test_was_there_a_safety_car_answers_from_the_status_history():
    p = _state_payload()
    s = summarise(Playbook.RACE_STATE, [p], question="Was there a safety car?")
    assert "safety car" in s.headline and "5" in s.headline and "7" in s.headline
    p["track_status"]["history"] = [{"lap": 1, "code": "1", "meaning": ["green"]}]
    s = summarise(Playbook.RACE_STATE, [p], question="Was there a safety car?")
    assert s.headline.startswith("No safety car")


def test_at_cut_zero_the_headline_is_the_grid_and_never_not_available(tools):
    p = tools.call("get_race_state", {"race_id": MONZA, "cut_lap": 0})
    s = summarise(Playbook.RACE_STATE, [p])
    first = p["timing_tower"]["rows"][0]["driver"]
    assert (
        s.headline.startswith("The race has not started:") and f"{first} is on pole" in s.headline
    )
    assert "not available" not in "\n".join(s.facts)


# ---- #10 rules routing ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "q",
    [
        "Can drivers pit under a virtual safety car?",
        "Can they pit under the safety car",
        "Can a driver pit twice in a row?",
        "Which tyres must a driver use?",
        "How many compounds do I need?",
    ],
)
def test_rules_questions_win_over_race_state(q):
    assert decide_route(q, CUT, None).playbook is Playbook.RULES


# ---- #14 / #15 fixed replies ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "q", ["What does undercut mean?", "what is an undercut", "What is an overcut?"]
)
def test_a_glossary_question_gets_a_fixed_answer(tools, run_ask, q):
    llm = ScriptedLLM(["x"])
    r = run_ask(q, 38, tools=tools, llm=llm)
    assert r.status == "ok" and "undercut" in r.answer.lower()
    assert not tools.calls and not llm.prompts
    assert not any(ch.isdigit() for ch in r.answer)


@pytest.mark.parametrize("q", ["What should VER do?", "When should NOR pit?", "what should lec do"])
def test_a_what_should_question_is_not_answered_with_a_recommendation(tools, run_ask, q):
    llm = ScriptedLLM(["x"])
    r = run_ask(q, 38, tools=tools, llm=llm)
    assert r.status == "ok" and not tools.calls and not llm.prompts
    assert r.answer.startswith("The system does not recommend: a person makes the call.")
    assert "What if" in r.answer and not any(ch.isdigit() for ch in r.answer)


# ---- #16 compare with no lap ---------------------------------------------------------------------


def test_compare_with_no_lap_uses_the_last_completed_lap_before_the_cut():
    p = _plan(Playbook.COMPARE, "Compare VER and LEC")
    assert p.clarification is None
    assert p.calls[0].args["selections"] == [
        {"driver": "VER", "lap": 37},
        {"driver": "LEC", "lap": 37},
    ]
    assert any("lap 37" in n for n in p.notes)
    p = _plan(Playbook.COMPARE, "Compare VER and LEC", cut=Cut(race_id=MONZA, lap=1))
    assert p.clarification


# ---- A3: the module doc says what is exempt ------------------------------------------------------


def test_the_module_doc_names_the_fixed_refusal_exemption():
    doc = ask_module.__doc__ or ""
    assert "fixed refusal texts" in doc


# ---- A4: the strategy config the server was given ------------------------------------------------


def test_ex_ante_state_reads_the_configured_strategy_file(tmp_path, monkeypatch):
    import shutil

    from parc.strategy.config import DEFAULT_PATH

    text = DEFAULT_PATH.read_text(encoding="utf-8")
    other = tmp_path / "strategy.yaml"
    shutil.copy(DEFAULT_PATH, other)
    import yaml

    data = yaml.safe_load(text)
    data["verdict"]["sound_probability"] = 0.01
    data["verdict"]["poor_probability"] = 0.02
    other.write_text(yaml.safe_dump(data), encoding="utf-8")
    fig = {"value": 0.5, "unit": "probability", "evidence": "MODELLED"}
    monkeypatch.setenv("PARC_STRATEGY_CONFIG", str(other))
    assert playbooks.verdict_cutoffs() == (0.01, 0.02)
    assert playbooks.ex_ante_state(fig) == "poor"
    monkeypatch.delenv("PARC_STRATEGY_CONFIG")
    assert playbooks.verdict_cutoffs() != (0.01, 0.02)

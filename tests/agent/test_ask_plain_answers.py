"""Plain answers: what a what-if reply must say, speed traps in a compare, "tyres left" (data the
public timing does not have), one clean unavailable text, and routing of regulation and race-data
questions. The guards are not touched: a reply that lacks a required point is regenerated once with
the missing points named, then the template (words made by code) is used. No network, no model."""

from __future__ import annotations

import pytest
from parc_agent_fakes import MONZA, FakeTools

from parc.agent import playbooks
from parc.agent.ask import TEMPLATE_INTRO
from parc.agent.llm import ToolCallError
from parc.agent.playbooks import Playbook, decide_route, summarise
from parc.agent.policy import SUPPORTED_SEASONS, number_guard
from parc.core import Cut, ScriptedLLM, find_unsourced_numbers

CUT = 38
WHAT_IF_Q = "What if HUL pitted on lap 42 for hards?"


def scripted(*replies: str) -> ScriptedLLM:
    return ScriptedLLM(list(replies))


def _fig(v, unit="points", evidence="MODELLED"):
    return {"value": v, "unit": unit, "evidence": evidence, "source": "sim", "mode": "ex_ante"}


def _what_if(delta=2.5, flag=True, p_alt=0.58, alt_laps=(42,), base_laps=(42, 50), ci=True):
    p = {
        "status": "ok",
        "race_id": MONZA,
        "driver": "HUL",
        "cut_lap": CUT,
        "baseline_action": {"pit_laps": list(base_laps), "compounds": ["HARD"] * len(base_laps)},
        "alt_action": {"pit_laps": list(alt_laps), "compounds": ["HARD"] * len(alt_laps)},
        "baseline_exp_pts": _fig(11.99),
        "alt_exp_pts": _fig(14.38),
        "delta_pts": _fig(delta),
        "distinguishable": flag,
        "caveats": ["The simulator's own caveat."],
    }
    if p_alt is not None:
        p["p_alt_better"] = _fig(p_alt, "probability")
    if ci:
        p["ci_90"] = [_fig(0.5), _fig(4.5)]
    return p


GOOD = (
    "In the simulation, pitting on lap 42 scores more expected points than the best plan with an "
    "extra stop, and the gap is beyond simulation noise. The probability it scores more is 0.58."
)


def _run(run_ask, llm, payload=None, q=WHAT_IF_Q):
    return run_ask(q, CUT, tools=FakeTools({"run_what_if": payload or _what_if()}), llm=llm)


# ---- 1. what a what-if reply must say -----------------------------------------------------------


def test_a_what_if_reply_with_every_key_point_is_accepted_at_once(run_ask):
    llm = scripted(GOOD)
    r = _run(run_ask, llm)
    assert r.status == "ok" and r.answer == GOOD and len(llm.prompts) == 1


def test_a_what_if_reply_that_leaves_out_points_is_regenerated_naming_them(run_ask):
    thin = "In the simulation, pitting on lap 42 looks fine for HUL."
    llm = scripted(thin, GOOD)
    r = _run(run_ask, llm)
    assert len(llm.prompts) == 2 and r.answer == GOOD
    note = llm.prompts[1]
    assert "left out" in note and "probability" in note and "noise" in note
    assert "left out" not in llm.prompts[0]
    assert any(line.startswith("required points: missing") for line in r.policy_log)
    assert "0.58" not in " ".join(r.policy_log)


def test_a_what_if_reply_missing_the_points_twice_falls_back_to_the_template(run_ask):
    thin = "In the simulation, pitting on lap 42 looks fine for HUL."
    llm = scripted(thin, thin)
    r = _run(run_ask, llm)
    assert len(llm.prompts) == 2 and r.status == "ok"
    assert "answer: template, no model" in r.policy_log
    assert TEMPLATE_INTRO in r.answer
    assert "0.58" in r.answer and "simulation noise" in r.answer


def test_the_probability_is_required_only_when_the_payload_has_it(run_ask):
    no_p = (
        "In the simulation, pitting on lap 42 scores more expected points, beyond simulation noise."
    )
    llm = scripted(no_p)
    r = _run(run_ask, llm, _what_if(p_alt=None))
    assert len(llm.prompts) == 1 and r.answer == no_p
    s = summarise(Playbook.WHAT_IF, [_what_if(p_alt=None)])
    assert all("probability" not in q.point for q in s.required)


@pytest.mark.parametrize(
    ("delta", "flag", "good", "bad"),
    [
        (2.5, True, "scores more points, beyond simulation noise, 0.58", "scores fewer points"),
        (-2.5, True, "scores fewer points, beyond simulation noise, 0.58", "scores more points"),
        (0.1, False, "about the same, within simulation noise, 0.58", "scores more points"),
    ],
)
def test_the_direction_and_the_noise_point_follow_the_payload(delta, flag, good, bad):
    s = summarise(Playbook.WHAT_IF, [_what_if(delta=delta, flag=flag)])
    assert playbooks.missing_points(good, s) == []
    assert any("which way" in m for m in playbooks.missing_points(bad, s))
    # nothing about noise or the probability: both are named
    missing = " ".join(playbooks.missing_points("It is a plan for HUL.", s))
    assert "noise" in missing and "probability" in missing


def test_the_probability_must_be_the_payloads_figure():
    s = summarise(Playbook.WHAT_IF, [_what_if()])
    ok = "More points, beyond simulation noise, probability 0.58."
    assert playbooks.missing_points(ok, s) == []
    wrong = "More points, beyond simulation noise, probability 0.5."
    assert any("probability" in m for m in playbooks.missing_points(wrong, s))
    longer = "More points, beyond simulation noise, probability 0.581."
    assert any("probability" in m for m in playbooks.missing_points(longer, s))


@pytest.mark.parametrize(
    "phrase",
    [
        "roughly equal",
        "no significant difference",
        "negligible",
        "nearly identical",
    ],
)
def test_a_within_noise_reply_may_say_the_plans_are_equal_in_other_words(phrase):
    s = summarise(Playbook.WHAT_IF, [_what_if(delta=0.1, flag=False)])
    reply = f"The two plans are {phrase} in expected points, within simulation noise, 0.58."
    assert playbooks.missing_points(reply, s) == []


def test_a_percent_form_of_the_probability_is_rejected_on_purpose():
    # the number guard rejects "58%" against a payload 0.58, so the required point does too
    assert find_unsourced_numbers("58%", [0.58, "0.58"]) == ["58"]
    s = summarise(Playbook.WHAT_IF, [_what_if()])
    for text in ("58%", "58 %"):
        reply = f"More points, beyond simulation noise, probability {text}."
        assert any("probability" in m for m in playbooks.missing_points(reply, s))


def test_a_reply_claiming_the_wrong_direction_is_missing_the_direction():
    s = summarise(Playbook.WHAT_IF, [_what_if()])  # positive delta
    wrong = (
        "In the simulation the plan scores fewer expected points, beyond simulation noise. "
        "The probability it scores more is 0.58."
    )
    assert any("which way" in m for m in playbooks.missing_points(wrong, s))
    only_prob = "Beyond simulation noise. The probability it scores more is 0.58."
    assert any("which way" in m for m in playbooks.missing_points(only_prob, s))


def test_a_wrong_direction_reply_is_regenerated(run_ask):
    wrong = (
        "In the simulation the plan scores fewer expected points, beyond simulation noise. "
        "The probability it scores more is 0.58."
    )
    llm = scripted(wrong, GOOD)
    r = _run(run_ask, llm)
    assert len(llm.prompts) == 2 and r.answer == GOOD


def test_a_what_if_reply_that_is_not_a_what_if_is_not_checked_for_those_points():
    s = summarise(Playbook.RACE_STATE, [{}])
    assert playbooks.missing_points("anything at all", s) == []


# ---- 4. plain wording of the what-if ------------------------------------------------------------


def test_the_what_if_headline_describes_plans_by_their_stops_in_plain_words():
    p = _what_if(base_laps=(42, 50), alt_laps=(42,))
    s = summarise(Playbook.WHAT_IF, [p])
    h = s.headline
    low = h.lower()
    assert "baseline" not in low and "alternative" not in low
    assert h.startswith("In the simulation, for HUL, ")
    assert "pitting on lap 42 onto HARD and running to the end (a single stop)" in h
    assert "the simulation's best plan with a different number of stops" in h
    assert "pitting on lap 42 onto HARD, then on lap 50 onto HARD" in h
    assert "scores more expected points (the average over simulated runs)" in h
    assert "by more than simulation noise" in h and "0.58" in h
    assert "not the driver's actual plan, which is not known at the cut" in h
    assert h.count("expected points") == 1  # explained once
    assert find_unsourced_numbers(h, [p]) == []
    # the comparison fact lines are plain too
    facts = " ".join(s.facts).lower()
    assert "baseline" not in facts and "alternative" not in facts


def test_the_what_if_writer_task_says_the_plain_points():
    task = playbooks.WRITER_TASKS[Playbook.WHAT_IF]
    assert "noise" in task and "probability" in task and "interval" in task
    assert "baseline" in task.lower()  # only to say never to use the word
    assert "Do not call the plans" in task


# ---- 2. the compare answer gives the speed traps, briefly -----------------------------------------


def _compare(traps=True):
    sel = []
    for d, lap_time, trap in (("LEC", 90.1, 312), ("PIA", 90.4, 318)):
        s = {
            "driver": d,
            "lap": 10,
            "compound": _fig("SOFT", "compound", "MEASURED"),
            "tyre_age": _fig(5, "laps", "INFERRED"),
            "sectors": {"lap": _fig(lap_time, "s", "MEASURED"), "s1": _fig(30.1, "s", "MEASURED")},
        }
        if traps:
            s["speed_traps"] = {
                "i1": {
                    "label": "Speed trap, intermediate 1",
                    "figure": _fig(trap, "km/h", "MEASURED"),
                }
            }
        sel.append(s)
    return {"status": "ok", "race_id": MONZA, "cut_lap": 12, "selections": sel}


def test_the_compare_writer_task_asks_for_one_short_sentence_on_the_speed_traps():
    task = playbooks.WRITER_TASKS[Playbook.COMPARE]
    assert "speed trap" in task and "one short sentence" in task


def test_a_compare_reply_without_the_speed_traps_is_regenerated_once(run_ask):
    no_trap = "LEC lap 10 was quicker than PIA lap 10 overall, mostly in the first sector."
    with_trap = no_trap + " PIA was faster at the speed trap, intermediate 1."
    llm = scripted(no_trap, with_trap)
    q = "Compare LEC lap 10 with PIA lap 10"
    r = run_ask(q, 12, tools=FakeTools({"compare_laps": _compare()}), llm=llm)
    assert len(llm.prompts) == 2 and r.answer == with_trap
    assert "speed trap" in llm.prompts[1].split("left out")[1].split("\n")[0]


def test_a_compare_without_traps_is_not_asked_for_them(run_ask):
    reply = "LEC lap 10 was quicker than PIA lap 10 overall, mostly in the first sector."
    llm = scripted(reply)
    q = "Compare LEC lap 10 with PIA lap 10"
    r = run_ask(q, 12, tools=FakeTools({"compare_laps": _compare(traps=False)}), llm=llm)
    assert len(llm.prompts) == 1 and r.answer == reply


# ---- 3. data the system does not have: tyre sets left ---------------------------------------------


@pytest.mark.parametrize(
    "q",
    [
        "How many tires does LEC have left?",
        "How many new tyres does LEC have?",
        "How many soft tyres are left for LEC?",
        "Does PIA have any spare tyres?",
    ],
)
def test_a_tyre_inventory_question_says_plainly_that_it_is_not_in_the_data(tools, run_ask, q):
    llm = scripted("Tyre set counts are not in the public data; LEC has run the stints shown.")
    r = run_ask(q, 30, tools=tools, llm=llm)
    assert r.route == "race_state"
    facts = llm.prompts[0].split("<facts>\n")[1].split("</facts>")[0]
    first = "\n".join(facts.split("\n")[:2])  # the plain headline is the first or second fact
    assert "not in the public timing data" in first
    assert "Stints of" in facts  # what the data does show: compounds and laps so far
    assert playbooks.NO_INVENTORY_NOTE in r.evidence_notes
    assert "guessed" in playbooks.NO_INVENTORY_NOTE
    args = [{"race_id": r.race_id, "cut_lap": r.cut_lap}, list(SUPPORTED_SEASONS)]
    assert number_guard("\n".join([r.answer, *r.evidence_notes]), r.tool_trace, args) == []


@pytest.mark.parametrize(
    "q",
    [
        "How many sets of tyres does Leclerc have left?",
        "Does PIA have any fresh sets left?",
        "What is Norris's tyre allocation?",
    ],
)
def test_a_tyre_set_question_the_scope_guard_catches_is_refused_in_plain_words(tools, run_ask, q):
    r = run_ask(q, 30, tools=tools, llm=scripted())
    assert r.status == "refused" and r.code == "UNOBSERVABLE_VARIABLE" and r.tool_trace == []
    assert "tyre sets" in r.answer and "not in public data" not in r.answer
    assert "public" in r.answer


def test_the_tyre_inventory_answer_falls_back_to_a_template_that_says_it(tools, run_ask):
    r = run_ask("How many tires does LEC have left?", 30, tools=tools, llm=scripted("x", "x"))
    assert "not in the public timing data" in r.answer
    assert "LEC" in r.answer and "from lap" in r.answer  # the stints so far


def test_a_reply_that_does_not_say_it_is_regenerated(tools, run_ask):
    bad = "LEC is on a medium tyre aged some laps, so a few sets are likely left."
    good = "Tyre set counts are not in the public data. LEC has run the stints shown."
    llm = scripted(bad, good)
    r = run_ask("How many tires does LEC have left?", 30, tools=tools, llm=llm)
    assert len(llm.prompts) == 2 and r.answer == good


def test_an_ordinary_tyre_question_gets_no_inventory_note(tools, run_ask):
    llm = scripted("LEC is on a tyre of some age, and the leader is ahead of the field.")
    r = run_ask("Which tyres is LEC on?", 30, tools=tools, llm=llm)
    assert playbooks.NO_INVENTORY_NOTE not in r.evidence_notes
    facts = llm.prompts[0].split("<facts>\n")[1].split("</facts>")[0]
    assert "not in the public timing data" not in facts


@pytest.mark.parametrize(
    "q",
    [
        "Who is on new tyres?",
        "Did HAM put on fresh tyres?",
        "What tyres is Hamilton on with ten laps left?",
    ],
)
def test_ordinary_tyre_questions_with_new_fresh_or_left_get_no_inventory_note(tools, run_ask, q):
    llm = scripted("LEC is on a tyre of some age, and the leader is ahead of the field.")
    r = run_ask(q, 30, tools=tools, llm=llm)
    assert playbooks.NO_INVENTORY_NOTE not in r.evidence_notes
    assert not playbooks._INVENTORY.search(q)


# ---- 5. the unavailable text, once and plain -------------------------------------------------------


def test_a_model_failure_inside_a_tool_reads_as_one_plain_sentence_pair(run_ask):
    err = ToolCallError(
        "UNAVAILABLE", "The language model did not answer.", "Try again in a moment."
    )
    r = run_ask("What does the rule say?", CUT, tools=FakeTools({"get_rules": err}), llm=scripted())
    assert r.status == "unavailable"
    assert r.answer == (
        "The answer could not be written because the language model did not respond. "
        "Try again in a moment."
    )


def test_a_message_and_hint_that_repeat_each_other_are_said_once(run_ask):
    err = ToolCallError("UNAVAILABLE", "Nothing came back.", "Nothing came back.")
    r = run_ask("Who led at lap 20?", 20, tools=FakeTools({"get_race_state": err}), llm=scripted())
    assert r.answer == "Nothing came back."
    err = ToolCallError("UNAVAILABLE", "Nothing came back.", "")
    r = run_ask("Who led at lap 20?", 20, tools=FakeTools({"get_race_state": err}), llm=scripted())
    assert r.answer == "Nothing came back."
    assert "The tool is unavailable" not in r.answer


# ---- 6. routing of regulation and race-data questions ----------------------------------------------


@pytest.mark.parametrize(
    "q",
    [
        "How long is a pit lane speed limit?",
        "What is the pit lane speed limit?",
        "What's the speed limit in the pit lane?",
        "What happens if a driver breaks the pit lane speed limit?",
        "What is parc ferme?",
        "Can they change the front wing in parc ferme?",
        "Do drivers have to use two compounds?",
        "Do they have to start on the tyres they qualified on?",
        "What happens at a red flag?",
        "What happens when the safety car comes out?",
        "What happens if a driver ignores a penalty?",
        "What is the maximum fuel flow?",
        "What is the minimum weight of the car?",
    ],
)
def test_regulation_questions_go_to_the_rules(q):
    assert decide_route(q, Cut(race_id=MONZA, lap=CUT), None).playbook is Playbook.RULES, q


@pytest.mark.parametrize(
    "q",
    [
        "How many pit stops has SAI made?",
        "How many stops did LEC make?",
        "Who pitted on lap 20?",
        "Who has pitted so far?",
        "Which lap did Leclerc pit on?",
        "Who has the fastest lap?",
        "What was the fastest lap?",
        "Which drivers are on softs?",
        "What is Sainz's tyre history?",
    ],
)
def test_race_data_questions_go_to_the_race_state(q):
    assert decide_route(q, Cut(race_id=MONZA, lap=CUT), None).playbook is Playbook.RACE_STATE, q


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("What happens if SAI pits on lap 23?", Playbook.WHAT_IF),
        ("What if SAI pitted on lap 23 onto mediums?", Playbook.WHAT_IF),
        ("Was the pit stop of LEC on lap 15 a good call?", Playbook.DECISION),
        ("Why did NOR pit on lap 20?", Playbook.DECISION),
        ("Compare VER lap 20 with SAI lap 20", Playbook.COMPARE),
    ],
)
def test_the_new_patterns_do_not_steal_the_other_playbooks(q, expected):
    assert decide_route(q, Cut(race_id=MONZA, lap=CUT), None).playbook is expected, q


def test_a_drivers_maximum_speed_question_is_not_a_regulation_question():
    q = "What was Verstappen's maximum speed?"
    route = decide_route(q, Cut(race_id=MONZA, lap=CUT), None)
    assert route.playbook is not Playbook.RULES, route

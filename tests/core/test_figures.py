"""parc.core: the shared types. Track B adopts these (D36), so the tests pin the signatures."""

import subprocess
import sys

import pytest
from pydantic import ValidationError

from parc.core import Cut, Figure, RefusalCode, ScriptedLLM
from parc.core.scripted_llm import ScriptedLLMExhausted


def test_core_imports_with_no_other_parc_module_loaded():
    code = (
        "import sys; import parc.core; "
        "bad = [m for m in sys.modules if m.startswith('parc.') and not m.startswith('parc.core')]; "
        "sys.exit(1 if bad else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_figure_is_immutable():
    f = Figure(value=1.0, unit="s", evidence="MEASURED", source="timing")
    with pytest.raises(ValidationError):
        f.value = 2.0


@pytest.mark.parametrize("evidence", ["INFERRED", "MODELLED", "ASSUMED"])
def test_figure_needs_a_caveat_for_estimates(evidence):
    with pytest.raises(ValidationError):
        Figure(value=1.0, unit="s", evidence=evidence, source="x")
    with pytest.raises(ValidationError):
        Figure(value=1.0, unit="s", evidence=evidence, source="x", caveat="  ")
    Figure(value=1.0, unit="s", evidence=evidence, source="x", caveat="because")


@pytest.mark.parametrize("evidence", ["MEASURED", "CITED"])
def test_measured_and_cited_need_no_caveat(evidence):
    assert Figure(value=1, unit="laps", evidence=evidence, source="x").caveat is None


def test_the_five_labels_are_the_only_labels():
    with pytest.raises(ValidationError):
        Figure(value=1, unit="s", evidence="GUESSED", source="x", caveat="c")


def test_mode_is_optional_and_restricted():
    assert Figure(value=1, unit="s", evidence="MEASURED", source="x").mode is None
    assert (
        Figure(value=1, unit="s", evidence="MEASURED", source="x", mode="ex_post").mode == "ex_post"
    )
    with pytest.raises(ValidationError):
        Figure(value=1, unit="s", evidence="MEASURED", source="x", mode="hindsight")


def test_cut_is_frozen_and_lap_is_not_negative():
    c = Cut(race_id="r", lap=0)
    with pytest.raises(ValidationError):
        c.lap = 3
    with pytest.raises(ValidationError):
        Cut(race_id="r", lap=-1)


def test_refusal_codes_are_the_six_of_the_plan():
    assert {c.value for c in RefusalCode} == {
        "UNSUPPORTED_RACE_CONDITION",
        "INSUFFICIENT_DATA",
        "UNOBSERVABLE_VARIABLE",
        "OUT_OF_SCOPE_V1",
        "FUTURE_LAP_BLOCKED",
        "RULE_WRITE_REQUIRES_APPROVAL",
    }
    assert RefusalCode.INSUFFICIENT_DATA == "INSUFFICIENT_DATA"


def test_scripted_llm_returns_replies_in_order_and_records_prompts():
    llm = ScriptedLLM(["a", "b"])
    assert [llm.complete("p1"), llm.complete("p2")] == ["a", "b"]
    assert llm.prompts == ["p1", "p2"]
    with pytest.raises(ScriptedLLMExhausted):
        llm.complete("p3")


def test_scripted_llm_echo():
    assert ScriptedLLM.echo().complete("hello") == "hello"

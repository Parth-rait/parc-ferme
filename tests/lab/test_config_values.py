"""D25: no rule or model value lives in code. Values come from config, and assumptions keep their status."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from parc.lab import race
from parc.lab.energy_ocp import solve_deployment_ocp
from parc.lab.powertrain import EnergyState, step_powertrain
from parc.lab.rules import (
    EnergyRules,
    ERSCurve,
    FuelFlowRules,
    RuleSet,
    ers_k_cap_kw,
    fuel_flow_cap_mj_per_hour,
)

ROOT = Path(__file__).resolve().parents[2]
POWER_RULES = ROOT / "config" / "rules" / "2026" / "fia-section-c-issue-21.yaml"
TYRE_RULES = ROOT / "config" / "rules" / "2026" / "fia-section-b-issue-09-dry-tyres.yaml"
ASSUMPTIONS = ROOT / "config" / "lab" / "model_assumptions.yaml"


def _edited(source: Path, tmp_path: Path, edit) -> Path:
    raw = yaml.safe_load(source.read_text())
    edit(raw)
    target = tmp_path / source.name
    target.write_text(yaml.safe_dump(raw))
    return target


@pytest.mark.parametrize("cls", [RuleSet, ERSCurve, EnergyRules, FuelFlowRules])
def test_rule_types_carry_no_built_in_values(cls):
    with pytest.raises(TypeError):
        cls()


def test_rule_functions_refuse_to_run_without_a_rule_pack():
    with pytest.raises(TypeError):
        ers_k_cap_kw(300.0)
    with pytest.raises(TypeError):
        fuel_flow_cap_mj_per_hour(9000, 100, cylinders=6)
    with pytest.raises(TypeError):
        step_powertrain(EnergyState(1.0), speed_kph=200.0, dt_s=1.0)
    with pytest.raises(TypeError):
        solve_deployment_ocp(
            speed_kph=np.array([250.0]),
            dt_s=np.ones(1),
            benefit_s_per_mj=np.ones(1),
            initial_energy_mj=1.0,
        )


def test_cylinder_count_is_supplied_by_the_caller():
    rules = RuleSet.from_yaml(POWER_RULES)
    with pytest.raises(TypeError):
        fuel_flow_cap_mj_per_hour(9000, 100, rules=rules)


def test_editing_the_rule_pack_changes_the_answer(tmp_path):
    path = _edited(POWER_RULES, tmp_path, lambda raw: raw["ers_k"].update(max_power_kw=200.0))
    assert ers_k_cap_kw(100.0, rules=RuleSet.from_yaml(path)) == pytest.approx(200.0)


def test_race_parameters_and_plans_have_no_built_in_values():
    with pytest.raises(TypeError):
        race.RaceParameters(total_laps=20)
    plan = race.Strategy((race.Stint("C2", 1, 10), race.Stint("C3", 11, 20)))
    with pytest.raises(TypeError):
        plan.validate(20)


def test_neutralisation_durations_are_not_defaulted():
    with pytest.raises(TypeError):
        race.sample_scenario(
            20,
            p_sc_start_per_green_lap=0.01,
            p_vsc_start_per_green_lap=0.01,
            rng=np.random.default_rng(0),
        )


def test_dry_tyre_rules_load_from_the_dated_pack():
    from parc.lab.rules import load_dry_tyre_rules

    tyre_rules = load_dry_tyre_rules(TYRE_RULES)
    assert tyre_rules.maximum_dry_sets == 13
    assert tyre_rules.require_two_dry_compounds is True
    assert "CITED" in tyre_rules.status


def test_assumptions_keep_their_status_and_follow_the_file(tmp_path):
    from parc.lab.assumptions import load_lab_assumptions
    from parc.lab.rules import load_dry_tyre_rules

    path = _edited(ASSUMPTIONS, tmp_path, lambda raw: raw["race"].update(pit_loss_green_s=31.0))
    loaded = load_lab_assumptions(path)
    parameters = loaded.race_parameters(total_laps=20, tyre_rules=load_dry_tyre_rules(TYRE_RULES))
    assert parameters.pit_loss_green_s == pytest.approx(31.0)
    assert parameters.maximum_dry_sets == 13
    assert set(loaded.status) == {"race", "neutralisation", "pace", "tyre_compounds"}
    assert all(text.strip() for text in loaded.status.values())
    assert loaded.pace.compounds["C3"].wear_linear_s_per_lap == pytest.approx(0.055)


@pytest.mark.parametrize(
    "edit",
    [
        lambda raw: raw["race"].pop("pit_loss_green_s"),
        lambda raw: raw["race"].pop("status"),
        lambda raw: raw["race"].update(pit_loss_gren_s=1.0),
        lambda raw: raw["neutralisation"].update(status="   "),
        lambda raw: raw.pop("pace"),
    ],
    ids=["missing-value", "missing-status", "misspelt-key", "blank-status", "missing-section"],
)
def test_incomplete_assumptions_are_refused_not_filled_in(tmp_path, edit):
    from parc.lab.assumptions import load_lab_assumptions

    with pytest.raises(ValueError):
        load_lab_assumptions(_edited(ASSUMPTIONS, tmp_path, edit))


def test_search_leaves_compound_legality_to_the_rules():
    from dataclasses import replace

    from parc.lab.assumptions import load_lab_assumptions
    from parc.lab.rules import load_dry_tyre_rules

    loaded = load_lab_assumptions(ASSUMPTIONS)
    parameters = loaded.race_parameters(total_laps=12, tyre_rules=load_dry_tyre_rules(TYRE_RULES))
    kwargs = dict(compounds=("C1", "C2"), neutralisation=loaded.neutralisation, scenarios=2, seed=1)

    def pairs(p):
        scores = race.search_one_stop(loaded.pace, p, **kwargs)
        return {tuple(s.compound for s in score.strategy.stints) for score in scores}

    assert pairs(parameters) == {("C1", "C2"), ("C2", "C1")}
    relaxed = replace(parameters, require_two_dry_compounds=False)
    assert ("C1", "C1") in pairs(relaxed)


def test_demo_reports_where_its_assumptions_come_from():
    from parc.lab.cli import run_demo

    result = run_demo()
    assert set(result["assumption_status"]) >= {"race", "neutralisation", "pace", "tyre_rules"}

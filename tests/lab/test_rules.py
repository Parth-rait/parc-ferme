import pytest

from parc.lab.rules import RuleSet, ers_k_cap_kw, fuel_flow_cap_mj_per_hour


def test_rules_load_from_dated_yaml(rules_path):
    rules = RuleSet.from_yaml(rules_path)
    assert rules.energy.usable_window_mj == 4.0
    assert rules.energy.recharge_per_lap_mj == 8.5


def test_normal_ers_curve_breakpoints(rules):
    assert ers_k_cap_kw(289.9, rules=rules) == pytest.approx(350.0)
    assert ers_k_cap_kw(290.0, rules=rules) == pytest.approx(350.0)
    assert ers_k_cap_kw(300.0, rules=rules) == pytest.approx(300.0)
    assert ers_k_cap_kw(340.0, rules=rules) == pytest.approx(100.0)
    assert ers_k_cap_kw(345.0, rules=rules) == pytest.approx(0.0)
    assert ers_k_cap_kw(360.0, rules=rules) == pytest.approx(0.0)


def test_overtake_curve_breakpoints(rules):
    assert ers_k_cap_kw(337.49, overtake=True, rules=rules) == pytest.approx(350.0)
    assert ers_k_cap_kw(337.5, overtake=True, rules=rules) == pytest.approx(350.0)
    assert ers_k_cap_kw(340.0, overtake=True, rules=rules) == pytest.approx(300.0)
    assert ers_k_cap_kw(355.0, overtake=True, rules=rules) == pytest.approx(0.0)


def test_restricted_sector_cap_is_an_upper_bound(rules):
    assert ers_k_cap_kw(290.0, restricted_race_sector=True, rules=rules) == pytest.approx(250.0)
    assert ers_k_cap_kw(
        300.0, overtake=True, restricted_race_sector=True, rules=rules
    ) == pytest.approx(250.0)
    assert ers_k_cap_kw(320.0, restricted_race_sector=True, rules=rules) == pytest.approx(200.0)


def test_ers_rejects_negative_speed(rules):
    with pytest.raises(ValueError):
        ers_k_cap_kw(-1.0, rules=rules)


def test_fuel_flow_caps_apply_all_simultaneously(rules):
    assert fuel_flow_cap_mj_per_hour(9000, 100, cylinders=6, rules=rules) == pytest.approx(1847.0)
    assert fuel_flow_cap_mj_per_hour(11000, -60, cylinders=6, rules=rules) == pytest.approx(380.0)
    assert fuel_flow_cap_mj_per_hour(12000, 1000, cylinders=6, rules=rules) == pytest.approx(3000.0)


def test_restricted_sector_uses_normal_taper_above_310_even_in_overtake(rules):
    assert ers_k_cap_kw(
        300.0, overtake=True, restricted_race_sector=True, rules=rules
    ) == pytest.approx(250.0)
    assert ers_k_cap_kw(
        320.0, overtake=True, restricted_race_sector=True, rules=rules
    ) == pytest.approx(200.0)
    assert ers_k_cap_kw(
        340.0, overtake=True, restricted_race_sector=True, rules=rules
    ) == pytest.approx(100.0)


def test_event_rule_selects_reduced_recharge_only_when_explicit(rules_path):
    base = RuleSet.from_yaml(rules_path)
    assert base.energy.recharge_per_lap_mj == pytest.approx(8.5)
    event = base.for_event(reduced_recharge_applies=True)
    assert event.energy.recharge_per_lap_mj == pytest.approx(7.0)
    assert base.energy.recharge_per_lap_mj == pytest.approx(8.5)


def test_fuel_flow_function_uses_loaded_yaml_rules(rules_path):
    rules = RuleSet.from_yaml(rules_path)
    assert fuel_flow_cap_mj_per_hour(9000, 100, rules=rules, cylinders=6) == pytest.approx(1847.0)

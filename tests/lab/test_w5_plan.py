"""The plan contract (LLD 4.5): exact hashes, D44 on the energy schedule, separate tracking metrics."""

import numpy as np
import pytest

from parc.lab.plan import (
    PlanRejected,
    WorldCompatibility,
    build_plan,
    tracking_report,
    validate_plan_against_world,
)
from parc.lab.styles import make_style

HASHES = {
    "world_commit": "70b4bf7fb42e410c91782687f49af1bb3ae0161b",
    "car_config_hash": "sha256:" + "a" * 64,
    "rules_config_hash": "sha256:" + "b" * 64,
    "track_config_hash": "sha256:" + "c" * 64,
    "ggv_export_hash": "sha256:" + "d" * 64,
}


def make(style="race_pace", compat=HASHES, status="Solve_Succeeded", soc=(2.0, 2.0), **kw):
    s = np.arange(0.0, 400.0, 10.0)
    return build_plan(
        style=make_style(style),
        compat=WorldCompatibility(**compat),
        driver_id="SIM_DRIVER_01",
        s_m=s,
        offset_left_m=np.full(len(s), 1.0),
        speed_mps=np.full(len(s), 60.0),
        solver_status=status,
        energy_soc_start_mj=soc[0],
        energy_soc_end_mj=soc[1],
        **kw,
    )


def test_matching_plan_is_accepted():
    plan = make()
    assert validate_plan_against_world(plan, HASHES) is True


def test_offset_sign_is_converted_to_the_world_convention():
    plan = make()
    assert np.all(plan.reference_offset_right_m == -1.0)  # Lab +left -> World +right


@pytest.mark.parametrize("field", list(HASHES))
def test_a_plan_with_any_mismatching_hash_is_rejected(field):
    world = dict(HASHES)
    world[field] = world[field][:-1] + "0"
    with pytest.raises(PlanRejected, match=field):
        validate_plan_against_world(make(), world)


def test_null_hash_never_matches():
    world = dict(HASHES, rules_config_hash=None)
    plan_compat = dict(HASHES, rules_config_hash=None)
    with pytest.raises(PlanRejected, match="rules_config_hash"):
        validate_plan_against_world(make(compat=plan_compat), world)


def test_a_plan_without_a_world_track_hash_is_rejected():
    # e.g. a line planned on a TUMFTM CSV, which the World has never seen
    compat = dict(HASHES, track_config_hash=None)
    with pytest.raises(PlanRejected, match="track_config_hash"):
        validate_plan_against_world(make(compat=compat), HASHES)


def test_a_failed_solve_is_rejected():
    with pytest.raises(PlanRejected, match="solver"):
        validate_plan_against_world(make(status="Maximum_Iterations_Exceeded"), HASHES)


def test_d44_only_qualifying_may_end_below_its_start():
    assert validate_plan_against_world(make("qualifying", soc=(2.0, 0.2)), HASHES)
    for style in ("race_pace", "tyre_saving", "energy_saving", "attack", "defend"):
        with pytest.raises(PlanRejected, match="D44"):
            validate_plan_against_world(make(style, soc=(2.0, 1.0)), HASHES)


def test_non_finite_or_non_positive_targets_are_rejected():
    plan = make()
    object.__setattr__(plan, "speed_target_mps", np.array([60.0, np.nan] + [60.0] * (len(plan.s_m) - 2)))
    with pytest.raises(PlanRejected, match="speed"):
        validate_plan_against_world(plan, HASHES)


def test_plan_hash_is_stable_and_changes_with_content():
    a, b = make(), make()
    assert a.plan_hash == b.plan_hash
    c = make(soc=(2.0, 2.5))
    assert c.plan_hash != a.plan_hash


def test_lld_objective_names_are_carried():
    assert make("race_pace").objective == "minimum_stint_time"
    assert make("qualifying").objective == "minimum_lap_time"


def test_tracking_errors_and_the_lap_gap_are_reported_separately():
    plan = make()
    s = plan.s_m
    world_offset = plan.reference_offset_right_m + 0.5
    world_speed = plan.speed_target_mps - 2.0
    report = tracking_report(
        plan, world_s_m=s, world_offset_right_m=world_offset, world_speed_mps=world_speed,
        world_lap_time_s=101.0, planned_lap_time_s=100.0,
    )
    assert report.path_error_max_m == pytest.approx(0.5)
    assert report.path_error_rms_m == pytest.approx(0.5)
    assert report.speed_error_rms_mps == pytest.approx(2.0)
    assert report.lap_time_gap_fraction == pytest.approx(0.01)
    assert set(report.as_dict()) == {
        "path_error_max_m", "path_error_rms_m", "speed_error_rms_mps", "lap_time_gap_fraction", "lap_time_gap_s",
    }


def test_resample_to_the_ai_grid_is_periodic_and_keeps_values():
    from parc.lab.plan import to_ai_grid

    s = np.arange(0.0, 400.0, 10.0)
    plan = build_plan(
        style=make_style("qualifying"), compat=WorldCompatibility(**HASHES), driver_id="D",
        s_m=s, offset_left_m=np.sin(2 * np.pi * s / 400.0), speed_mps=50.0 + 10.0 * np.cos(2 * np.pi * s / 400.0),
        solver_status="Solve_Succeeded", energy_soc_start_mj=2.0, energy_soc_end_mj=0.5,
    )
    off, spd = to_ai_grid(plan, plan_length_m=400.0, track_length_m=401.0, n_points=200)
    assert off.shape == (200,) and spd.shape == (200,)
    assert off[0] == pytest.approx(-0.0) and spd[0] == pytest.approx(60.0)
    # the sign flips to the World convention (+right)
    assert off[50] == pytest.approx(-1.0, abs=2e-2)
    assert np.all(np.isfinite(off)) and np.all(spd > 0)


def _manifests(rules_hash="sha256:" + "b" * 64, track_hash="sha256:" + "c" * 64, commit="70b4bf7f"):
    import json
    from pathlib import Path

    ggv = json.loads(
        (Path(__file__).resolve().parents[2] / "tests/world/fixtures/ggv/ggv_capability.json").read_text()
    )
    ggv["manifest"]["world_commit"] = commit
    race = {
        "world_commit": commit,
        "config_hashes": {
            "car": {"hash": None, "availability": {"status": "not_yet_exported", "reason": "x"}},
            "track": {"hash": track_hash, "availability": {"status": "available", "reason": None}},
            "rules": (
                {"hash": rules_hash, "availability": {"status": "available", "reason": None}}
                if rules_hash
                else {"hash": None, "availability": {"status": "not_yet_exported", "reason": "x"}}
            ),
        },
    }
    return race, ggv


def test_a_feasible_plan_built_on_the_worlds_manifests_is_accepted():
    from parc.lab.plan import world_config_from_manifests

    race, ggv = _manifests()
    world = world_config_from_manifests(race, ggv, "sha256:" + "d" * 64)
    compat = dict(world)
    assert validate_plan_against_world(make(compat=compat), world) is True


def test_plan_for_a_race_without_a_rules_profile_is_rejected():
    from parc.lab.plan import world_config_from_manifests

    race, ggv = _manifests(rules_hash=None)
    world = world_config_from_manifests(race, ggv, "sha256:" + "d" * 64)
    with pytest.raises(PlanRejected, match="rules_config_hash"):
        validate_plan_against_world(make(compat=dict(world, rules_config_hash="sha256:" + "b" * 64)), world)


def test_plan_hashed_on_another_track_file_is_rejected():
    from parc.lab.plan import world_config_from_manifests

    race, ggv = _manifests()
    world = world_config_from_manifests(race, ggv, "sha256:" + "d" * 64)
    other = dict(world, track_config_hash="sha256:" + "e" * 64)
    with pytest.raises(PlanRejected, match="track_config_hash"):
        validate_plan_against_world(make(compat=other), world)


def test_exports_from_different_world_commits_are_refused():
    from parc.lab.plan import world_config_from_manifests

    race, ggv = _manifests()
    ggv["manifest"]["world_commit"] = "deadbeef"
    with pytest.raises(PlanRejected, match="world_commit"):
        world_config_from_manifests(race, ggv, "sha256:" + "d" * 64)


def test_plan_json_has_the_lld_fields_and_null_tolerances_until_frozen():
    from parc.lab.plan import plan_to_json

    plan = make()
    doc = plan_to_json(plan, np.zeros(10), np.full(10, 50.0))
    assert doc["world_compatibility"] == plan.compat.as_dict()
    assert doc["constraints"]["max_tracking_error_m"] is None
    assert doc["ai_grid"]["n_points"] == 10 and doc["plan_hash"] == plan.plan_hash

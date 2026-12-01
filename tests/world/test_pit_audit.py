"""pit_audit.py (W3 stream 2): a clean pits.json passes; each planted fault is found."""

from __future__ import annotations

import copy

from parc.world.pit_audit import audit_pits

LANE_SAMPLES = [
    {"t_s": 0.0, "lane_m": 0.0, "speed_kph": 80.0},
    {"t_s": 13.5, "lane_m": 300.0, "speed_kph": 80.0},
    {"t_s": 16.0, "lane_m": 300.0, "speed_kph": 0.0},
    {"t_s": 29.5, "lane_m": 600.0, "speed_kph": 80.0},
]


def good():
    snap = {
        "fuel_kg": 50.0,
        "ers_j": 2e6,
        "tyre_wear_pct": [10, 10, 12, 12],
        "lap_deploy_j": 1e6,
        "lap_harvest_j": 5e5,
    }
    stop = {
        "car": "VER",
        "stop_index": 0,
        "lap_entry": 20,
        "set_out": "M1",
        "set_in": "H1",
        "spec_in": "hard",
        "t_entry_s": 1000.0,
        "t_ready_s": 1029.5,
        "t_release_s": 1030.25,
        "lane_length_m": 600.0,
        "lane_speed_kph": 80.0,
        "lane_time_s": 27.0,
        "stationary_s": 2.5,
        "merge_hold_s": 0.75,
        "pit_time_s": 30.25,
        "hold_reasons": ["behind_arriving"],
        "hold_capped": False,
        "frozen": {"entry": snap, "exit": dict(snap)},
        "counterfactual": {"method": "own_previous_lap_same_mode", "time_s": 8.0},
        "loss": {
            "total_s": 22.25,
            "lane_vs_counterfactual_s": 19.0,
            "stationary_s": 2.5,
            "merge_hold_s": 0.75,
        },
        "lane_samples": copy.deepcopy(LANE_SAMPLES),
    }
    return {
        "lane": {"speed_limit_kph": 80.0, "length_m": 600.0, "lane_time_s": 27.0},
        "config": {"max_merge_hold_s": 30.0},
        "stops": [stop],
        "tyre_sets_used": {"VER": ["M1", "H1"]},
        "tyre_legality": {"VER": []},
    }


def checks(doc):
    return {f["check"] for f in audit_pits(doc)}


def test_a_clean_export_has_no_finding():
    assert audit_pits(good()) == []


def test_a_lane_sample_at_85_kph_is_found():
    d = good()
    d["stops"][0]["lane_samples"][1]["speed_kph"] = 85.0
    assert checks(d) == {"lane_speed"}


def test_parts_that_do_not_add_up_to_the_pit_time_are_found():
    d = good()
    d["stops"][0]["stationary_s"] = 2.6
    assert "time_sum" in checks(d)


def test_a_loss_that_is_not_the_sum_of_its_parts_is_found():
    d = good()
    d["stops"][0]["loss"]["total_s"] = 20.0
    assert checks(d) == {"loss_sum"}


def test_fuel_or_ers_changing_in_the_lane_is_found():
    d = good()
    d["stops"][0]["frozen"]["exit"]["ers_j"] = 1.9e6
    assert checks(d) == {"frozen"}


def test_a_hold_beyond_the_cap_or_a_capped_release_without_reason_is_found():
    d = good()
    d["stops"][0].update(merge_hold_s=40.0, pit_time_s=69.5, t_release_s=1069.5)
    d["stops"][0]["loss"].update(total_s=61.5, merge_hold_s=40.0, lane_vs_counterfactual_s=19.0)
    assert "merge_hold" in checks(d)
    e = good()
    e["stops"][0]["hold_capped"] = True
    assert "merge_hold" in checks(e)


def test_an_illegal_tyre_history_is_found_even_when_the_export_says_nothing():
    d = good()
    d["tyre_sets_used"]["VER"] = ["M1", "M2"]
    assert checks(d) == {"tyre_legality"}


def test_a_set_fitted_again_and_a_lap_1_stop_are_found():
    d = good()
    d["stops"][0]["set_in"] = "M1"
    assert "stop_order" in checks(d)
    e = good()
    e["stops"][0]["lap_entry"] = 1
    assert "stop_order" in checks(e)

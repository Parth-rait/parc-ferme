"""The independent rules audit of a rules-on World export (parc.world.rules_audit).

The audit reads the limits from the rules bundle through parc.lab.rules and judges the DC-bus channels the export
declares (C5.2.14): bus power against C5.2.7 and C5.2.8 at the sample speed, the lap recharge against C5.2.10, the
store swing against C5.2.9, and no MGU-K deployment before a standing start reaches 50 km/h (C5.2.12). A violation is
a finding; nothing is adjusted away. The traces here are synthetic, with planted violations."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from parc.world import rules_audit as RA

ROOT = Path(__file__).resolve().parents[2]
STEP = 1 / 120
SUBSTEP = 0.0005

# limits read by hand from the C5.2.8 curves in the bundle (checked here, not taken from the code under test):
#   normal   350 kW up to 290 km/h, 1800 - 5 v to 340, 6900 - 20 v to 345, none above
#   overtake 350 kW up to 337.5 km/h, 7100 - 20 v to 355
NORMAL_AT_330 = 1800 - 5 * 330  # 150 kW
NORMAL_AT_340 = 1800 - 5 * 340  # 100 kW
OVERTAKE_AT_340 = 7100 - 20 * 340  # 300 kW


def manifest(steps_per_sample=1, counting="dc_bus"):
    return {
        "conventions_version": "0.2" if counting == "dc_bus" else "0.1",
        "replay": {
            "trace": {"steps_per_sample": steps_per_sample},
            "world_parameters": {
                "energy_counting_point": counting,
                "force_loop_substep_s": SUBSTEP,
                "rules_event_id": "rise_motordrome_short",
                "rules_rules_on": "2026-10-19",
                "rules_profile": "rules_2026_v1",
            },
            "drivers": ["KIG"],
        },
    }


def row(i, speed_kmh, *, peak_deploy=0.0, peak_harvest=0.0, shaft_deploy=0.0, lap_harvest=0.0, energy=2.0,
        extra=0.0, overtake=0, bus_kw=None):  # fmt: skip
    return {
        "driver_id": "KIG",
        "sample_index": i,
        "elapsed_time_s": i * STEP,
        "lap_number": 1,
        "speed_mps": speed_kmh / 3.6,
        "energy_store_mj": energy,
        "ers_deploy_kw": shaft_deploy,
        "ers_harvest_kw": 0.0,
        "channels": {
            "lap_deploy_mj": 0.0,
            "lap_harvest_mj": lap_harvest,
            "ers_dc_bus_power_kw": peak_deploy if bus_kw is None else bus_kw,
            "ers_dc_bus_peak_deploy_kw": peak_deploy,
            "ers_dc_bus_peak_harvest_kw": peak_harvest,
            "ers_overtake_extra_mj": extra,
            "ers_overtake_mode_active": overtake,
        },
    }


def ramp(v_end, tail_peak=0.0, *, mid=None, overtake=0, tail=3, start=1):
    """A standing start: five rows at rest, then every km/h from `start` to `v_end`, then `tail` rows at `v_end`.

    Peaks are zero except `mid` (speed km/h -> peak kW) and the tail. Speeds change by 1 km/h a row, so the caps at the
    two ends of an interval agree except at a knee."""
    rows = [row(i, 0.0) for i in range(5)]
    for v in range(start, int(v_end) + 1):
        rows.append(row(len(rows), float(v), peak_deploy=float((mid or {}).get(v, 0.0)), shaft_deploy=float((mid or {}).get(v, 0.0)), overtake=overtake))  # fmt: skip
    for _ in range(tail):
        rows.append(row(len(rows), float(v_end), peak_deploy=tail_peak, shaft_deploy=tail_peak, overtake=overtake))  # fmt: skip
    return rows


def clean():
    """Reaches 50 km/h, deploys at 349 kW at 100 km/h and 140 kW at 300 km/h (cap 300), inside every limit."""
    return ramp(300, 140.0, mid={100: 349.0})


@pytest.fixture
def settings():
    return RA.load_settings()


def codes(report, severity=None):
    return sorted({f.code for f in report.findings if severity is None or f.severity == severity})


def test_settings_have_a_status_line_and_positive_tolerances(settings, tmp_path):
    assert settings.status.startswith("ASSUMED")
    assert settings.power_tolerance_kw > 0 and settings.energy_tolerance_mj > 0
    bad = tmp_path / "bad.yaml"
    bad.write_text("power_tolerance_kw: 1e-6\nenergy_tolerance_mj: 1e-9\n")
    with pytest.raises(ValueError, match="status"):
        RA.load_settings(bad)


def test_a_clean_rules_on_trace_has_no_findings(settings):
    report = RA.audit_rules(manifest(), clean(), settings)
    assert report.findings == [], report.findings
    d = report.drivers["KIG"]
    assert d.max_bus_deploy_kw == 349.0 and d.max_recharge_mj == 0.0
    assert d.first_sample_at_min_speed == 5 + 50 - 1  # the sample at 50 km/h
    assert report.rules_used["recharge_per_lap_mj"] == 8.5
    assert report.rules_used["dc_ceiling_kw"] == 350.0


def test_the_350_kw_ceiling_is_a_violation_at_any_speed(settings):
    rows = ramp(120, 0.0, mid={100: 353.0})
    assert "dc_cap_exceeded" in codes(RA.audit_rules(manifest(), rows, settings), "violation")
    assert RA.audit_rules(manifest(), ramp(120, 0.0, mid={100: 350.0}), settings).findings == []


def test_a_bus_peak_above_the_normal_curve_is_caught_and_one_below_is_not(settings):
    over = ramp(330, NORMAL_AT_330 + 1.0)
    assert "dc_cap_exceeded" in codes(RA.audit_rules(manifest(), over, settings), "violation")
    under = ramp(330, NORMAL_AT_330 - 0.5)
    assert RA.audit_rules(manifest(), under, settings).findings == []


def test_the_overtake_curve_applies_only_when_the_mode_flag_says_so(settings):
    # 299 kW at 340 km/h: inside the Overtake cap (300), outside the normal cap (100)
    flagged = RA.audit_rules(manifest(), ramp(340, OVERTAKE_AT_340 - 1.0, overtake=1), settings)
    assert "dc_cap_exceeded" not in codes(flagged)
    unflagged = RA.audit_rules(manifest(), ramp(340, OVERTAKE_AT_340 - 1.0, overtake=0), settings)
    assert "dc_cap_exceeded" in codes(unflagged, "violation")
    assert NORMAL_AT_340 < OVERTAKE_AT_340 - 1


def test_a_peak_between_the_caps_at_the_two_ends_of_the_interval_is_ambiguous_not_a_violation(
    settings,
):
    rows = ramp(344, 0.0, tail=1)
    rows.append(
        row(len(rows), 346.0, peak_deploy=10.0, shaft_deploy=10.0)
    )  # cap 20 kW at 344 km/h, none from 345
    report = RA.audit_rules(manifest(), rows, settings)
    assert "dc_cap_ambiguous" in codes(report, "ambiguous")
    assert "dc_cap_exceeded" not in codes(report)


def test_the_bus_harvest_peak_is_held_to_the_ceiling_too(settings):
    rows = clean()
    rows[60]["channels"]["ers_dc_bus_peak_harvest_kw"] = 353.0
    assert "dc_ceiling_exceeded" in codes(RA.audit_rules(manifest(), rows, settings), "violation")


def test_lap_recharge_limit_extra_and_one_substep_overshoot(settings):
    def with_recharge(mj, extra):
        rows = clean()
        for r in rows[70:]:
            r["channels"]["lap_harvest_mj"] = mj
            r["channels"]["ers_overtake_extra_mj"] = extra
            r["channels"]["ers_dc_bus_peak_harvest_kw"] = 300.0
        return RA.audit_rules(manifest(), rows, settings)

    assert with_recharge(8.5, 0.0).findings == []
    assert "recharge_exceeded" in codes(with_recharge(8.6, 0.0), "violation")
    assert with_recharge(8.6, 0.5).findings == []  # the Overtake extra was in force: limit 9.0
    assert "recharge_exceeded" in codes(with_recharge(9.1, 0.5), "violation")
    # 300 kW for one 0.5 ms sub-step is 0.15 kJ: a counter that passes the limit by less is the decision lag the World has
    just_over = with_recharge(8.5 + 0.0001, 0.0)
    assert codes(just_over, "violation") == []
    assert "recharge_overshoot_one_substep" in codes(just_over, "info")


def test_a_recharge_above_the_base_limit_with_no_extra_channel_is_unverifiable_not_a_pass(settings):
    rows = clean()
    for r in rows[70:]:
        r["channels"]["lap_harvest_mj"] = 8.8
        del r["channels"]["ers_overtake_extra_mj"]
    report = RA.audit_rules(manifest(), rows, settings)
    assert "recharge_extra_unverifiable" in codes(report)


def test_the_store_swing_is_four_megajoules(settings):
    rows = clean()
    rows[70]["energy_store_mj"] = 0.0
    rows[80]["energy_store_mj"] = 4.1
    assert "store_swing_exceeded" in codes(RA.audit_rules(manifest(), rows, settings), "violation")
    rows[80]["energy_store_mj"] = 4.0
    assert RA.audit_rules(manifest(), rows, settings).findings == []


def test_no_deployment_before_the_standing_start_reaches_50_kmh(settings):
    rows = clean()
    rows[20]["ers_deploy_kw"] = 20.0  # 16 km/h, before the car ever reached 50
    rows[20]["channels"]["ers_dc_bus_peak_deploy_kw"] = 20.0
    assert "deploy_below_min_speed" in codes(
        RA.audit_rules(manifest(), rows, settings), "violation"
    )
    # a shaft deploy with no bus power recorded is still caught, and so is a bus peak with no shaft power
    shaft_only = clean()
    shaft_only[3]["ers_deploy_kw"] = 5.0
    assert "deploy_below_min_speed" in codes(RA.audit_rules(manifest(), shaft_only, settings))
    bus_only = clean()
    bus_only[3]["channels"]["ers_dc_bus_peak_deploy_kw"] = 5.0
    assert "deploy_below_min_speed" in codes(RA.audit_rules(manifest(), bus_only, settings))
    # after the car has reached 50 km/h, deploying at 40 km/h is allowed
    later = [row(i, 0.0) for i in range(5)] + [row(5, 20.0), row(6, 51.0), row(7, 52.0)]
    later += [row(8 + j, 40.0, peak_deploy=50.0, shaft_deploy=50.0) for j in range(3)]
    assert RA.audit_rules(manifest(), later, settings).findings == []


def test_at_10_hz_the_per_sample_caps_are_reported_as_not_auditable_but_the_rest_still_run(
    settings,
):
    over = ramp(330, NORMAL_AT_330 + 20.0)
    report = RA.audit_rules(manifest(steps_per_sample=12), over, settings)
    assert "dc_cap_exceeded" not in codes(report)
    assert any("per-sample" in n for n in report.not_auditable)
    low = clean()
    low[20]["ers_deploy_kw"] = 20.0
    assert "deploy_below_min_speed" in codes(
        RA.audit_rules(manifest(steps_per_sample=12), low, settings)
    )
    # the recharge limit is audited at any rate
    big = clean()
    for r in big[70:]:
        r["channels"]["lap_harvest_mj"] = 9.5
        r["channels"]["ers_overtake_extra_mj"] = 0.0
    assert "recharge_exceeded" in codes(
        RA.audit_rules(manifest(steps_per_sample=12), big, settings)
    )


def test_the_audit_is_defined_at_the_bus_only(settings):
    with pytest.raises(ValueError, match="dc_bus"):
        RA.audit_rules(manifest(counting="store"), clean(), settings)
    m = manifest()
    del m["replay"]["world_parameters"]["energy_counting_point"]
    with pytest.raises(ValueError, match="energy_counting_point"):
        RA.audit_rules(m, clean(), settings)


def test_the_bus_channels_must_be_declared(settings):
    rows = clean()
    for r in rows:
        del r["channels"]["ers_dc_bus_peak_deploy_kw"]
    with pytest.raises(ValueError, match="ers_dc_bus_peak_deploy_kw"):
        RA.audit_rules(manifest(), rows, settings)


def test_the_input_is_not_modified(settings):
    rows = clean()
    before = copy.deepcopy(rows)
    RA.audit_rules(manifest(), rows, settings)
    assert rows == before


def test_a_car_creeping_backward_on_the_grid_does_not_stop_the_audit(settings):
    rows = clean()
    rows[1]["speed_mps"] = -0.0006  # the World lets a held car creep backward by micrometres
    assert RA.audit_rules(manifest(), rows, settings).findings == []


def test_power_and_recharge_checks_ignore_shaft_power_and_store_energy(settings):
    """C5.2.14: only the DC-bus channels judge the power and recharge limits. Wild shaft and store values change nothing."""
    base = RA.audit_rules(manifest(), clean(), settings)
    rows = clean()
    first = next(i for i, r in enumerate(rows) if r["speed_mps"] * 3.6 >= 50.0)
    for r in rows[first:]:
        r["ers_deploy_kw"] = (
            9000.0  # shaft power far above any cap, but the bus is inside its limits
        )
        r["ers_harvest_kw"] = 9000.0
    for k, r in enumerate(rows):
        r["energy_store_mj"] = 2.0 + 0.5 * (k % 2)  # swings 0.5 MJ: inside the 4 MJ window
    assert codes(RA.audit_rules(manifest(), rows, settings)) == codes(base) == []
    # and the same shaft value does not hide a bus violation
    bad = clean()
    bad[-1]["channels"]["ers_dc_bus_peak_deploy_kw"] = 353.0
    for r in bad:
        r["ers_deploy_kw"] = 0.0
    assert "dc_ceiling_exceeded" in codes(RA.audit_rules(manifest(), bad, settings))


def test_the_limits_come_from_the_bundle_not_from_the_audit(settings, tmp_path):
    """Mutation check: lower C5.2.7 from 350 to 300 kW in a copy of the bundle; a 320 kW bus sample must become a violation."""
    text = RA.DEFAULT_BUNDLE.read_text(encoding="utf-8")
    needle = "    ers_k_dc_power_max:\n      value: 350\n"
    assert text.count(needle) == 1
    copy_path = tmp_path / RA.DEFAULT_BUNDLE.name
    copy_path.write_text(text.replace(needle, needle.replace("350", "300")), encoding="utf-8")

    rows = ramp(300, 140.0, mid={100: 320.0})  # 320 kW at 100 km/h: inside 350, above 300
    original = RA.audit_rules(manifest(), rows, settings)
    assert "dc_ceiling_exceeded" not in codes(original)
    assert original.rules_used["dc_ceiling_kw"] == 350.0

    events = RA.DEFAULT_BUNDLE.parent / "events"
    mutated = RA.audit_rules(manifest(), rows, settings, bundle_path=copy_path, events_dir=events)
    assert mutated.rules_used["dc_ceiling_kw"] == 300.0
    assert "dc_ceiling_exceeded" in codes(mutated, "violation")


# --- the declared integration residual on the DC power caps (owner decision 2026-12-01) -------------------------------


def test_the_integration_residual_is_declared_in_config_with_its_owner_decision(settings):
    assert settings.integration_residual_fraction == 0.005
    meta = settings.integration_residual
    assert meta["status"] == "ASSUMED" and meta["decided_by"] == "owner"
    assert str(meta["decided_on"]) == "2026-12-01" and len(meta["reason"]) > 40
    assert "integration residual" in meta["label"]


@pytest.mark.parametrize("drop", ["status", "decided_by", "decided_on", "reason", "fraction"])
def test_an_undeclared_or_unlabelled_residual_is_refused(settings, tmp_path, drop):
    import yaml

    raw = yaml.safe_load(RA.DEFAULT_SETTINGS_PATH.read_text())
    del raw["power_cap_integration_residual"][drop]
    p = tmp_path / "s.yaml"
    p.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match=drop):
        RA.load_settings(p)
    raw = yaml.safe_load(RA.DEFAULT_SETTINGS_PATH.read_text())
    del raw["power_cap_integration_residual"]
    p.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match="power_cap_integration_residual"):
        RA.load_settings(p)


def test_a_ceiling_overshoot_inside_half_a_percent_is_reported_raw_but_classified_not_a_violation(
    settings,
):
    rows = ramp(120, 0.0, mid={100: 350.0 * 1.004})
    report = RA.audit_rules(manifest(), rows, settings)
    assert report.raw_overshoots() and report.violations() == []
    assert {f.severity for f in report.raw_overshoots()} == {"within_integration_residual"}
    assert "dc_ceiling_exceeded" in codes(report, "within_integration_residual")
    assert report.within_residual() == report.raw_overshoots()
    assert "within the declared integration residual" in report.raw_overshoots()[0].message


def test_above_half_a_percent_is_still_a_violation(settings):
    report = RA.audit_rules(manifest(), ramp(120, 0.0, mid={100: 350.0 * 1.0051}), settings)
    assert "dc_ceiling_exceeded" in codes(report, "violation")
    assert report.violations()


def test_the_cap_curve_gets_the_residual_of_the_cap_at_that_speed(settings):
    inside = RA.audit_rules(manifest(), ramp(330, NORMAL_AT_330 * 1.004), settings)
    assert inside.violations() == []
    assert "dc_cap_exceeded" in codes(inside, "within_integration_residual")
    outside = RA.audit_rules(manifest(), ramp(330, NORMAL_AT_330 * 1.006), settings)
    assert "dc_cap_exceeded" in codes(outside, "violation")


def test_an_overtake_curve_overshoot_is_classified_the_same_way(settings):
    cap = OVERTAKE_AT_340
    inside = RA.audit_rules(manifest(), ramp(340, cap * 1.003, overtake=1), settings)
    assert inside.violations() == [] and inside.raw_overshoots()
    outside = RA.audit_rules(manifest(), ramp(340, cap * 1.01, overtake=1), settings)
    assert "dc_cap_exceeded" in codes(outside, "violation")


def test_the_counts_report_both_the_raw_overshoots_and_the_classification(settings):
    rows = ramp(120, 0.0, mid={100: 350.0 * 1.004, 101: 350.0 * 1.003})
    rows[60]["channels"]["ers_dc_bus_peak_harvest_kw"] = 350.0 * 1.02
    report = RA.audit_rules(manifest(), rows, settings)
    counts = report.overshoot_counts()
    assert counts["raw"] == counts["within_integration_residual"] + counts["violation"]
    assert counts["within_integration_residual"] >= 2 and counts["violation"] >= 1


def test_recharge_store_swing_and_the_50_kmh_rule_get_no_tolerance(settings):
    # 0.4 percent above 8.5 MJ is a violation: the residual is for DC power only
    rows = clean()
    for r in rows[70:]:
        r["channels"]["lap_harvest_mj"] = 8.5 * 1.004
        r["channels"]["ers_overtake_extra_mj"] = 0.0
    assert "recharge_exceeded" in codes(RA.audit_rules(manifest(), rows, settings), "violation")
    swing = clean()
    swing[70]["energy_store_mj"] = 0.0
    swing[80]["energy_store_mj"] = 4.0 * 1.004
    assert "store_swing_exceeded" in codes(RA.audit_rules(manifest(), swing, settings), "violation")
    low = clean()
    low[20]["channels"]["ers_dc_bus_peak_deploy_kw"] = 0.5  # 0.5 kW at 16 km/h, a tiny deploy
    low[20]["ers_deploy_kw"] = 0.5
    assert "deploy_below_min_speed" in codes(RA.audit_rules(manifest(), low, settings), "violation")


def test_the_residual_is_not_a_cap_scale(settings):
    """A peak that is within the residual of the cap but also within the cap exactly is not an overshoot at all."""
    report = RA.audit_rules(manifest(), clean(), settings)
    assert report.raw_overshoots() == [] and report.findings == []

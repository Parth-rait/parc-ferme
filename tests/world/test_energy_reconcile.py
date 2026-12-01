"""World exported energy counters against the store-side ledger (parc.world.energy_reconcile).

The synthetic traces are made by replaying the store-side ledger (parc.lab.ledger) step by step and writing the
counters the way the exporter does (session counters add the post-reset value at a reset). Mutated copies must
be caught; the real-World test runs the exporter and needs node.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest
import yaml

from parc.lab.ledger import replay_bus_ledger, replay_ledger
from parc.world import energy_reconcile as ER

from .test_export_engine import export_request

ROOT = Path(__file__).resolve().parents[2]
FIELD_STEP = 1 / 120
CAP_MJ = 0.02  # small store so the clamps are reached in a few seconds of synthetic data
DEPLOY_ALLOW_MJ = 0.3
HARVEST_ALLOW_MJ = 0.3
ETA_D, ETA_H = 0.95, 0.92
# the DC-bus split is the owner's assumption (config/rules/2026/assumptions.yaml), read here, not written
_ASSUMED = {
    e["rule_id"]: e["value"]
    for e in yaml.safe_load((ROOT / "config/rules/2026/assumptions.yaml").read_text())["entries"]
}
MOTOR_D = _ASSUMED["ASSUMED_ERS_SPLIT_DEPLOY"]["motor_efficiency"]
STORE_D = _ASSUMED["ASSUMED_ERS_SPLIT_DEPLOY"]["store_efficiency"]
MOTOR_H = _ASSUMED["ASSUMED_ERS_SPLIT_HARVEST"]["motor_efficiency"]
STORE_H = _ASSUMED["ASSUMED_ERS_SPLIT_HARVEST"]["store_efficiency"]

# signed shaft power per field step, W: deploy, harvest into a full store (spill), deploy to empty, quiet
PROFILE = (
    [200_000.0] * 40
    + [-300_000.0] * 90
    + [250_000.0] * 70
    + [0.0] * 20
    + [-150_000.0] * 60
    + [350_000.0] * 160
    + [-200_000.0] * 80
)
START_LINE_AFTER = 7  # the first crossing, a few steps after lights out, ends no lap
LAP_LINE_AFTER = {109, 249}  # steps after which a lap ends: three laps
LINE_AFTER = {START_LINE_AFTER, *LAP_LINE_AFTER}  # where the World resets its counters


def synthetic(*, rate_steps=1, lag=0, counting="store", extra_mj=None):
    """Contract-shaped trace rows for one driver at every `rate_steps`-th field step.

    counting "store" replays the store-side ledger (conventions 0.1), "dc_bus" the DC-bus ledger (0.2). `extra_mj`
    adds the channel ers_overtake_extra_mj with that constant value (the rules-on exporter writes it)."""
    if counting == "store":
        steps = replay_ledger(
            PROFILE,
            dt_s=FIELD_STEP,
            store_start_j=CAP_MJ * 1e6 / 2,
            store_max_j=CAP_MJ * 1e6,
            deploy_efficiency=ETA_D,
            harvest_efficiency=ETA_H,
            deploy_cap_per_lap_j=DEPLOY_ALLOW_MJ * 1e6,
            extra_deploy_j=0.0,
            reset_counters_after=sorted(LINE_AFTER),
        )
    else:
        steps = replay_bus_ledger(
            PROFILE,
            dt_s=FIELD_STEP,
            store_start_j=CAP_MJ * 1e6 / 2,
            store_max_j=CAP_MJ * 1e6,
            motor_deploy_efficiency=MOTOR_D,
            store_deploy_efficiency=STORE_D,
            motor_harvest_efficiency=MOTOR_H,
            store_harvest_efficiency=STORE_H,
            deploy_allowance_per_lap_j=DEPLOY_ALLOW_MJ * 1e6,
            reset_counters_after=sorted(LINE_AFTER),
        )
    rows = []
    lap = 1
    sess_d = sess_h = 0.0
    prev_d = prev_h = 0.0
    for k, s in enumerate(steps):
        # the ledger reports counters before the reset that follows a step, so from the next step on they hold the new lap
        d, h = s.lap_deploy_j, s.lap_harvest_j
        sess_d += d - prev_d if d >= prev_d else d
        sess_h += h - prev_h if h >= prev_h else h
        prev_d, prev_h = d, h
        if (k - lag) in LAP_LINE_AFTER:
            lap += 1
        if k % rate_steps == 0:
            rows.append(
                {
                    "driver_id": "KIG",
                    "sample_index": len(rows),
                    "elapsed_time_s": (k + 1) * FIELD_STEP,
                    "lap_number": lap,
                    "distance_m": -4.0 + 0.5 * k
                    if k <= START_LINE_AFTER
                    else (k - START_LINE_AFTER) * 0.5,
                    "energy_store_mj": s.energy_j / 1e6,
                    "ers_deploy_kw": max(0.0, PROFILE[k]) / 1000.0,
                    "ers_harvest_kw": max(0.0, -PROFILE[k]) / 1000.0,
                    "channels": {
                        "lap_deploy_mj": d / 1e6,
                        "lap_harvest_mj": h / 1e6,
                        "session_deploy_mj": sess_d / 1e6,
                        "session_harvest_mj": sess_h / 1e6,
                        **({} if extra_mj is None else {"ers_overtake_extra_mj": extra_mj}),
                    },
                }
            )
    return rows


def manifest(steps_per_sample=1, counting="store", harvest_allow_mj=HARVEST_ALLOW_MJ):
    bus = (
        {
            "ers_motor_deploy_efficiency_fraction": MOTOR_D,
            "ers_store_deploy_efficiency_fraction": STORE_D,
            "ers_motor_harvest_efficiency_fraction": MOTOR_H,
            "ers_store_harvest_efficiency_fraction": STORE_H,
        }
        if counting == "dc_bus"
        else {}
    )
    return {
        "conventions_version": "0.2" if counting == "dc_bus" else "0.1",
        "replay": {
            "world_parameters": {
                "energy_counting_point": counting,
                **bus,
                "field_update_step_s": FIELD_STEP,
                "force_loop_substep_s": 0.0005,
                "ers_deploy_efficiency_fraction": ETA_D,
                "ers_harvest_efficiency_fraction": ETA_H,
                "ers_deploy_allowance_per_lap_mj": DEPLOY_ALLOW_MJ,
                "ers_harvest_allowance_per_lap_mj": harvest_allow_mj,
                "ers_store_capacity_mj": CAP_MJ,
            },
            "trace": {"steps_per_sample": steps_per_sample},
            "drivers": ["KIG"],
        },
    }


@pytest.fixture
def settings():
    return ER.load_settings()


def codes(report):
    return sorted({f.code for f in report.findings})


def test_settings_come_from_config_with_a_status_line(settings, tmp_path):
    assert settings.status.startswith("ASSUMED")
    assert settings.step_residual_tolerance_mj > 0 and settings.total_residual_tolerance_mj > 0
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "step_residual_tolerance_mj: 1e-9\ntotal_residual_tolerance_mj: 1e-6\ncrossing_field_steps: 1\n"
    )
    with pytest.raises(ValueError, match="status"):
        ER.load_settings(bad)


def test_clean_synthetic_trace_closes_at_every_rate(settings):
    for rate in (1, 12):
        rows = synthetic(rate_steps=rate)
        report = ER.reconcile_energy(manifest(rate), rows, settings)
        assert report.findings == [], (rate, report.findings)
        r = report.drivers["KIG"]
        assert r.step_max_abs_mj < 1e-9 and r.race_abs_mj < 1e-9
        assert r.spilled_mj > 0, "the profile fills the store, so spill is observed and explained"
        assert r.resets_found == 3


def test_reset_one_step_late_is_allowed_two_steps_is_not(settings):
    assert ER.reconcile_energy(manifest(), synthetic(lag=1), settings).findings == []
    assert "reset_misplaced" in codes(ER.reconcile_energy(manifest(), synthetic(lag=3), settings))


def test_store_energy_created_from_nothing_is_caught(settings):
    rows = synthetic()
    rows[300]["energy_store_mj"] += 1e-5
    assert "energy_created" in codes(ER.reconcile_energy(manifest(), rows, settings))


def test_loss_without_the_store_being_full_is_caught(settings):
    rows = synthetic()
    for r in rows[150:]:
        r["energy_store_mj"] -= 1e-5  # a leak while the store is not at capacity
    assert "unexplained_loss" in codes(ER.reconcile_energy(manifest(), rows, settings))


def test_missing_reset_at_the_line_is_caught(settings):
    rows = synthetic()
    first_reset = next(
        i
        for i in range(1, len(rows))
        if rows[i]["channels"]["lap_deploy_mj"] < rows[i - 1]["channels"]["lap_deploy_mj"]
    )
    for r in rows[first_reset:]:
        r["channels"]["lap_deploy_mj"] += 0.3  # never resets
    assert {"reset_missing", "allowance_exceeded"} & set(
        codes(ER.reconcile_energy(manifest(), rows, settings))
    )


def test_a_lap_change_with_both_counters_at_zero_cannot_show_a_reset(settings):
    # a car that has not deployed or harvested yet (a standing start under the 50 km/h rule) has no counter to see fall
    rows = synthetic()
    j = (
        next(i for i in range(1, len(rows)) if rows[i]["lap"] != rows[i - 1]["lap"])
        if "lap" in rows[0]
        else None
    )
    if j is None:
        j = next(
            i
            for i in range(1, len(rows))
            if rows[i]["channels"]["lap_deploy_mj"] < rows[i - 1]["channels"]["lap_deploy_mj"]
        )
    for r in rows[max(0, j - 3) : j + 1]:
        r["channels"]["lap_deploy_mj"] = 0.0
        r["channels"]["lap_harvest_mj"] = 0.0
    assert "reset_missing" not in codes(ER.reconcile_energy(manifest(), rows, settings))


def test_deploy_allowance_exceeded_is_caught(settings):
    m = manifest()
    m["replay"]["world_parameters"]["ers_deploy_allowance_per_lap_mj"] = 0.005
    assert "allowance_exceeded" in codes(ER.reconcile_energy(m, synthetic(), settings))


def test_session_counter_must_follow_the_lap_counter(settings):
    rows = synthetic()
    for r in rows[200:]:
        r["channels"]["session_harvest_mj"] += 1e-4
    assert codes(ER.reconcile_energy(manifest(), rows, settings))


def test_store_outside_its_window_is_caught(settings):
    rows = synthetic()
    rows[10]["energy_store_mj"] = CAP_MJ * 1.5
    assert "store_outside_window" in codes(ER.reconcile_energy(manifest(), rows, settings))


def test_missing_world_parameters_are_refused(settings):
    m = manifest()
    del m["replay"]["world_parameters"]["ers_store_capacity_mj"]
    with pytest.raises(ValueError, match="ers_store_capacity_mj"):
        ER.reconcile_energy(m, synthetic(), settings)


def test_input_is_not_modified(settings):
    rows = synthetic()
    before = copy.deepcopy(rows)
    ER.reconcile_energy(manifest(), rows, settings)
    assert rows == before


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_real_one_lap_export_closes(tmp_path):
    from parc.runs.orchestrator import run_request
    from parc.runs.status import RunStatus
    from parc.runs.store import RunStore
    from parc.world import export_parquet as P
    from parc.world.export_engine import WorldExportEngine

    store = RunStore(tmp_path / "store")
    run_id = run_request(store, WorldExportEngine(), export_request(trace_hz=10, laps=1))
    assert store.status(run_id) is RunStatus.COMPLETED
    back = P.read_parquet_export(store.run_dir(run_id) / "outputs/export")
    report = ER.reconcile_energy(back.manifest, back.tables["traces"], ER.load_settings())
    assert report.findings == [], report.findings
    assert set(report.drivers) == {"KIG", "MUS"}


# --- the counting point (conventions 0.2): the DC bus ----------------------------------------------------------


def test_a_clean_dc_bus_trace_closes_at_every_rate(settings):
    for rate in (1, 12):
        rows = synthetic(rate_steps=rate, counting="dc_bus")
        report = ER.reconcile_energy(manifest(rate, counting="dc_bus"), rows, settings)
        assert report.findings == [], (rate, report.findings)
        r = report.drivers["KIG"]
        assert r.step_max_abs_mj < 1e-9 and r.race_abs_mj < 1e-9
        assert r.spilled_mj > 0, "the profile fills the store, so spill is observed and explained"
        assert report.counting_point == "dc_bus"


def test_the_store_path_is_unchanged_and_reports_its_counting_point(settings):
    report = ER.reconcile_energy(manifest(), synthetic(), settings)
    assert report.findings == [] and report.counting_point == "store"


def test_the_declared_counting_point_decides_the_relation(settings):
    # bus-counted data read as store-counted does not close: the branch is real, not decoration
    rows = synthetic(counting="dc_bus")
    wrong = manifest(counting="store")
    assert ER.reconcile_energy(wrong, rows, settings).findings
    # and store-counted data declared as bus-counted does not close either
    assert ER.reconcile_energy(
        manifest(counting="dc_bus"), synthetic(counting="store"), settings
    ).findings


def test_a_missing_or_unknown_counting_point_is_refused(settings):
    m = manifest()
    del m["replay"]["world_parameters"]["energy_counting_point"]
    with pytest.raises(ValueError, match="energy_counting_point"):
        ER.reconcile_energy(m, synthetic(), settings)
    m = manifest()
    m["replay"]["world_parameters"]["energy_counting_point"] = "shaft"
    with pytest.raises(ValueError, match="energy_counting_point"):
        ER.reconcile_energy(m, synthetic(), settings)


def test_the_counting_point_must_agree_with_the_conventions_version(settings):
    m = manifest(counting="dc_bus")
    m["conventions_version"] = "0.1"
    with pytest.raises(ValueError, match="conventions_version"):
        ER.reconcile_energy(m, synthetic(counting="dc_bus"), settings)
    m = manifest(counting="store")
    m["conventions_version"] = "0.2"
    with pytest.raises(ValueError, match="conventions_version"):
        ER.reconcile_energy(m, synthetic(), settings)


def test_a_dc_bus_manifest_without_the_split_is_refused(settings):
    m = manifest(counting="dc_bus")
    del m["replay"]["world_parameters"]["ers_store_harvest_efficiency_fraction"]
    with pytest.raises(ValueError, match="ers_store_harvest_efficiency_fraction"):
        ER.reconcile_energy(m, synthetic(counting="dc_bus"), settings)


def test_a_dc_bus_loss_without_a_full_store_is_still_caught(settings):
    rows = synthetic(counting="dc_bus")
    for r in rows[150:]:
        r["energy_store_mj"] -= 1e-5
    assert "unexplained_loss" in codes(
        ER.reconcile_energy(manifest(counting="dc_bus"), rows, settings)
    )


def test_the_overtake_extra_raises_the_recharge_allowance_only_when_the_export_says_it_was_in_force(
    settings,
):
    # the harvest counter reaches about 0.2 MJ on a lap here; an allowance of 0.15 MJ is exceeded unless the extra covers it
    tight = manifest(counting="dc_bus", harvest_allow_mj=0.15)
    no_extra = synthetic(counting="dc_bus", extra_mj=0.0)
    assert "allowance_exceeded" in codes(ER.reconcile_energy(tight, no_extra, settings))
    with_extra = synthetic(counting="dc_bus", extra_mj=0.1)
    assert ER.reconcile_energy(tight, with_extra, settings).findings == []
    # without the channel at all (an export that does not declare it) nothing raises the allowance
    assert "allowance_exceeded" in codes(
        ER.reconcile_energy(tight, synthetic(counting="dc_bus"), settings)
    )


def test_a_start_line_crossing_with_both_counters_at_zero_needs_no_visible_reset(
    settings, monkeypatch
):
    """A car on pole crosses the line a few metres after lights out before it has deployed or harvested anything: the
    World resets 0 to 0, which no trace can show. The 12-car rules-on export had this for KIG (sample 174)."""
    quiet_start = [0.0] * (START_LINE_AFTER + 1) + list(PROFILE[START_LINE_AFTER + 1 :])
    monkeypatch.setitem(globals(), "PROFILE", quiet_start)
    for counting in ("store", "dc_bus"):
        rows = synthetic(counting=counting)
        assert rows[START_LINE_AFTER]["channels"]["lap_deploy_mj"] == 0.0
        report = ER.reconcile_energy(manifest(counting=counting), rows, settings)
        assert "reset_missing" not in {f.code for f in report.findings}, report.findings
        assert report.findings == [], report.findings


def test_a_start_line_crossing_with_counters_above_zero_still_needs_its_reset(settings):
    rows = synthetic()
    cross = next(i for i, r in enumerate(rows) if r["distance_m"] >= 0)
    assert rows[cross - 1]["channels"]["lap_deploy_mj"] > 0.0
    for r in rows[cross:]:  # the World forgets the reset: counters carry on from before the line
        r["channels"]["lap_deploy_mj"] += rows[cross - 1]["channels"]["lap_deploy_mj"]
    report = ER.reconcile_energy(manifest(), rows, settings)
    assert report.findings  # reported as something (the reset is not there)

"""EXPERIMENTAL real_run with partial data: mode choice, preliminary holdout, labels everywhere. Synthetic fixtures
only: no FastF1 cache, no 2025 anywhere."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from parc.learn import calibrate_real as cal
from parc.learn import real_run as rr

N = 14


def _frame(seed: int, comp_off: float) -> pd.DataFrame:
    """Two drivers on N laps, one stop for AAA, MEDIUM-only for BBB (same shape as the calibration fixtures)."""
    rng = np.random.default_rng(seed)
    rows = []
    for drv, stints in (("AAA", [("SOFT", 1, 7), ("HARD", 8, N)]), ("BBB", [("MEDIUM", 1, N)])):
        for comp, a, b in stints:
            for lap in range(a, b + 1):
                age = lap - a + 1
                off = {"SOFT": -0.5 + comp_off, "MEDIUM": 0.0, "HARD": 0.4}[comp]
                deg = {"SOFT": 0.10, "MEDIUM": 0.07, "HARD": 0.04}[comp]
                t = 90.0 + off + deg * age + 0.03 * (N - lap) + rng.normal(0, 0.03)
                pit_in = drv == "AAA" and lap == 7
                pit_out = drv == "AAA" and lap == 8
                if pit_in or pit_out:
                    t += 10.0
                rows.append(
                    {
                        "driver": drv,
                        "lap": lap,
                        "lap_time_s": t,
                        "compound": comp,
                        "tyre_age": age,
                        "pit_in": pit_in,
                        "pit_out": pit_out,
                        "track_status": "1",
                        "is_accurate": True,
                        "position": 1 if drv == "AAA" else 2,
                    }
                )
    return pd.DataFrame(rows)


def _write_built(root, rid: str, seed: int) -> None:
    d = root / rid
    d.mkdir(parents=True)
    _frame(seed, 0.0).to_parquet(d / "features.parquet")
    (root / f"{rid}.status.json").write_text(json.dumps({"status": "built"}), encoding="utf-8")
    (root / f"{rid}.features.status.json").write_text(
        json.dumps({"status": "built"}), encoding="utf-8"
    )


def _ids(year: int, names: list[str]) -> list[str]:
    return [f"{year}_{n}" for n in names]


def test_mode_is_proper_only_with_enough_fit_and_2024_races():
    proper = _ids(2022, [f"c{i}" for i in range(6)]) + _ids(2024, ["e0", "e1", "e2"])
    assert rr.choose_mode(proper) == rr.PROPER
    # enough 2022 races but no 2024 races: partial
    assert rr.choose_mode(_ids(2022, [f"c{i}" for i in range(6)])) == rr.PRELIMINARY
    # 2024 present but too few fit races
    assert rr.choose_mode(_ids(2022, ["a", "b"]) + _ids(2024, ["e0", "e1", "e2"])) == rr.PRELIMINARY


def test_preliminary_split_holds_out_latest_rounds_and_all_2024():
    ids = _ids(2022, ["a", "b", "c", "d", "e", "f"]) + _ids(2024, ["z"])
    rounds = {
        "2022_a": 1,
        "2022_b": 2,
        "2022_c": 3,
        "2022_d": 4,
        "2022_e": 5,
        "2022_f": 6,
        "2024_z": 1,
    }
    fit, hold = rr.preliminary_split(ids, rounds)
    assert fit == ["2022_a", "2022_b", "2022_c", "2022_d"]
    assert hold == ["2022_e", "2022_f", "2024_z"]
    assert not set(fit) & set(hold)


def test_round_order_reads_small_config_contract_without_track_a_import(tmp_path):
    (tmp_path / "2024.yaml").write_text(
        "races:\n  - race_id: 2024_monza\n    round: 16\n  - race_id: 2024_suzuka\n    round: 4\n",
        encoding="utf-8",
    )
    assert rr._rounds(tmp_path) == {"2024_monza": 16, "2024_suzuka": 4}


def test_preliminary_split_two_races_holds_out_the_last():
    fit, hold = rr.preliminary_split(_ids(2022, ["a", "b"]), {})
    assert fit == ["2022_a"] and hold == ["2022_b"]


def test_preliminary_split_one_race_leaves_nothing_to_grade():
    fit, hold = rr.preliminary_split(_ids(2022, ["a"]), {})
    assert fit == ["2022_a"] and hold == []


def test_preliminary_split_refuses_2025():
    with pytest.raises(cal.YearGuardError):
        rr.preliminary_split(["2022_a", "2025_monza"], {})


def test_end_to_end_preliminary_labels_everything_and_grades_unseen_circuit(tmp_path):
    root = tmp_path / "clean"
    for i, name in enumerate(["monza", "spa", "suzuka", "zandvoort"]):
        _write_built(root, f"2022_{name}", seed=i)
    out = tmp_path / "out"
    rc = rr.main(
        [
            "--clean-root",
            str(root),
            "--out",
            str(out),
            "--episodes",
            "200",
            "--workers",
            "1",
            "--config-dir",
            str(tmp_path / "no_config"),
        ]
    )
    assert rc == 0
    cal_doc = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
    ev = json.loads((out / "eval.json").read_text(encoding="utf-8"))

    assert cal_doc["label"] == rr.PRELIMINARY and cal_doc["mode"] == rr.PRELIMINARY
    assert cal_doc["holdout_races"] == [
        "2022_zandvoort"
    ]  # last of four with no round config (id order)
    assert cal_doc["fit_races"] == ["2022_monza", "2022_spa", "2022_suzuka"]
    assert cal_doc["valid_years"] == [] and cal_doc["valid_races"] == []
    assert all(b["mode_label"] == rr.PRELIMINARY for b in cal_doc["circuits"].values())

    s = ev["summary"]
    assert s["label"] == rr.PRELIMINARY and s["mode"] == rr.PRELIMINARY
    assert s["n_graded"] >= 1
    assert rr.PRELIMINARY in s["warning"]
    rec = ev["races"][0]
    assert rec["race_id"] == "2022_zandvoort"
    assert rec["label"] == rr.PRELIMINARY
    assert rec["policy_block"] == "POOLED_UNSEEN_CIRCUIT"
    # every output carries the label
    assert rr.PRELIMINARY in json.dumps(cal_doc) and rr.PRELIMINARY in json.dumps(ev)


def test_insufficient_single_race_writes_reason_and_exits_zero(tmp_path):
    root = tmp_path / "clean"
    _write_built(root, "2022_monza", seed=0)
    out = tmp_path / "out"
    rc = rr.main(
        [
            "--clean-root",
            str(root),
            "--out",
            str(out),
            "--episodes",
            "50",
            "--workers",
            "1",
            "--config-dir",
            str(tmp_path / "no_config"),
        ]
    )
    assert rc == 0
    cal_doc = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
    ev = json.loads((out / "eval.json").read_text(encoding="utf-8"))
    assert cal_doc["status"] == "NOT_CALIBRATED" and cal_doc["label"] == rr.PRELIMINARY
    assert ev["summary"]["n_graded"] == 0 and "reason" in ev["summary"]

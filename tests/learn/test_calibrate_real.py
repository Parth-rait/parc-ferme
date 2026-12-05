"""EXPERIMENTAL calibration of the pit env: year guard, split, discovery, fit recovery, calibrated env. Synthetic fixtures
only: no FastF1 cache, no real timing data, no 2025 anywhere."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from parc.learn import calibrate_real as cal
from parc.learn.env_pit import PitParams
from parc.learn.real_env import (
    RaceEnv,
    fixed_realised,
    oracle_cost,
    params_from_calibration,
    replay_cost,
)

DEG = {"SOFT": 0.10, "MEDIUM": 0.07, "HARD": 0.04}
OFF = {"SOFT": -0.5, "MEDIUM": 0.0, "HARD": 0.4}
FUEL = 0.03
N = 14


def _race_frame(seed: int, sc_lap: int | None = None) -> tuple[pd.DataFrame, int]:
    """Two drivers, same N laps. Driver A: SOFT then HARD, one stop at lap 7. Driver B: MEDIUM, no stop."""
    rng = np.random.default_rng(seed)
    rows = []
    for drv, stints in (("AAA", [("SOFT", 1, 7), ("HARD", 8, N)]), ("BBB", [("MEDIUM", 1, N)])):
        for comp, a, b in stints:
            for lap in range(a, b + 1):
                age = lap - a + 1
                t = 90.0 + OFF[comp] + DEG[comp] * age + FUEL * (N - lap) + rng.normal(0, 0.03)
                pit_in = drv == "AAA" and lap == 7
                pit_out = drv == "AAA" and lap == 8
                if pit_in or pit_out:
                    t += 10.0
                sc = sc_lap == lap
                if sc:
                    t += 4.0
                rows.append({
                    "driver": drv, "lap": lap, "lap_time_s": t, "compound": comp, "tyre_age": age,
                    "pit_in": pit_in, "pit_out": pit_out, "track_status": "4" if sc else "1",
                    "is_accurate": True, "position": 1 if drv == "AAA" else 2,
                })
    return pd.DataFrame(rows), N


def test_guard_refuses_2025_and_outside_years():
    with pytest.raises(cal.YearGuardError):
        cal.guard_years(["2025_monza"])
    with pytest.raises(cal.YearGuardError):
        cal.guard_years(["2021_monza"])
    with pytest.raises(cal.YearGuardError):
        cal.guard_years(["monza"])
    cal.guard_years(["2022_monza", "2023_spa", "2024_suzuka"])


def test_split_is_by_season_and_refuses_2025():
    fit, valid = cal.split_ids(["2023_spa", "2022_monza", "2024_suzuka"])
    assert fit == ["2022_monza", "2023_spa"]
    assert valid == ["2024_suzuka"]
    with pytest.raises(cal.YearGuardError):
        cal.split_ids(["2022_monza", "2025_monza"])


def test_discover_reads_only_built_2022_to_2024(tmp_path):
    for rid, status in (("2022_monza", "built"), ("2024_suzuka", "built"), ("2023_spa", "refused")):
        d = tmp_path / rid
        d.mkdir()
        (d / "features.parquet").write_bytes(b"")
        (tmp_path / f"{rid}.status.json").write_text(json.dumps({"status": status}), encoding="utf-8")
        (tmp_path / f"{rid}.features.status.json").write_text("{}", encoding="utf-8")
    # a 2025 race that is built must still never be listed
    d25 = tmp_path / "2025_monza"
    d25.mkdir()
    (d25 / "features.parquet").write_bytes(b"")
    (tmp_path / "2025_monza.status.json").write_text(json.dumps({"status": "built"}), encoding="utf-8")
    assert cal.discover(tmp_path) == ["2022_monza", "2024_suzuka"]


def test_huber_recovers_known_coefficients():
    df1, n1 = _race_frame(1)
    df2, n2 = _race_frame(2, sc_lap=5)
    races = {"2022_x": (df1, n1), "2023_x": (df2, n2)}
    out = cal.calibrate_group("x", races, ["2022_x", "2023_x"], "MEASURED", np.random.default_rng(0))
    assert out["label"] == "MEASURED"
    assert sorted(out["fit_races"]) == ["2022_x", "2023_x"]
    for c in DEG:
        assert abs(out["deg_s_per_lap"][c]["value"] - DEG[c]) < 0.01, c
    assert abs(out["fuel_s_per_lap"]["value"] - FUEL) < 0.01
    assert abs(out["offsets_s"]["HARD"]["value"] - OFF["HARD"]) < 0.05
    assert out["pit_loss_s"]["n"] == 2  # one stop per race, both green
    assert abs(out["pit_loss_s"]["value"] - 20.0) < 1.0  # in-lap and out-lap each carry +10 s
    assert 0.0 < out["sc_rate_per_lap"]["value"] < 0.2
    assert out["deg_s_per_lap"]["SOFT"]["lo"] <= out["deg_s_per_lap"]["SOFT"]["value"] <= out["deg_s_per_lap"]["SOFT"]["hi"]


def test_params_from_calibration_builds_valid_pit_params():
    df1, n1 = _race_frame(1)
    df2, n2 = _race_frame(2)
    races = {"2022_x": (df1, n1), "2023_x": (df2, n2)}
    block = cal.calibrate_group("x", races, ["2022_x", "2023_x"], "MEASURED", np.random.default_rng(0))
    block["laps"]["value"] = float(N)
    kw, labels = params_from_calibration(block)
    p = PitParams(**kw)  # every key is a real PitParams field
    assert p.laps == N
    assert p.deg_s_per_lap[0] > p.deg_s_per_lap[2]
    assert labels["sc_pit_factor"]["label"] == "ASSUMED"
    assert labels["two_compound_min"]["label"] == "RULE"


def test_calibrated_env_fixed_realised_is_deterministic_and_oracle_bounds_actual():
    df1, n1 = _race_frame(1)
    races = {"2022_x": (df1, n1), "2023_x": (df1, n1)}
    block = cal.calibrate_group("x", races, ["2022_x", "2023_x"], "MEASURED", np.random.default_rng(0))
    block["laps"]["value"] = float(N)
    kw, _ = params_from_calibration(block)
    kw["start_compound"] = 0
    real = fixed_realised(kw, [False] * N, 22.0)
    a = RaceEnv(0, kw, fixed_real=real)
    b = RaceEnv(99, kw, fixed_real=real)
    assert a.reset() == b.reset()
    opt, plan = oracle_cost(kw, real)
    # the actual one-stop strategy, S to H at lap 7, is legal here and cannot beat the hindsight optimum
    actual = (0, 0, 0, 0, 0, 0, 3) + (0,) * (N - 7)
    cost, err = replay_cost(kw, real, actual)
    assert err is None
    assert cost >= opt - 1e-9
    # a real race's SC flags reach the env unchanged
    sc = [False] * N
    sc[3] = True
    assert fixed_realised(kw, sc, 22.0).sc[3] is True

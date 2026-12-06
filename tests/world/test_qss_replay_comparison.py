"""QSS against a World replay lap, at the same lap fraction (model against model, no tolerance, no verdict).

The track is a synthetic circle written as a World track_data.json and loaded through the real loader, so the test
needs neither the registered inputs nor the qss_inputs module. The replay is shaped like build_hpc_lap_replay's output.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from parc.lab.track_io import load_world_track_data
from parc.world.qss_replay_comparison import compare_qss_to_world

RADIUS_M = 200.0
N_SAMPLES = 200
N_FRAMES = 600


def write_circle_track(root: Path) -> Path:
    samples = []
    for i in range(N_SAMPLES):
        theta = 2.0 * math.pi * i / N_SAMPLES
        # World frame: y is up, so the Lab frame (x, -z) is (R cos, R sin).
        samples.append(
            {"p": [RADIUS_M * math.cos(theta), 0.0, -RADIUS_M * math.sin(theta)], "w": 12.0}
        )
    path = root / "track_data.json"
    path.write_text(
        json.dumps({"metadata": {"shortName": "circle"}, "samples": samples}), encoding="utf-8"
    )
    return path


def load_circle(tmp_path: Path):
    return load_world_track_data(write_circle_track(tmp_path), ds_m=5.0, curvature_window_m=0.0)


def make_replay(
    track,
    *,
    speed=20.0,
    lap_time=60.0,
    distance_scale=1.0,
    angle_shift=0.0,
    speed_fn=None,
    first_distance=None,
):
    length = float(np.sum(track.corridor.ds_m))
    step = length / N_FRAMES
    frames = []
    for i in range(N_FRAMES):
        theta = 2.0 * math.pi * i / N_FRAMES + angle_shift
        v = speed_fn(i / N_FRAMES) if speed_fn is not None else speed
        distance = i * step * distance_scale
        if i == 0 and first_distance is not None:
            distance = first_distance
        frames.append(
            {
                "t_s": i * lap_time / N_FRAMES,
                "distance_m": distance,
                "position_m": [RADIUS_M * math.cos(theta), 0.0, -RADIUS_M * math.sin(theta)],
                "speed_mps": float(v),
            }
        )
    return {
        "schema": "parc.world.hpc_replay/1",
        "session": {"lap_time_s": lap_time},
        "frames": frames,
    }


def qss_for(track, *, speed=21.0, lap_time=62.0, speed_fn=None):
    n = len(track.corridor.ds_m)
    nodes = np.arange(n) / n
    values = speed_fn(nodes) if speed_fn is not None else np.full(n, speed)
    return {
        "speed_mps": [float(x) for x in values],
        "lap_time_s": lap_time,
        "converged": True,
        "max_lateral_utilisation": 0.9,
    }


def test_constant_speeds_give_exact_metrics_and_no_verdict(tmp_path):
    track = load_circle(tmp_path)
    result = compare_qss_to_world(qss_for(track), track, make_replay(track))

    assert result["qss_lap_time_s"] == pytest.approx(62.0)
    assert result["world_lap_time_s"] == pytest.approx(60.0)
    assert result["delta_s"] == pytest.approx(2.0)
    assert result["delta_pct"] == pytest.approx(100.0 * 2.0 / 60.0)
    assert result["speed_mae_mps"] == pytest.approx(1.0)
    assert result["speed_rmse_mps"] == pytest.approx(1.0)
    assert result["speed_max_abs_mps"] == pytest.approx(1.0)
    assert result["n_dropped"] == 0
    assert result["verdict"] == "NOT_REVIEWED"
    assert result["length_check"]["rel"] < 0.01
    assert result["projection_check"]["median_abs_fraction_error"] < 0.005


def test_profile_is_aligned_and_made_of_plain_floats(tmp_path):
    track = load_circle(tmp_path)
    result = compare_qss_to_world(qss_for(track), track, make_replay(track))
    profile = result["profile"]
    keys = ("fraction", "distance_m", "qss_speed_mps", "world_speed_mps")
    lengths = {len(profile[k]) for k in keys}
    assert lengths == {result["n_world_samples"] - result["n_dropped"]}
    for key in keys:
        assert isinstance(profile[key], list)
        assert all(type(v) is float for v in profile[key])
    assert all(0.0 <= f < 1.0 for f in profile["fraction"])


def test_speed_error_matches_an_independent_recomputation_from_the_profile(tmp_path):
    track = load_circle(tmp_path)
    qss = qss_for(track, speed_fn=lambda f: 20.0 + 2.0 * np.sin(2.0 * np.pi * f))
    replay = make_replay(track, speed_fn=lambda f: 20.0 + 1.5 * np.cos(4.0 * np.pi * f))
    result = compare_qss_to_world(qss, track, replay)

    d = np.array(result["profile"]["distance_m"])
    lab = np.array(result["profile"]["qss_speed_mps"])
    world = np.array(result["profile"]["world_speed_mps"])
    weights = np.append(np.diff(d), d[-1] - d[-2])
    error = lab - world
    mae = float(np.sum(weights * np.abs(error)) / np.sum(weights))
    rmse = float(math.sqrt(np.sum(weights * error**2) / np.sum(weights)))
    assert result["speed_mae_mps"] == pytest.approx(mae, rel=1e-9)
    assert result["speed_rmse_mps"] == pytest.approx(rmse, rel=1e-9)
    assert result["speed_max_abs_mps"] == pytest.approx(float(np.max(np.abs(error))))


def test_refuses_when_the_world_lap_length_differs_from_the_geometry(tmp_path):
    track = load_circle(tmp_path)
    replay = make_replay(track, distance_scale=1.05)
    with pytest.raises(ValueError, match="length"):
        compare_qss_to_world(qss_for(track), track, replay)


def test_refuses_when_world_positions_do_not_lie_on_the_geometry(tmp_path):
    track = load_circle(tmp_path)
    replay = make_replay(track, angle_shift=math.pi / 2.0)
    with pytest.raises(ValueError, match="projection"):
        compare_qss_to_world(qss_for(track), track, replay)


def test_drops_and_counts_a_sample_before_the_start_line(tmp_path):
    track = load_circle(tmp_path)
    replay = make_replay(track, first_distance=-0.5)
    result = compare_qss_to_world(qss_for(track), track, replay)
    assert result["n_dropped"] == 1
    assert result["n_world_samples"] == N_FRAMES
    assert len(result["profile"]["fraction"]) == N_FRAMES - 1


def test_refuses_a_qss_speed_array_of_the_wrong_length(tmp_path):
    track = load_circle(tmp_path)
    qss = qss_for(track)
    qss["speed_mps"] = qss["speed_mps"][:-1]
    with pytest.raises(ValueError, match="speed"):
        compare_qss_to_world(qss, track, make_replay(track))

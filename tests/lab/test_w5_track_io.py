"""Closed-circuit loaders: TUMFTM CSV (data only) and the World's track_data.json, in the Lab frame.

Lab frame: right-handed X, Y; curvature and lateral offset positive to the LEFT of travel. The World stores
offsets positive to the right and positions as (x, y_up, z); the Lab maps (X, Y) = (x, -z) and offset_left = -offset_right.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from parc.lab.track_io import load_tumftm_csv, load_world_track_data

ROOT = Path(__file__).resolve().parents[2]
RISE = ROOT / "world" / "public" / "tracks" / "rwanda_official_short" / "track_data.json"
MONZA = ROOT / "data" / "sources" / "tumftm" / "e59595d1f357" / "tracks" / "Monza.csv"


def write_circle_csv(path: Path, radius=100.0, n=240, left=5.0, right=6.0, ccw=True):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    t = t if ccw else -t
    lines = ["# x_m,y_m,w_tr_right_m,w_tr_left_m"]
    for a in t:
        lines.append(f"{radius * np.cos(a):.6f},{radius * np.sin(a):.6f},{right},{left}")
    path.write_text("\n".join(lines) + "\n")


def test_ccw_circle_has_positive_curvature_and_correct_widths(tmp_path):
    csv = tmp_path / "circle.csv"
    write_circle_csv(csv, ccw=True)
    track = load_tumftm_csv(csv, ds_m=10.0)
    c = track.corridor
    assert np.allclose(c.curvature_inv_m, 0.01, rtol=2e-3)
    assert c.length_m == pytest.approx(2 * np.pi * 100.0, rel=1e-3)
    assert np.allclose(c.left_width_m, 5.0) and np.allclose(c.right_width_m, 6.0)


def test_cw_circle_has_negative_curvature(tmp_path):
    csv = tmp_path / "circle_cw.csv"
    write_circle_csv(csv, ccw=False)
    track = load_tumftm_csv(csv, ds_m=10.0)
    assert np.allclose(track.corridor.curvature_inv_m, -0.01, rtol=2e-3)


def test_inside_of_a_ccw_circle_is_positive_offset(tmp_path):
    csv = tmp_path / "circle.csv"
    write_circle_csv(csv, ccw=True)
    track = load_tumftm_csv(csv, ds_m=10.0)
    # left normal of a CCW circle points to the centre: a positive offset shortens the radius
    nx, ny = track.left_normal_xy[:, 0], track.left_normal_xy[:, 1]
    x, y = track.centreline_xy[:, 0], track.centreline_xy[:, 1]
    assert np.all(x * nx + y * ny < 0)  # normal points toward the origin


def test_tumftm_track_has_no_world_track_hash(tmp_path):
    csv = tmp_path / "circle.csv"
    write_circle_csv(csv)
    track = load_tumftm_csv(csv, ds_m=10.0)
    assert track.world_track_hash is None
    assert track.source_hash == "sha256:" + hashlib.sha256(csv.read_bytes()).hexdigest()


@pytest.mark.skipif(not MONZA.exists(), reason="TUMFTM clone not on disk")
def test_monza_loads_with_the_measured_length_and_bounded_curvature():
    track = load_tumftm_csv(MONZA, ds_m=10.0, curvature_window_m=60.0)
    c = track.corridor
    # smoothing is a moving average on the fine grid: total turning stays within 0.1 rad of a full circuit
    assert abs(abs(np.sum(c.curvature_inv_m * c.ds_m)) - 2 * np.pi) < 0.1
    assert c.length_m == pytest.approx(5790.2, rel=0.005)  # MEASURED in W4_INVENTORY.json
    assert np.max(np.abs(c.curvature_inv_m)) < 0.1  # radius > 10 m everywhere
    assert np.sum(c.curvature_inv_m * c.ds_m) == pytest.approx(2 * np.pi, abs=0.15) or np.sum(
        c.curvature_inv_m * c.ds_m
    ) == pytest.approx(-2 * np.pi, abs=0.15)
    assert np.all(c.left_width_m > 2) and np.all(c.right_width_m > 2)


def test_rise_loads_in_the_lab_frame_with_the_world_track_hash():
    track = load_world_track_data(RISE, ds_m=10.0)
    c = track.corridor
    doc = json.loads(RISE.read_text())
    assert c.length_m == pytest.approx(doc["metadata"]["lengthMeters"], rel=0.01)
    assert track.world_track_hash == "sha256:" + hashlib.sha256(RISE.read_bytes()).hexdigest()
    # RISE is anticlockwise: net turning is +2 pi to the left in the Lab frame
    assert np.sum(c.curvature_inv_m * c.ds_m) == pytest.approx(2 * np.pi, abs=0.15)
    assert 6.0 <= float(np.min(c.left_width_m)) and float(np.max(c.right_width_m)) <= 7.6


def test_world_racing_line_offset_sign_maps_to_the_lab_frame():
    track = load_world_track_data(RISE, ds_m=5.0)
    doc = json.loads(RISE.read_text())
    errors = []
    for sample in doc["samples"][::40]:
        px, py = sample["p"][0], -sample["p"][2]
        rx, ry = sample["r"][0], -sample["r"][2]
        d = np.hypot(track.centreline_xy[:, 0] - px, track.centreline_xy[:, 1] - py)
        k = int(np.argmin(d))
        left = track.left_normal_xy[k]
        lab_offset_left = (rx - track.centreline_xy[k, 0]) * left[0] + (
            ry - track.centreline_xy[k, 1]
        ) * left[1]
        errors.append(abs(lab_offset_left - (-sample["ro"])))
    assert max(errors) < 0.6

"""W5 free-trajectory OCP: boundaries with car width, initialisations, mesh convergence, styles as constraints."""

import numpy as np
import pytest

from parc.lab.compliance import check_compliance
from parc.lab.free_trajectory import solve_free_trajectory_min_time
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.qss import solve_qss
from parc.lab.styles import LateralBand, make_style
from parc.lab.track import TrackCorridor

HALF_WIDTH = 0.95  # ASSUMED (config/lab/w5_study.json car.half_width_m)


@pytest.fixture
def ggv(capability_path):
    return envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope


def stadium(ds_m: float, straight=400.0, radius=100.0, half_width=7.0) -> TrackCorridor:
    """Two straights joined by two semicircles, anticlockwise (curvature +1/R on the turns)."""
    length = 2 * straight + 2 * np.pi * radius
    n = int(round(length / ds_m))
    ds = length / n
    s = np.arange(n) * ds
    kappa = np.zeros(n)
    turn1 = (s >= straight) & (s < straight + np.pi * radius)
    turn2 = (s >= 2 * straight + np.pi * radius) & (s < length)
    kappa[turn1 | turn2] = 1.0 / radius
    return TrackCorridor(np.full(n, ds), kappa, np.full(n, half_width), np.full(n, half_width), name="stadium")


def test_car_half_width_keeps_the_car_side_inside(ggv):
    track = stadium(30.0)
    r = solve_free_trajectory_min_time(
        track, ggv, boundary_margin_m=0.10, car_half_width_m=HALF_WIDTH
    )
    limit = 7.0 - 0.10 - HALF_WIDTH
    assert np.max(np.abs(r.lateral_offset_m)) <= limit + 1e-5
    assert np.max(np.abs(r.lateral_offset_m)) > limit - 0.3  # the line really uses the corridor


def test_free_line_beats_centreline_and_has_no_envelope_violation(ggv):
    track = stadium(30.0)
    centre = solve_qss(track.centreline(), ggv).lap_time_s
    r = solve_free_trajectory_min_time(track, ggv, car_half_width_m=HALF_WIDTH)
    assert r.solver_status == "Solve_Succeeded"
    assert r.lap_time_s < centre
    report = check_compliance(
        ggv,
        curvature_inv_m=r.path_curvature_inv_m,
        path_ds_m=r.path_segment_length_m,
        speed_mps=r.speed_mps,
    )
    assert report.ok, report


def test_several_initialisations_agree_within_the_registered_spread(ggv, w5_study):
    track = stadium(30.0)
    n = len(track.ds_m)
    avail = 7.0 - 0.25 - HALF_WIDTH
    rng = np.random.default_rng(20260603)
    starts = {
        "centre": None,
        "ramp": np.linspace(-0.5, 0.5, n) * avail,
        "random": rng.uniform(-0.3, 0.3, n) * avail,
        "outside": np.full(n, 0.8 * avail),
    }
    times = {}
    for name, offsets in starts.items():
        r = solve_free_trajectory_min_time(
            track, ggv, car_half_width_m=HALF_WIDTH, initial_offsets_m=offsets
        )
        assert r.solver_status == "Solve_Succeeded", name
        times[name] = r.lap_time_s
    spread = max(times.values()) - min(times.values())
    assert spread <= w5_study["initialisation_spread"]["lap_time_spread_s_max"], times


def test_mesh_convergence_of_the_free_line(ggv, w5_study):
    times = []
    for ds in w5_study["mesh_convergence"]["free_line_ds_m"]:
        r = solve_free_trajectory_min_time(stadium(float(ds)), ggv, car_half_width_m=HALF_WIDTH)
        assert r.solver_status == "Solve_Succeeded"
        times.append(r.lap_time_s)
    d1, d2 = abs(times[0] - times[1]), abs(times[1] - times[2])
    assert d2 <= d1 + 1e-9, times
    assert d2 <= w5_study["mesh_convergence"]["lap_time_change_between_last_two_meshes_s_max"]


def test_styles_are_nested_constraints_not_offsets(ggv, w5_study):
    track = stadium(30.0)
    tol = w5_study["style_order"]["tolerance_s"]
    laps = {}
    for name in ("qualifying", "race_pace", "tyre_saving"):
        style = make_style(name)
        r = solve_free_trajectory_min_time(track, ggv, car_half_width_m=HALF_WIDTH, style=style)
        assert r.solver_status == "Solve_Succeeded"
        assert r.style_name == name
        report = check_compliance(
            ggv,
            curvature_inv_m=r.path_curvature_inv_m,
            path_ds_m=r.path_segment_length_m,
            speed_mps=r.speed_mps,
            grip_cap=style.grip_cap,
        )
        assert report.ok, (name, report)
        laps[name] = r.lap_time_s
    assert laps["race_pace"] >= laps["qualifying"] - tol
    assert laps["tyre_saving"] >= laps["race_pace"] - tol
    assert laps["tyre_saving"] > laps["qualifying"] + 0.1  # the cap really binds


def test_tyre_saving_uses_less_grip_than_qualifying(ggv):
    track = stadium(30.0)
    q = solve_free_trajectory_min_time(track, ggv, car_half_width_m=HALF_WIDTH)
    t = solve_free_trajectory_min_time(
        track, ggv, car_half_width_m=HALF_WIDTH, style=make_style("tyre_saving")
    )
    assert t.max_lateral_utilisation <= 0.93 + 1e-6 < q.max_lateral_utilisation


def test_defend_holds_the_inside_in_its_band_and_costs_time(ggv):
    track = stadium(30.0)
    # braking zone into the first turn: s from 330 m to 400 m; the inside of an anticlockwise turn is left (+)
    band = LateralBand(330.0, 400.0, 3.0, 5.0)
    race = solve_free_trajectory_min_time(
        track, ggv, car_half_width_m=HALF_WIDTH, style=make_style("race_pace")
    )
    defend = solve_free_trajectory_min_time(
        track,
        ggv,
        car_half_width_m=HALF_WIDTH,
        style=make_style("defend", lateral_bands=(band,)),
    )
    s = np.concatenate([[0.0], np.cumsum(track.ds_m)[:-1]])
    inside = (s >= 330.0) & (s <= 400.0)
    assert np.all(defend.lateral_offset_m[inside] >= 3.0 - 1e-6)
    assert defend.lap_time_s >= race.lap_time_s - 0.05


def test_below_lowest_knot_corner_is_reported_not_silently_extrapolated(ggv):
    # a 5 m radius hairpin needs about 9 m/s < 15 m/s, the World's lowest knot
    n = 40
    length = 2 * np.pi * 5.0
    track = TrackCorridor(
        np.full(n, length / n), np.full(n, 0.2), np.full(n, 3.0), np.full(n, 3.0), name="hairpin"
    )
    with pytest.raises((ValueError, RuntimeError)):
        solve_free_trajectory_min_time(track, ggv)

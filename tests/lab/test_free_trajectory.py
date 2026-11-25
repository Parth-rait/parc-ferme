import numpy as np
import pytest

from parc.lab.envelope import GGVEnvelope
from parc.lab.free_trajectory import solve_free_trajectory_min_time
from parc.lab.qss import solve_qss
from parc.lab.track import TrackCorridor


def circular_corridor(nodes: int = 80) -> TrackCorridor:
    radius = 200.0
    length = 2.0 * np.pi * radius
    return TrackCorridor(
        ds_m=np.full(nodes, length / nodes),
        curvature_inv_m=np.full(nodes, 1.0 / radius),
        left_width_m=np.full(nodes, 6.0),
        right_width_m=np.full(nodes, 6.0),
        name="synthetic circular corridor",
    )


def constant_envelope() -> GGVEnvelope:
    return GGVEnvelope(
        speed_mps=np.array([0.0, 40.0, 80.0]),
        lateral_fraction=np.array([0.0, 0.5, 1.0]),
        lateral_max_mps2=np.array([18.0, 18.0, 18.0]),
        drive_ax_mps2=np.array([[8.0, 6.0, 0.0]] * 3),
        brake_ax_mps2=np.array([[12.0, 9.0, 0.0]] * 3),
        source="synthetic-circle-test",
        world_commit="test-only",
    )


def test_free_trajectory_uses_corridor_and_improves_circle_line():
    track = circular_corridor()
    envelope = constant_envelope()
    centreline = solve_qss(track.centreline(), envelope)
    result = solve_free_trajectory_min_time(track, envelope)

    assert result.solver_status == "Solve_Succeeded"
    assert result.lap_time_s < centreline.lap_time_s
    assert np.min(result.lateral_offset_m) > 5.5
    assert np.max(result.lateral_offset_m) <= 5.75 + 1e-5
    assert result.minimum_frenet_scale > 0.20
    assert result.max_lateral_utilisation <= 1.0 + 1e-6
    assert result.dynamics_residual_max_m2ps2 < 1e-7
    assert np.all(result.path_segment_length_m > 0)


def test_free_trajectory_respects_boundary_margin():
    track = circular_corridor()
    with pytest.raises(ValueError, match="no usable track corridor"):
        solve_free_trajectory_min_time(track, constant_envelope(), boundary_margin_m=6.0)


def test_track_corridor_rejects_non_finite_widths():
    with pytest.raises(ValueError, match="finite"):
        TrackCorridor(
            ds_m=np.ones(8),
            curvature_inv_m=np.zeros(8),
            left_width_m=np.array([3.0] * 7 + [float("nan")]),
            right_width_m=np.full(8, 3.0),
        )

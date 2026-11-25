import numpy as np
import pytest

from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import solve_qss


def test_ggv_interpolates_speed_and_lateral_demand(envelope):
    limits = envelope.longitudinal_limits(40.0, 0.0)
    assert limits.drive_mps2 == pytest.approx(8.5)
    assert limits.brake_mps2 == pytest.approx(13.5)
    assert limits.lateral_max_mps2 == pytest.approx(18.0)
    corner = envelope.longitudinal_limits(40.0, 9.0)
    assert corner.drive_mps2 < limits.drive_mps2
    assert corner.brake_mps2 < limits.brake_mps2


def test_ggv_rejects_mismatched_matrix_shape():
    with pytest.raises(ValueError):
        GGVEnvelope(
            np.array([0, 10]),
            np.array([0, 1]),
            np.array([9, 9]),
            np.array([[10, 0]]),
            np.array([[10, 0]]),
        )


def test_qss_converges_and_respects_lateral_envelope(envelope, test_track):
    result = solve_qss(test_track, envelope)
    assert result.converged
    assert result.lap_time_s > 0
    assert result.track_length_m == pytest.approx(4800.0)
    assert np.all(result.speed_mps > 0)
    assert result.max_lateral_utilisation <= 1.00001


def test_more_grip_cannot_make_the_unconstrained_lap_slower(envelope, test_track):
    more_grip = GGVEnvelope(
        envelope.speed_mps,
        envelope.lateral_fraction,
        envelope.lateral_max_mps2 * 1.1,
        envelope.drive_ax_mps2 * 1.1,
        envelope.brake_ax_mps2 * 1.1,
        source="synthetic-more-grip",
        world_commit="test-only",
    )
    base = solve_qss(test_track, envelope)
    improved = solve_qss(test_track, more_grip)
    assert improved.lap_time_s <= base.lap_time_s + 1e-7


def test_world_envelope_json_round_trip(tmp_path, envelope):
    path = tmp_path / "ggv.json"
    path.write_text(
        __import__("json").dumps(
            {
                "speed_mps": envelope.speed_mps.tolist(),
                "lateral_fraction": envelope.lateral_fraction.tolist(),
                "lateral_max_mps2": envelope.lateral_max_mps2.tolist(),
                "drive_ax_mps2": envelope.drive_ax_mps2.tolist(),
                "brake_ax_mps2": envelope.brake_ax_mps2.tolist(),
                "source": envelope.source,
                "world_commit": envelope.world_commit,
            }
        )
    )
    restored = GGVEnvelope.from_json(path)
    assert restored.world_commit == "test-only"
    assert restored.longitudinal_limits(40, 0).drive_mps2 == pytest.approx(8.5)


def test_ggv_rejects_lateral_demand_outside_envelope(envelope):
    with pytest.raises(ValueError, match="exceeds"):
        envelope.longitudinal_limits(40.0, 20.0)


def test_ggv_buffers_are_immutable(envelope):
    with pytest.raises(ValueError):
        envelope.speed_mps[0] = 5.0

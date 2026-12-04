"""World g-g-v capability export -> Lab GGVEnvelope (per_speed_pure + the declared friction ellipse)."""

import hashlib
import json

import numpy as np
import pytest

from parc.lab.ggv_adapter import CapabilityEnvelope, envelope_from_capability


def test_capability_file_loads_with_cap_policy(capability_path):
    cap = envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid")
    assert isinstance(cap, CapabilityEnvelope)
    env = cap.envelope
    assert env.max_speed_mps == 75.0
    assert env.speed_mps[0] == 15.0
    assert cap.export_hash == "sha256:" + hashlib.sha256(capability_path.read_bytes()).hexdigest()
    assert cap.combined_demand_label == "ASSUMED"
    assert "friction ellipse" in cap.combined_demand_note


def test_straight_values_are_the_measured_ones(capability_path):
    doc = json.loads(capability_path.read_text())["envelope"]
    env = envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope
    for i, v in enumerate(doc["speed_mps"][:-1]):
        lim = env.longitudinal_limits(float(v), 0.0)
        assert lim.drive_mps2 == pytest.approx(doc["straight_drive_ax_mps2"][i])
        assert lim.brake_mps2 == pytest.approx(doc["straight_brake_ax_mps2"][i])
        assert lim.lateral_max_mps2 == pytest.approx(doc["lateral_max_mps2"][i])


def test_ellipse_at_the_limit_leaves_no_longitudinal_authority(capability_path):
    env = envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope
    lim = env.longitudinal_limits(45.0, env.lateral_limit(45.0))
    assert lim.drive_mps2 == pytest.approx(0.0, abs=1e-9)
    # half the lateral limit leaves sqrt(1 - 0.25) of the straight-line value
    half = env.longitudinal_limits(45.0, 0.5 * env.lateral_limit(45.0))
    straight = env.longitudinal_limits(45.0, 0.0)
    assert half.drive_mps2 == pytest.approx(straight.drive_mps2 * np.sqrt(0.75), rel=2e-3)


def test_hold_last_policy_keeps_85_with_drive_clipped_at_zero(capability_path):
    cap = envelope_from_capability(capability_path, top_knot_policy="hold_last_clip_drive")
    env = cap.envelope
    assert env.max_speed_mps == 85.0
    assert env.lateral_limit(85.0) == pytest.approx(env.lateral_limit(75.0))
    assert env.longitudinal_limits(85.0, 0.0).drive_mps2 == 0.0
    assert cap.policy_note and "owner" in cap.policy_note.lower()


def test_unknown_policy_is_refused(capability_path):
    with pytest.raises(ValueError, match="top_knot_policy"):
        envelope_from_capability(capability_path, top_knot_policy="extrapolate")


def test_below_the_lowest_knot_is_an_error_not_an_extrapolation(capability_path):
    env = envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid").envelope
    with pytest.raises(ValueError, match="outside"):
        env.longitudinal_limits(10.0, 0.0)


def test_file_without_the_per_speed_pure_fields_is_refused(tmp_path, capability_path):
    doc = json.loads(capability_path.read_text())
    doc["envelope"]["dimensionality"] = "full_2d"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="per_speed_pure"):
        envelope_from_capability(bad, top_knot_policy="cap_at_last_valid")


def test_export_hash_changes_with_the_bytes(tmp_path, capability_path):
    copy = tmp_path / "c.json"
    copy.write_bytes(capability_path.read_bytes() + b"\n")
    a = envelope_from_capability(capability_path, top_knot_policy="cap_at_last_valid")
    b = envelope_from_capability(copy, top_knot_policy="cap_at_last_valid")
    assert a.export_hash != b.export_hash

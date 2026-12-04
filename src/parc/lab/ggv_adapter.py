"""Read the World's g-g-v CAPABILITY export (`ggv_capability.json`, contract `ggv_capability.schema.json`).

The World measures, per speed knot, the lateral limit and the straight-line drive and brake (`per_speed_pure`).
The combined (lateral x longitudinal) demand is NOT measured: the export declares a friction ellipse of exponent 2
as an ASSUMED planner convention. This adapter builds the Lab's 2-D `GGVEnvelope` from exactly that and labels it so.

Edge cases, all explicit:
  * the lateral limit at the top knot is null (the car cannot hold that speed at its limit) and the straight drive
    there is slightly negative. `top_knot_policy` decides: `cap_at_last_valid` stops the envelope at the last knot
    with a lateral limit (invents nothing); `hold_last_clip_drive` keeps the top knot with the last measured lateral
    limit held and the drive clipped at 0 (ASSUMED). Which one the Lab uses is an owner decision.
  * below the lowest knot there is no data; the envelope refuses such speeds (no extrapolation).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from parc.lab.envelope import GGVEnvelope

_POLICIES = ("cap_at_last_valid", "hold_last_clip_drive")
_ELLIPSE_STEPS = 33  # table columns kept for generic readers; the solvers use the exact ellipse (combined_law)


@dataclass(frozen=True)
class CapabilityEnvelope:
    envelope: GGVEnvelope
    export_hash: str  # "sha256:" + sha256 of the file bytes (the export is byte-deterministic)
    top_knot_policy: str
    policy_note: str
    combined_demand_label: str
    combined_demand_note: str
    world_commit: str
    context_hash: str | None


def envelope_from_capability(
    source: str | Path | dict[str, Any], *, top_knot_policy: str
) -> CapabilityEnvelope:
    if top_knot_policy not in _POLICIES:
        raise ValueError(f"top_knot_policy must be one of {_POLICIES}")
    if isinstance(source, dict):
        raw = json.dumps(source, sort_keys=True, separators=(",", ":")).encode()
        doc = source
    else:
        raw = Path(source).read_bytes()
        doc = json.loads(raw)
    export_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
    env = doc["envelope"]
    if env.get("dimensionality") != "per_speed_pure":
        raise ValueError("only a per_speed_pure capability export is understood")
    combined = env.get("combined_demand") or {}
    if combined.get("kind") != "friction_ellipse" or combined.get("exponent") != 2:
        raise ValueError("the declared combined-demand rule must be a friction ellipse of exponent 2")
    speed = [float(v) for v in env["speed_mps"]]
    lateral = env["lateral_max_mps2"]
    drive = list(env["straight_drive_ax_mps2"])  # a knot the car cannot hold at speed has null here (never padded)
    brake = list(env["straight_brake_ax_mps2"])
    if not (len(speed) == len(lateral) == len(drive) == len(brake)):
        raise ValueError("per-speed arrays must have matching lengths")
    valid = [i for i, v in enumerate(lateral) if v is not None]
    if not valid or valid != list(range(len(valid))):
        raise ValueError("lateral limits must be present for a prefix of the speed knots")
    n_valid = len(valid)
    ay = [float(lateral[i]) for i in valid]
    spd = speed[:n_valid]
    if any(x is None for x in drive[:n_valid]) or any(x is None for x in brake[:n_valid]):
        raise ValueError("a knot with a measured lateral limit has no straight-line drive or brake")
    drv = [float(x) for x in drive[:n_valid]]
    brk = [float(x) for x in brake[:n_valid]]
    note = "top knot dropped: the envelope ends at the last knot with a measured lateral limit"
    if top_knot_policy == "hold_last_clip_drive" and n_valid < len(speed):
        for i in range(n_valid, len(speed)):
            if drive[i] is None or brake[i] is None:
                break  # no measured straight-line value: the envelope ends here, nothing is invented
            spd.append(speed[i])
            ay.append(ay[-1])  # ASSUMED: lateral limit held at the last measured value
            drv.append(max(float(drive[i]), 0.0))  # a negative straight drive cannot be a drive authority
            brk.append(float(brake[i]))
        note = (
            "ASSUMED: knots without a measured lateral limit hold the last measured value and drive is "
            "clipped at 0; the owner decides whether to use this policy"
        )
    elif n_valid == len(speed):
        note = "no knot lacked a lateral limit; policy not needed"
    drv = [max(d, 0.0) for d in drv]

    theta = np.linspace(0.0, np.pi / 2.0, _ELLIPSE_STEPS)
    fractions = np.sin(theta)
    fractions[0], fractions[-1] = 0.0, 1.0
    factor = np.cos(theta)
    factor[-1] = 0.0
    envelope = GGVEnvelope(
        speed_mps=np.array(spd),
        lateral_fraction=fractions,
        lateral_max_mps2=np.array(ay),
        drive_ax_mps2=np.array(drv)[:, None] * factor[None, :],
        brake_ax_mps2=np.array(brk)[:, None] * factor[None, :],
        source="world-ggv-capability(per_speed_pure + ASSUMED friction ellipse, exponent 2)",
        world_commit=str(doc["manifest"].get("world_commit", "unknown")),
        combined_law="ellipse2",
    )
    return CapabilityEnvelope(
        envelope=envelope,
        export_hash=export_hash,
        top_knot_policy=top_knot_policy,
        policy_note=note,
        combined_demand_label=str(combined.get("status", "ASSUMED")),
        combined_demand_note="friction ellipse, exponent 2: " + str(combined.get("note", ""))[:200],
        world_commit=str(doc["manifest"].get("world_commit", "unknown")),
        context_hash=doc.get("context", {}).get("context_hash"),
    )

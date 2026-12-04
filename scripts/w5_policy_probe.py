"""W5 probe: what the 85 m/s knot policy does to the independent lap of a saved line. MODELLED; hold_last_clip_drive is ASSUMED
(lateral limit held at the 75 m/s value above 75 m/s, measured straight drive and brake kept, negative drive clipped at 0)."""
import json, sys
from pathlib import Path
from parc.lab import verify_lap as V
ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "tests/world/fixtures/ggv/ggv_capability.json"
out = {}
for name in sys.argv[1:]:
    line = json.loads((ROOT / "outputs/w5/spline/lines" / f"{name}.json").read_text())
    row = {}
    for pol in ("cap_at_last_valid", "hold_last_clip_drive"):
        v = V.verify_line(line, CAP, top_knot_policy=pol, ds_m=2.0, check_boundary=False)
        row[pol] = {"verifier_lap_s": round(v["verifier_lap_time_s"], 3), "ocp_profile_max_speed_mps": round(v["ocp_profile_on_fine_path"]["speed_max_mps"], 2),
                    "verifier_profile_max_speed_mps": round(v["verifier_profile_check"]["speed_max_mps"], 2)}
    out[name] = row
    print(name, row, flush=True)
(ROOT / "outputs/w5/spline/policy_probe.json").write_text(json.dumps(out, indent=1))

"""W5 geometry check (2026-12-04): does the OCP's path curvature equal the verifier's on the same line?

  PYTHONPATH=src .venv/bin/python scripts/w5_geometry_check.py <line.json> <track_pack_dir_name> <tag>

Two comparisons on the saved line file (read only, no solve):
  (a) the reference curvature alone: OCP (ref.kappa, Fourier derivative of the smoothed positions, linear on the ~1 m
      grid) vs the verifier's curvature of the same reference (periodic cubic spline through the same points);
  (b) the path curvature at the verifier's stations: OCP analytic formula (spline_line.py: kappa_path from ref.kappa,
      ref.dkappa_ds and the control points) vs the verifier's rebuilt path curvature (verify_lap.rebuild_path).
Writes outputs/w5/diagnostics_2026-12-03/geometry_check_<tag>.json. MODELLED geometry; no lap is computed here.
"""
import json
import sys
from pathlib import Path

import numpy as np

from parc.lab import verify_lap as V
from parc.lab.ref_curve import load_reference
from parc.lab.spline_line import basis_matrices

ROOT = Path(__file__).resolve().parents[1]
line_path, pack, tag = sys.argv[1], sys.argv[2], sys.argv[3]
line = json.loads(Path(line_path).read_text())
ref = load_reference(str(ROOT / "world/public/tracks" / pack / "track_data.json"), kind="world_track_data", sigma_m=8.0)
L = float(ref.length_m)

geo = V.rebuild_path(line, 2.0)
kap_v_path = geo["kappa"]
s_ocp = geo["s_ref_m"] * (L / float(geo["ref_length_m"]))

# (a) reference alone: verifier curvature of the same reference (zero offsets)
zero = json.loads(json.dumps(line))
zero["path"]["control_points_m"] = [0.0] * len(line["path"]["control_points_m"])
geo0 = V.rebuild_path(zero, 2.0)
kap_ocp_ref = ref.at(s_ocp, ref.kappa)
kap_ver_ref = geo0["kappa"]
da = np.abs(kap_ocp_ref - kap_ver_ref)

# (b) path curvature: OCP analytic formula on the control points vs verifier path
cp = np.asarray(line["path"]["control_points_m"], dtype=float)
b0, b1, b2 = basis_matrices(s_ocp, L, len(cp))
n0, n1, n2 = b0 @ cp, b1 @ cp, b2 @ cp
kap = ref.at(s_ocp, ref.kappa)
kpp = ref.at(s_ocp, ref.dkappa_ds)
A = 1.0 - kap * n0
kp_ocp_path = (kap * A**2 + A * n2 + kpp * n0 * n1 + 2.0 * kap * n1**2) / (A**2 + n1**2) ** 1.5
db = np.abs(kp_ocp_path - kap_v_path)
scale = np.maximum(np.abs(kap_v_path), 1e-3)

def stats(x, rel=None):
    out = {"max": float(np.max(x)), "rms": float(np.sqrt(np.mean(x**2))), "p99": float(np.percentile(x, 99))}
    out["argmax_s_m"] = float(s_ocp[int(np.argmax(x))])
    return out

res = {
    "label": "MODELLED geometry check (no solve). OCP vs verifier curvature on the same saved line.",
    "line": line_path, "track": pack, "tag": tag, "stations": int(len(s_ocp)), "reference_length_m": L,
    "a_reference_only_abs_dkappa_1_m": stats(da),
    "a_reference_only_kappa_abs_max_1_m": float(np.max(np.abs(kap_ver_ref))),
    "b_path_abs_dkappa_1_m": stats(db),
    "b_path_rel_dkappa_to_max_kappa": float(np.max(db) / np.max(np.abs(kap_v_path))),
    "b_path_kappa_abs_max_1_m": float(np.max(np.abs(kap_v_path))),
    "b_sign_agreement_fraction": float(np.mean(np.sign(kp_ocp_path) == np.sign(kap_v_path))),
}
out_dir = ROOT / "outputs/w5/diagnostics_2026-12-03"
out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / f"geometry_check_{tag}.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))

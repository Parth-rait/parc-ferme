"""W7 diagnostic: is the point-mass lap converged, and do the monotone laws hold as sweeps grow?

Prints, for the mass and grip sweeps used by tests/lab/test_w7_metamorphic.py, the lap time, the
converged flag and the largest speed change in the last sweep, for several sweep counts.
"""

from __future__ import annotations

import json

import numpy as np

from parc.lab import w7_pointmass as pm


def main() -> None:
    ds, kappa = pm.oval(straight_m=300.0, radius_m=60.0, nodes=600)
    out: dict = {"mass": {}, "grip": {}}
    for sweeps in (8, 32, 128, 512):
        row = []
        for m in (700.0, 769.0, 850.0, 950.0):
            r = pm.lap(pm.PointMassCar(mass_kg=m), ds, kappa, sweeps=sweeps, tol_mps=1e-12)
            row.append({"mass": m, "time_s": r.time_s, "converged": r.converged})
        out["mass"][sweeps] = row
        row = []
        for g in (0.8, 0.85, 0.9, 0.93, 0.97, 1.0):
            r = pm.lap(pm.PointMassCar(), ds, kappa, grip=g, sweeps=sweeps, tol_mps=1e-12)
            row.append({"grip": g, "time_s": r.time_s, "converged": r.converged,
                        "wear": r.wear_proxy})
        out["grip"][sweeps] = row
    # Speed-profile sanity at one setting: the converged profile must satisfy the lateral limit everywhere
    car = pm.PointMassCar()
    r = pm.lap(car, ds, kappa, sweeps=512, tol_mps=1e-12)
    out["max_utilisation_full_grip"] = float(np.max(r.utilisation))
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()

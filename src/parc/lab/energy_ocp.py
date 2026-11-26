"""CasADi/IPOPT energy-deployment OCP driven by World-derived sensitivities.

This optimiser allocates a known per-segment harvest schedule and deploys
MGU-K energy where the supplied World-derived seconds/MJ benefit is greatest.
It does not invent the vehicle response: ``benefit_s_per_mj`` is an input.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from parc.lab.rules import RuleSet, ers_k_cap_kw


@dataclass(frozen=True)
class DeploymentSchedule:
    deployed_kw: np.ndarray
    soc_mj: np.ndarray
    predicted_time_gain_s: float
    solver_status: str
    iterations: int


def solve_deployment_ocp(
    *,
    speed_kph: np.ndarray,
    dt_s: np.ndarray,
    benefit_s_per_mj: np.ndarray,
    initial_energy_mj: float,
    harvest_mj: np.ndarray | None = None,
    overtake: np.ndarray | None = None,
    restricted_race_sector: np.ndarray | None = None,
    terminal_energy_mj: float | None = None,
    smoothness_weight: float = 1e-4,
    rules: RuleSet,
) -> DeploymentSchedule:
    """Solve a one-lap deployment allocation with the rule pack's bounded store.

    ``terminal_energy_mj`` defaults to ``initial_energy_mj``: a lap that repeats must end where it
    started. Pass a value only for a declared one-off lap. The objective is a fixed seconds-per-MJ
    benefit, so this is a linear surrogate, not a physically coupled optimiser (W7).

    The optimization is convex in its main allocation variables for fixed
    World-derived marginal gains and a fixed harvest schedule. IPOPT is still
    used as the project's consistent OCP stack; a local solution is only a
    candidate until replayed in the World.
    """
    try:
        import casadi as ca
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("install the 'optim' extra to use CasADi/IPOPT") from exc

    cfg = rules
    speed = np.asarray(speed_kph, dtype=float)
    dt = np.asarray(dt_s, dtype=float)
    gain = np.asarray(benefit_s_per_mj, dtype=float)
    n = len(speed)
    if n == 0 or dt.shape != speed.shape or gain.shape != speed.shape:
        raise ValueError("speed_kph, dt_s and benefit_s_per_mj must be non-empty matching arrays")
    if np.any(speed < 0) or np.any(dt <= 0) or np.any(gain < 0):
        raise ValueError("speed and benefits must be non-negative; dt must be positive")
    if not 0 <= initial_energy_mj <= cfg.energy.usable_window_mj:
        raise ValueError("initial_energy_mj is outside the store window")
    terminal = initial_energy_mj if terminal_energy_mj is None else terminal_energy_mj
    if not 0 <= terminal <= cfg.energy.usable_window_mj:
        raise ValueError("terminal_energy_mj is outside the store window")

    harvest = np.zeros(n) if harvest_mj is None else np.asarray(harvest_mj, dtype=float)
    attack = np.zeros(n, dtype=bool) if overtake is None else np.asarray(overtake, dtype=bool)
    restricted = (
        np.zeros(n, dtype=bool)
        if restricted_race_sector is None
        else np.asarray(restricted_race_sector, dtype=bool)
    )
    if (
        harvest.shape != speed.shape
        or attack.shape != speed.shape
        or restricted.shape != speed.shape
    ):
        raise ValueError("harvest and mode arrays must match the segment count")
    if np.any(harvest < 0) or np.sum(harvest) > cfg.energy.recharge_per_lap_mj + 1e-9:
        raise ValueError("harvest schedule exceeds the configured per-lap recharge limit")

    cap = np.array(
        [
            ers_k_cap_kw(
                float(v),
                overtake=bool(a),
                restricted_race_sector=bool(r),
                rules=cfg,
            )
            for v, a, r in zip(speed, attack, restricted, strict=True)
        ]
    )

    p = ca.MX.sym("deploy_kw", n)
    e = ca.MX.sym("energy_mj", n + 1)
    constraints = [e[0] - initial_energy_mj]
    for i in range(n):
        used_mj = p[i] * float(dt[i]) / 1000.0
        constraints.append(e[i + 1] - (e[i] + float(harvest[i]) - used_mj))
    constraints.append(e[n] - terminal)

    energy_used = ca.vertcat(*[p[i] * float(dt[i]) / 1000.0 for i in range(n)])
    value = ca.dot(ca.DM(gain), energy_used)
    smoothing = ca.sumsqr(p[1:] - p[:-1]) if n > 1 else 0.0
    objective = -value + smoothness_weight * smoothing
    decision = ca.vertcat(p, e)
    nlp = {"x": decision, "f": objective, "g": ca.vertcat(*constraints)}
    solver = ca.nlpsol(
        "parc_energy_ipopt",
        "ipopt",
        nlp,
        {
            "ipopt.print_level": 0,
            "ipopt.sb": "yes",
            "ipopt.max_iter": 1000,
            "ipopt.tol": 1e-9,
            "print_time": False,
        },
    )
    x0 = np.concatenate([np.zeros(n), np.linspace(initial_energy_mj, terminal, n + 1)])
    lbx = np.concatenate([np.zeros(n), np.zeros(n + 1)])
    ubx = np.concatenate([cap, np.full(n + 1, cfg.energy.usable_window_mj)])
    lbg = np.zeros(n + 2)
    ubg = np.zeros(n + 2)
    solution = solver(x0=x0, lbx=lbx, ubx=ubx, lbg=lbg, ubg=ubg)
    stats = solver.stats()
    if not stats.get("success", False):
        raise RuntimeError(f"IPOPT did not converge: {stats.get('return_status', 'unknown')}")
    x = np.asarray(solution["x"]).reshape(-1)
    deployed = x[:n]
    soc = x[n:]
    gain_s = float(np.dot(gain, deployed * dt / 1000.0))
    return DeploymentSchedule(
        deployed_kw=deployed,
        soc_mj=soc,
        predicted_time_gain_s=gain_s,
        solver_status=str(stats.get("return_status", "unknown")),
        iterations=int(stats.get("iter_count", 0)),
    )

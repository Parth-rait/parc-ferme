"""W7 segment-level ERS deployment and harvest: optimal control and a rule-based comparator (HLD section 14).

A lap is split into segments. Per segment i the decisions are the deployed energy d_i and the harvested
energy h_i on the CU-K HV DC bus (the side C5.2.8 and C5.2.10 measure), and the store state x_i.

  store:        x_(i+1) = x_i + eta_h * h_i - d_i / eta_d          (bus <-> store leg, owner split of the
                                                                    round trip, ASSUMED_ERS_SPLIT_*)
  rule limits:  0 <= d_i <= cap_i = ERS-K power cap(v_i, Overtake, restricted) * dt_i      (C5.2.7, C5.2.8)
                0 <= h_i <= harvest cap_i * dt_i                                          (ASSUMED, placeholder)
                sum h_i <= recharge limit                                                 (C5.2.10, 8.5 MJ)
                max x - min x <= store window                                             (C5.2.9, 4 MJ)
  lap end:      charge_sustaining: x_n = x_0 (race pace, tyre and energy saving style rules)
                margin:          x_n >= x_0 + margin (energy saving)
                free_floor:      no end condition (qualifying only, D44)

Objective: the lap-time gain G = sum(b_i d_i) - sum(c_i h_i), with b_i and c_i in seconds per MJ.
b_i and c_i are PLACEHOLDERS (config/lab/w7_ers_placeholders.yaml, ASSUMED). W6 replaces them with
seconds-per-MJ sensitivities measured on World runs. Until then no gain here is a World result.

Optimal policy: a linear program solved with IPOPT (the 'optim' extra). Rule-based policy: a speed-ramped
deployment fraction with one scalar threshold set by bisection so that the lap is charge-sustaining.
Both are checked by the same feasibility report.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from parc.lab.rules import ers_k_cap_kw

REPO_ROOT = Path(__file__).resolve().parents[3]
PLACEHOLDER_PATH = REPO_ROOT / "config" / "lab" / "w7_ers_placeholders.yaml"
ASSUMPTIONS_PATH = REPO_ROOT / "config" / "rules" / "2026" / "assumptions.yaml"
BUNDLE_PATH = REPO_ROOT / "config" / "rules" / "2026" / "fia-2026-rules-bundle.yaml"
EVENT_ID = "rise_motordrome_short"
END_RULES = ("charge_sustaining", "margin", "free_floor")


@dataclass(frozen=True)
class ErsSegments:
    speed_kph: np.ndarray
    dt_s: np.ndarray
    deploy_benefit_s_per_mj: np.ndarray  # b_i, PLACEHOLDER (ASSUMED) until W6
    harvest_cost_s_per_mj: np.ndarray  # c_i, PLACEHOLDER (ASSUMED) until W6
    harvest_cap_kw: np.ndarray  # ASSUMED
    overtake: np.ndarray  # bool: Overtake mode active (C5.2.8(ii))
    restricted: np.ndarray  # bool: restricted race sector (C5.2.8(iii))
    kind: np.ndarray  # "straight" | "corner" | "braking" (labels for the per-class trace)

    def __post_init__(self) -> None:
        n = len(self.speed_kph)
        arrays = (
            self.speed_kph,
            self.dt_s,
            self.deploy_benefit_s_per_mj,
            self.harvest_cost_s_per_mj,
            self.harvest_cap_kw,
            self.overtake,
            self.restricted,
            self.kind,
        )
        if n == 0 or any(np.asarray(a).shape != (n,) for a in arrays):
            raise ValueError("all segment arrays must be non-empty and of equal length")
        if np.any(np.asarray(self.speed_kph, dtype=float) < 0) or np.any(
            np.asarray(self.dt_s, dtype=float) <= 0
        ):
            raise ValueError("speed must be non-negative and dt positive")
        if np.any(np.asarray(self.deploy_benefit_s_per_mj, dtype=float) < 0) or np.any(
            np.asarray(self.harvest_cost_s_per_mj, dtype=float) < 0
        ):
            raise ValueError("benefits and costs must be non-negative")
        if np.any(np.asarray(self.harvest_cap_kw, dtype=float) < 0):
            raise ValueError("harvest capacity must be non-negative")
        if not set(np.unique(self.kind)).issubset({"straight", "corner", "braking"}):
            raise ValueError("kind must be straight, corner or braking")

    def __len__(self) -> int:
        return len(self.speed_kph)


@dataclass(frozen=True)
class StoreParams:
    start_mj: float
    window_mj: float  # C5.2.9 store swing (the store level is held in [0, window])
    recharge_limit_mj: float  # C5.2.10 per lap, CU-K bus side
    eta_deploy: float  # store leg on deployment (owner ASSUMED_ERS_SPLIT_DEPLOY)
    eta_harvest: float  # store leg on harvest (owner ASSUMED_ERS_SPLIT_HARVEST)

    def __post_init__(self) -> None:
        if not (0 <= self.start_mj <= self.window_mj):
            raise ValueError("start energy must lie in the store window")
        if not (0 < self.eta_deploy <= 1 and 0 < self.eta_harvest <= 1):
            raise ValueError("efficiencies must be in (0, 1]")
        if self.recharge_limit_mj < 0 or self.window_mj <= 0:
            raise ValueError("recharge limit must be non-negative and the window positive")


@dataclass(frozen=True)
class Policy:
    name: str
    end_rule: str
    deploy_mj: np.ndarray
    harvest_mj: np.ndarray
    soc_mj: np.ndarray  # length n + 1
    gain_s: float  # lap-time gain (positive = faster)
    per_segment_gain_s: np.ndarray
    status: str


def load_placeholders(path: str | Path = PLACEHOLDER_PATH) -> dict[str, Any]:
    raw = yaml.safe_load(Path(path).read_text())
    if "ASSUMED" not in str(raw.get("status", "")):
        raise ValueError("placeholder sensitivities must be labelled ASSUMED")
    return raw


def benefit_s_per_mj(speed_kph: np.ndarray, bands: list[dict[str, float]]) -> np.ndarray:
    edges = np.array([float(b["from_kph"]) for b in bands])
    values = np.array([float(b["s_per_mj"]) for b in bands])
    if np.any(np.diff(edges) <= 0) or edges[0] != 0.0:
        raise ValueError("speed bands must start at 0 and be strictly increasing")
    idx = np.clip(np.searchsorted(edges, speed_kph, side="right") - 1, 0, len(values) - 1)
    return values[idx]


def load_store_params(
    rules,
    *,
    start_mj: float,
    assumptions_path: str | Path = ASSUMPTIONS_PATH,
) -> StoreParams:
    """Store parameters from the rules object and the owner's ASSUMED split of the round trips."""
    raw = yaml.safe_load(Path(assumptions_path).read_text())
    by_id = {e["rule_id"]: e for e in raw["entries"]}
    eta_d = float(by_id["ASSUMED_ERS_SPLIT_DEPLOY"]["value"]["store_efficiency"])
    eta_h = float(by_id["ASSUMED_ERS_SPLIT_HARVEST"]["value"]["store_efficiency"])
    return StoreParams(
        start_mj=start_mj,
        window_mj=float(rules.energy.usable_window_mj),
        recharge_limit_mj=float(rules.energy.recharge_per_lap_mj),
        eta_deploy=eta_d,
        eta_harvest=eta_h,
    )


def load_rules_2026(on: date = date(2026, 12, 4)):
    """Dated 2026 rules from the bundle for the RISE Motordrome short event (W2 loader).

    The returned object carries rule_correct and assumed_rule_ids. Results that use it are reported with
    those flags; they are not called rule-correct while any ASSUMED or OPEN entry is in use.
    """
    from parc.lab.rules import RuleSet

    return RuleSet.from_bundle(BUNDLE_PATH, on=on, event=EVENT_ID)


def deploy_cap_mj(seg: ErsSegments, rules) -> np.ndarray:
    """Largest bus-side deployment in each segment: C5.2.8 power ceiling times the segment time (kW s = kJ)."""
    cap_kw = np.array(
        [
            ers_k_cap_kw(float(v), overtake=bool(o), restricted_race_sector=bool(r), rules=rules)
            for v, o, r in zip(seg.speed_kph, seg.overtake, seg.restricted, strict=True)
        ]
    )
    return cap_kw * seg.dt_s / 1000.0


def harvest_cap_mj(seg: ErsSegments) -> np.ndarray:
    return np.asarray(seg.harvest_cap_kw, dtype=float) * seg.dt_s / 1000.0


def simulate_store(deploy_mj: np.ndarray, harvest_mj: np.ndarray, store: StoreParams) -> np.ndarray:
    soc = np.empty(len(deploy_mj) + 1)
    soc[0] = store.start_mj
    for i in range(len(deploy_mj)):
        soc[i + 1] = soc[i] + store.eta_harvest * harvest_mj[i] - deploy_mj[i] / store.eta_deploy
    return soc


def _gain_vector(seg: ErsSegments, deploy_mj: np.ndarray, harvest_mj: np.ndarray) -> np.ndarray:
    return seg.deploy_benefit_s_per_mj * deploy_mj - seg.harvest_cost_s_per_mj * harvest_mj


def _policy(name, end_rule, seg, deploy, harvest, store, status) -> Policy:
    soc = simulate_store(deploy, harvest, store)
    per = _gain_vector(seg, deploy, harvest)
    return Policy(
        name=name,
        end_rule=end_rule,
        deploy_mj=deploy,
        harvest_mj=harvest,
        soc_mj=soc,
        gain_s=float(np.sum(per)),
        per_segment_gain_s=per,
        status=status,
    )


def optimal_policy(
    seg: ErsSegments,
    store: StoreParams,
    rules,
    *,
    end_rule: str = "charge_sustaining",
    margin_mj: float = 0.0,
) -> Policy:
    """Maximise the lap-time gain over d, h and the store path: a linear program solved by IPOPT."""
    if end_rule not in END_RULES:
        raise ValueError(f"end_rule must be one of {END_RULES}")
    if end_rule == "margin" and margin_mj <= 0:
        raise ValueError("margin end rule needs a positive margin")
    try:
        import casadi as ca
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("install the 'optim' extra to use CasADi/IPOPT") from exc

    n = len(seg)
    cap_d = deploy_cap_mj(seg, rules)
    cap_h = harvest_cap_mj(seg)
    d = ca.MX.sym("d", n)
    h = ca.MX.sym("h", n)
    x = ca.MX.sym("x", n + 1)
    g = [x[0] - store.start_mj]
    for i in range(n):
        g.append(x[i + 1] - x[i] - store.eta_harvest * h[i] + d[i] / store.eta_deploy)
    g.append(ca.sum1(h) - store.recharge_limit_mj)  # <= 0
    lbg = [0.0] * (n + 1) + [-np.inf]
    ubg = [0.0] * (n + 1) + [0.0]
    if end_rule == "charge_sustaining":
        g.append(x[n] - store.start_mj)
        lbg.append(0.0)
        ubg.append(0.0)
    elif end_rule == "margin":
        g.append(x[n] - (store.start_mj + margin_mj))
        lbg.append(0.0)
        ubg.append(np.inf)
    decision = ca.vertcat(d, h, x)
    objective = -ca.dot(ca.DM(seg.deploy_benefit_s_per_mj), d) + ca.dot(
        ca.DM(seg.harvest_cost_s_per_mj), h
    )
    nlp = {"x": decision, "f": objective, "g": ca.vertcat(*g)}
    solver = ca.nlpsol(
        "w7_ers_lp",
        "ipopt",
        nlp,
        {
            "ipopt.print_level": 0,
            "ipopt.sb": "yes",
            "ipopt.max_iter": 2000,
            "ipopt.tol": 1e-10,
            "print_time": False,
        },
    )
    x0 = np.concatenate([0.5 * cap_d, 0.5 * cap_h, np.full(n + 1, store.start_mj)])
    lbx = np.concatenate([np.zeros(n), np.zeros(n), np.zeros(n + 1)])
    ubx = np.concatenate([cap_d, cap_h, np.full(n + 1, store.window_mj)])
    sol = solver(x0=x0, lbx=lbx, ubx=ubx, lbg=np.array(lbg), ubg=np.array(ubg))
    stats = solver.stats()
    if not stats.get("success", False):
        raise RuntimeError(f"IPOPT did not converge: {stats.get('return_status', 'unknown')}")
    vec = np.asarray(sol["x"]).reshape(-1)
    deploy = np.clip(vec[:n], 0.0, None)
    harvest = np.clip(vec[n : 2 * n], 0.0, None)
    name = "optimal"
    return _policy(
        name, end_rule, seg, deploy, harvest, store, str(stats.get("return_status", "unknown"))
    )


def _ramp_deploy(
    seg: ErsSegments, cap_d: np.ndarray, v_threshold: float, ramp: float
) -> np.ndarray:
    frac = np.clip((seg.speed_kph - v_threshold) / ramp, 0.0, 1.0)
    return frac * cap_d


def _greedy_rule(seg, store, cap_d, cap_h, v_threshold, ramp) -> tuple[np.ndarray, np.ndarray]:
    n = len(seg)
    want = _ramp_deploy(seg, cap_d, v_threshold, ramp)
    deploy = np.zeros(n)
    harvest = np.zeros(n)
    x = store.start_mj
    harvested = 0.0
    for i in range(n):
        available_bus = x * store.eta_deploy
        deploy[i] = min(want[i], available_bus)
        x -= deploy[i] / store.eta_deploy
        room = (store.window_mj - x) / store.eta_harvest
        harvest[i] = max(0.0, min(cap_h[i], store.recharge_limit_mj - harvested, room))
        x += store.eta_harvest * harvest[i]
        harvested += harvest[i]
    return deploy, harvest


def rule_based_policy(
    seg: ErsSegments, store: StoreParams, rules, *, ramp_kph: float = 10.0
) -> Policy:
    """Speed-ramped deployment fraction of the C5.2.8 cap, harvest whenever braking, threshold by bisection.

    No look-ahead: the deployment rule uses only the current speed. The one scalar threshold is set so the
    lap ends where it began (charge-sustaining). Bisection on a continuous map, so the end state hits the
    target to the bisection tolerance.
    """
    cap_d = deploy_cap_mj(seg, rules)
    cap_h = harvest_cap_mj(seg)

    def end_gap(v_thr: float) -> float:
        dep, har = _greedy_rule(seg, store, cap_d, cap_h, v_thr, ramp_kph)
        return float(simulate_store(dep, har, store)[-1] - store.start_mj)

    lo, hi = 0.0, 400.0
    status = "charge_sustaining"
    if end_gap(lo) > 1e-9:
        # Deploying from every segment still leaves energy unspent: the lap cannot be charge-sustaining
        status = "cannot_sustain_charge_gaining"
        v_star = lo
    else:
        # end_gap is non-decreasing in the threshold: a surplus at mid means deploy more (lower the threshold)
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if end_gap(mid) > 0:
                hi = mid
            else:
                lo = mid
        v_star = 0.5 * (lo + hi)
    dep, har = _greedy_rule(seg, store, cap_d, cap_h, v_star, ramp_kph)
    return _policy("rule_based", "charge_sustaining", seg, dep, har, store, status)


def check_feasibility(
    policy: Policy,
    seg: ErsSegments,
    store: StoreParams,
    rules,
    *,
    end_rule: str,
    margin_mj: float = 0.0,
    tol: float = 1e-6,
) -> dict[str, Any]:
    """Maximum violations of every rule limit and the conservation residual. ok is True when all are <= tol."""
    cap_d = deploy_cap_mj(seg, rules)
    cap_h = harvest_cap_mj(seg)
    soc = policy.soc_mj
    resid = (
        soc[1:]
        - soc[:-1]
        - store.eta_harvest * policy.harvest_mj
        + policy.deploy_mj / store.eta_deploy
    )
    swing = float(np.max(soc) - np.min(soc))
    lower = float(np.max(-soc))
    upper = float(np.max(soc - store.window_mj))
    end_gap = float(soc[-1] - store.start_mj)
    if end_rule == "charge_sustaining":
        end_violation = abs(end_gap)
    elif end_rule == "margin":
        end_violation = max(0.0, store.start_mj + margin_mj - soc[-1])
    else:
        end_violation = 0.0
    report = {
        "store_bounds_violation_mj": max(lower, upper, 0.0),
        "swing_mj": swing,
        "swing_violation_mj": max(swing - store.window_mj, 0.0),
        "deploy_cap_violation_mj": float(np.max(policy.deploy_mj - cap_d)),
        "harvest_cap_violation_mj": float(np.max(policy.harvest_mj - cap_h)),
        "negative_flow_violation_mj": float(
            max(0.0, -np.min(policy.deploy_mj), -np.min(policy.harvest_mj))
        ),
        "recharge_violation_mj": float(np.sum(policy.harvest_mj) - store.recharge_limit_mj),
        "conservation_residual_mj": float(np.max(np.abs(resid))),
        "end_violation_mj": float(end_violation),
        "end_gap_mj": end_gap,
    }
    worst = max(
        report["store_bounds_violation_mj"],
        report["swing_violation_mj"],
        report["deploy_cap_violation_mj"],
        report["harvest_cap_violation_mj"],
        report["negative_flow_violation_mj"],
        report["recharge_violation_mj"],
        report["conservation_residual_mj"],
        report["end_violation_mj"],
    )
    report["worst_violation"] = float(worst)
    report["ok"] = bool(worst <= tol)
    return report


def gain_by_kind(policy: Policy, seg: ErsSegments) -> dict[str, float]:
    out: dict[str, float] = {}
    for k in ("straight", "corner", "braking"):
        mask = seg.kind == k
        out[k] = float(np.sum(policy.per_segment_gain_s[mask]))
    return out


def sample_segments(
    ds_m: np.ndarray,
    kappa_per_m: np.ndarray,
    speed_mps: np.ndarray,
    accel_mps2: np.ndarray,
    *,
    block_nodes: int,
    placeholders: dict[str, Any],
    overtake_mask: np.ndarray | None = None,
) -> ErsSegments:
    """Aggregate a point-mass lap into blocks of nodes: time-weighted speed and accel, flags and ASSUMED tables."""
    ds = np.asarray(ds_m, dtype=float)
    n = len(ds)
    kappa = np.abs(np.asarray(kappa_per_m, dtype=float))
    v = np.asarray(speed_mps, dtype=float)
    a = np.asarray(accel_mps2, dtype=float)
    nxt = np.roll(v, -1)
    dt_node = 2.0 * ds / np.maximum(v + nxt, 1e-9)
    edges = np.arange(0, n, block_nodes)
    overtake_mask = (
        np.zeros(n, dtype=bool) if overtake_mask is None else np.asarray(overtake_mask, bool)
    )
    rows = []
    for s in edges:
        sl = slice(s, min(s + block_nodes, n))
        dt = float(np.sum(dt_node[sl]))
        v_mean = float(np.sum(ds[sl]) / dt)
        a_mean = float(np.sum(a[sl] * dt_node[sl]) / dt)
        k_max = float(np.max(kappa[sl]))
        if a_mean < placeholders["braking_decel_threshold_mps2"]:
            kind = "braking"
        elif k_max >= placeholders["corner_curvature_threshold_per_m"]:
            kind = "corner"
        else:
            kind = "straight"
        rows.append((v_mean * 3.6, dt, kind, bool(np.any(overtake_mask[sl]))))
    speed_kph = np.array([r[0] for r in rows])
    dt_s = np.array([r[1] for r in rows])
    kind = np.array([r[2] for r in rows])
    braking = kind == "braking"
    return ErsSegments(
        speed_kph=speed_kph,
        dt_s=dt_s,
        deploy_benefit_s_per_mj=benefit_s_per_mj(speed_kph, placeholders["deploy_benefit_bands"]),
        harvest_cost_s_per_mj=np.where(
            braking,
            placeholders["harvest_cost_s_per_mj_braking"],
            placeholders["harvest_cost_s_per_mj_other"],
        ),
        harvest_cap_kw=np.where(
            braking,
            placeholders["harvest_capacity_kw_braking"],
            placeholders["harvest_capacity_kw_other"],
        ).astype(float),
        overtake=np.array([r[3] for r in rows]),
        restricted=np.zeros(len(rows), dtype=bool),
        kind=kind,
    )

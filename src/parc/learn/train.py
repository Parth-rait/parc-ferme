"""EXPERIMENTAL train/evaluate CLI for the learning pit agents (MODELLED / ASSUMED, Lab toy race model, NOT the World).

Usage (on the HPC, from ~/f1 with PYTHONPATH=src):
  python -m parc.learn.train run --agent q_learning --agent-seed 0 --episodes 50000 --out run.json
  python -m parc.learn.train summarize --dir DIR --out summary.json

Train seeds are 0..TRAIN_SEEDS-1; held-out seeds start at HELDOUT_BASE. The two sets are asserted disjoint.
Evaluation: each agent (greedy) and the heuristics are scored against the hindsight oracle on the same
held-out episodes. Regret and win-rate CIs use parc.lab.w6_paired.paired_difference.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from parc.lab.w6_paired import paired_difference
from parc.learn.agents import QLearningAgent, ReinforceAgent
from parc.learn.env_pit import (
    COMPOUNDS,
    PitParams,
    PitStrategyEnv,
    half_distance_plan,
    no_stop_plan,
    oracle_plan,
    run_plan,
)

TRAIN_SEEDS = 1000
HELDOUT_BASE = 10**6
N_HELDOUT = 200
LABEL = "EXPERIMENTAL / MODELLED / ASSUMED: trained and evaluated on the simplified Lab toy race model, not the World."


def train_seed_set() -> list[int]:
    return list(range(TRAIN_SEEDS))


def heldout_seed_set(n: int = N_HELDOUT) -> list[int]:
    return [HELDOUT_BASE + k for k in range(n)]


def check_disjoint(a: list[int], b: list[int]) -> None:
    if set(a) & set(b):
        raise ValueError("train and held-out seed sets overlap")


def make_agent(name: str, params: PitParams, seed: int):
    if name == "q_learning":
        return QLearningAgent(params, seed)
    if name == "reinforce":
        return ReinforceAgent(params, seed)
    raise ValueError(f"unknown agent {name}")


def train(agent, params: PitParams, n_episodes: int) -> list[float]:
    """Returns the episode return (sum of raw rewards, incl. penalty) for every training episode."""
    seeds = train_seed_set()
    check_disjoint(seeds, heldout_seed_set())
    returns = []
    for e in range(n_episodes):
        agent.set_progress(e / max(n_episodes, 1))
        env = PitStrategyEnv(seeds[e % len(seeds)], asdict_params(params))
        obs = env.reset()
        traj, total, done = [], 0.0, False
        while not done:
            a = agent.act(obs, explore=True)
            nxt, r, done, _ = env.step(a)
            traj.append((obs, a, r, nxt, done))
            total += r
            obs = nxt
        agent.learn_episode(traj)
        returns.append(total)
    return returns


def asdict_params(params: PitParams) -> dict:
    from dataclasses import asdict

    return asdict(params)


def evaluate(agent, params: PitParams, seeds: list[int]) -> dict:
    pd = asdict_params(params)
    rows = []
    max_mismatch = 0.0
    for s in seeds:
        env = PitStrategyEnv(s, pd)
        obs = env.reset()
        done, total = False, 0.0
        info: dict = {}
        while not done:
            a = agent.act(obs, explore=False)
            obs, r, done, info = env.step(a)
            total += r
        agent_cost = -total
        o_env = PitStrategyEnv(s, pd)
        o_env.reset()
        o_cost, o_plan = oracle_plan(o_env)
        o_replay = run_plan(s, pd, o_plan)
        max_mismatch = max(max_mismatch, abs(o_replay["cost_s"] - o_cost))
        h = run_plan(s, pd, half_distance_plan(params))
        try:
            ns_cost, ns_legal = run_plan(s, pd, no_stop_plan(params))["cost_s"], True
        except ValueError:  # no-stop is not steppable: the forced pit refuses it (illegal race)
            ns_cost, ns_legal = None, False
        o_pits = o_replay["pit_laps"]
        rows.append(
            {
                "seed": s,
                "agent_cost_s": agent_cost,
                "agent_legal": bool(info["rule_ok"]),
                "agent_race_time_s": info["race_time_s"],
                "agent_pit_laps": info["pit_laps"],
                "agent_pit_compounds": info["pit_compounds"],
                "oracle_cost_s": o_cost,
                "oracle_race_time_s": o_replay["race_time_s"],
                "oracle_pit_laps": o_pits,
                "oracle_pit_compounds": o_replay["pit_compounds"],
                "half_cost_s": h["cost_s"],
                "no_stop_cost_s": ns_cost,
                "no_stop_legal": ns_legal,
            }
        )
    return _summarise(rows, max_mismatch)


def _first(x):
    return x[0] if x else None


def _summarise(rows: list[dict], max_mismatch: float) -> dict:
    a = np.array([r["agent_cost_s"] for r in rows])
    o = np.array([r["oracle_cost_s"] for r in rows])
    h = np.array([r["half_cost_s"] for r in rows])
    reg = paired_difference(a, o)
    vs_h = paired_difference(a, h)
    win = np.mean(a < h)
    tie = np.mean(np.isclose(a, h))
    pairs = [(_first(r["agent_pit_laps"]), _first(r["oracle_pit_laps"])) for r in rows]
    both = [(x, y) for x, y in pairs if x is not None and y is not None]
    within1 = float(np.mean([abs(x - y) <= 1 for x, y in both])) if both else None
    mad = float(np.mean([abs(x - y) for x, y in both])) if both else None
    comp = [
        (_first(r["agent_pit_compounds"]) == _first(r["oracle_pit_compounds"]))
        for r in rows
        if r["agent_pit_compounds"] and r["oracle_pit_compounds"]
    ]
    ag_first = [_first(r["agent_pit_laps"]) for r in rows if r["agent_pit_laps"]]
    or_first = [_first(r["oracle_pit_laps"]) for r in rows]
    return {
        "label": LABEL,
        "n_heldout": len(rows),
        "held_out_mean_cost_s": {
            "agent": float(a.mean()),
            "oracle_hindsight": float(o.mean()),
            "half_distance_hard": float(h.mean()),
            "no_stop": "illegal (two-compound rule); excluded",
        },
        "held_out_mean_race_time_s_legal_only": float(
            np.mean([r["agent_race_time_s"] for r in rows if r["agent_legal"]]) if any(r["agent_legal"] for r in rows) else math.nan
        ),
        "agent_legal_rate": float(np.mean([r["agent_legal"] for r in rows])),
        "regret_vs_oracle_s": {"mean": reg["mean"], "se": reg["se"], "ci95": list(reg["ci95"])},
        "agent_minus_half_distance_s": {"mean": vs_h["mean"], "se": vs_h["se"], "ci95": list(vs_h["ci95"])},
        "win_rate_vs_half_distance": float(win),
        "tie_rate_vs_half_distance": float(tie),
        "pit_lap_vs_oracle": {
            "within_1_lap_share": within1,
            "mean_abs_lap_diff": mad,
            "compound_match_share": float(np.mean(comp)) if comp else None,
            "agent_first_pit_lap_mode": _mode(ag_first),
            "oracle_first_pit_lap_mode": _mode(or_first),
        },
        "oracle_replay_max_abs_mismatch_s": max_mismatch,
        "per_seed": rows,
    }


def _mode(xs):
    if not xs:
        return None
    vals, counts = np.unique(np.array(xs), return_counts=True)
    return int(vals[np.argmax(counts)])


def learning_curve(returns: list[float], block: int = 100) -> list[dict]:
    out = []
    for i in range(0, len(returns) - block + 1, block):
        seg = returns[i : i + block]
        out.append({"episodes_end": i + block, "mean_return_s": float(np.mean(seg))})
    return out


def cmd_run(args) -> None:
    params = PitParams()
    agent = make_agent(args.agent, params, args.agent_seed)
    returns = train(agent, params, args.episodes)
    result = evaluate(agent, params, heldout_seed_set(args.eval_seeds))
    result.update(
        {
            "agent": args.agent,
            "agent_seed": args.agent_seed,
            "episodes": args.episodes,
            "train_seeds": f"0..{TRAIN_SEEDS - 1}",
            "heldout_seeds": f"{HELDOUT_BASE}..{HELDOUT_BASE + args.eval_seeds - 1}",
            "compounds": list(COMPOUNDS),
            "learning_curve": learning_curve(returns),
            "params": asdict_params(params),
        }
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1))
    print(f"{args.agent} seed {args.agent_seed}: agent {result['held_out_mean_cost_s']['agent']:.2f} s, "
          f"oracle {result['held_out_mean_cost_s']['oracle_hindsight']:.2f} s, "
          f"regret {result['regret_vs_oracle_s']['mean']:.2f} s -> {out}")


def cmd_summarize(args) -> None:
    runs = [json.loads(p.read_text()) for p in sorted(Path(args.dir).glob("*.json")) if p.name != "summary.json"]
    by_agent: dict[str, list[dict]] = {}
    for r in runs:
        by_agent.setdefault(r["agent"], []).append(r)
    summary = {"label": LABEL, "agents": {}}
    for name, rs in by_agent.items():
        def m(f):
            vals = [f(r) for r in rs]
            vals = [v for v in vals if v is not None]
            return float(np.mean(vals)) if vals else None

        summary["agents"][name] = {
            "n_seeds": len(rs),
            "held_out_mean_cost_s": {
                "agent": m(lambda r: r["held_out_mean_cost_s"]["agent"]),
                "oracle_hindsight": m(lambda r: r["held_out_mean_cost_s"]["oracle_hindsight"]),
                "half_distance_hard": m(lambda r: r["held_out_mean_cost_s"]["half_distance_hard"]),
            },
            "regret_vs_oracle_s_mean_over_seeds": m(lambda r: r["regret_vs_oracle_s"]["mean"]),
            "regret_vs_oracle_s_per_seed": [r["regret_vs_oracle_s"]["mean"] for r in rs],
            "win_rate_vs_half_distance_mean_over_seeds": m(lambda r: r["win_rate_vs_half_distance"]),
            "agent_legal_rate": m(lambda r: r["agent_legal_rate"]),
            "pit_lap_vs_oracle_within_1_share": m(lambda r: r["pit_lap_vs_oracle"]["within_1_lap_share"]),
            "pit_compound_match_share": m(lambda r: r["pit_lap_vs_oracle"]["compound_match_share"]),
            "learning_curve_mean_over_seeds": _avg_curves([r["learning_curve"] for r in rs]),
            "oracle_replay_max_abs_mismatch_s": max(r["oracle_replay_max_abs_mismatch_s"] for r in rs),
        }
    Path(args.out).write_text(json.dumps(summary, indent=1))
    print(f"summary -> {args.out}")


def _avg_curves(curves: list[list[dict]]) -> list[dict]:
    if not curves or not curves[0]:
        return []
    n = min(len(c) for c in curves)
    return [
        {"episodes_end": curves[0][i]["episodes_end"], "mean_return_s": float(np.mean([c[i]["mean_return_s"] for c in curves]))}
        for i in range(n)
    ]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="parc.learn.train")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--agent", choices=["q_learning", "reinforce"], required=True)
    r.add_argument("--agent-seed", type=int, default=0)
    r.add_argument("--episodes", type=int, default=50000)
    r.add_argument("--eval-seeds", type=int, default=N_HELDOUT)
    r.add_argument("--out", required=True)
    r.set_defaults(func=cmd_run)
    s = sub.add_parser("summarize")
    s.add_argument("--dir", required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_summarize)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

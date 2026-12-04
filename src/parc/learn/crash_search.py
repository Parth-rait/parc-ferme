"""EXPERIMENTAL: cross-entropy-method (CEM) policy search over the World AI racecraft knobs.

MODELLED / ASSUMED. The knob bounds, the reward weights and the race settings are assumptions (config/learn/crash_search.json).
Black box: a candidate is a knob file (same schema as config/world/racecraft_defaults.json) passed to the World's own
race-export.ts with `--racecraft on --racecraft-file FILE`. Nothing in world/src is edited.

Resumable: an episode whose race.json exists is read back, never re-run; the sampler is seeded per generation, and
state.json is written after each generation. An episode directory that exists without race.json is moved aside, never deleted.

Usage (on the HPC, from ~/f1):
  PYTHONPATH=src python -m parc.learn.crash_search --config config/learn/crash_search.json --out outputs/learn/crash_2026-12-04 \
      --world world --f1-dir . [--generations N] [--population N] [--train-seeds 1001,1002] [--skip-heldout]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RACE_EXPORT = "scripts/parc/race-export.ts"
NODE_ARGS = ["node", "--disable-warning=THREE_CJS_DEPRECATED", "--import", "tsx"]


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _append_jsonl(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(obj, sort_keys=True) + "\n")


class Ctx:
    def __init__(self, cfg: dict, out: Path, world: Path, f1_dir: Path, workers: int | None):
        self.cfg = cfg
        self.out = out
        self.world = world
        self.f1 = f1_dir
        self.knobs = list(cfg["knobs"].keys())
        self.workers = workers or cfg["search"]["workers"]
        self.trace_hz = cfg["race"]["trace_hz"]


def knob_file_doc(ctx: Ctx, values: dict, note: str) -> dict:
    """A racecraft knob file the World loader accepts (schema, ASSUMED status on each key, positive values)"""
    entries = {}
    for k in ctx.knobs:
        b = ctx.cfg["knobs"][k]
        entries[k] = {
            "unit": b["unit"],
            "status": "ASSUMED",
            "world_default": b["world_default"],
            "source": f"ASSUMED search range [{b['lo']}, {b['hi']}] (config/learn/crash_search.json); no source",
            "reason": "EXPERIMENTAL CEM candidate; not a fitted or sourced value",
        }
    return {
        "schema": "parc.racecraft-defaults/1",
        "note": note,
        "defaults": {k: float(f"{values[k]:.6g}") for k in ctx.knobs},
        "entries": entries,
    }


def run_episode(ctx: Ctx, tag: str, seed: int, track: str, laps: int, knob_file: Path | None) -> dict:
    """One race through race-export.ts. Returns the metrics of its race.json (reads it back if it already exists)."""
    race = ctx.cfg["race"]
    ep_root = ctx.out / "episodes"
    out_dir = ep_root / tag
    rj = out_dir / "race.json"
    meta_path = ep_root / f"{tag}.meta.json"
    if not rj.exists():
        if out_dir.exists():
            n = 0
            aside = out_dir.with_name(f"{out_dir.name}.partial{n}")
            while aside.exists():
                n += 1
                aside = out_dir.with_name(f"{out_dir.name}.partial{n}")
            out_dir.rename(aside)
        cmd = NODE_ARGS + [
            RACE_EXPORT,
            "--track", track, "--car", race["car"], "--laps", str(laps), "--cars", str(race["cars"]),
            "--seed", str(seed), "--damage", race["damage"], "--rules-profile", race["rules_profile"],
            "--race-events", race["race_events"], "--traffic-safety", race["traffic_safety"],
            "--trace-hz", str(ctx.trace_hz), "--out-dir", str(out_dir),
        ]
        if knob_file is None:
            cmd += ["--racecraft", "off"]
        else:
            cmd += ["--racecraft", "on", "--racecraft-file", str(knob_file)]
        log = ctx.out / "logs" / f"{tag}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        with log.open("w") as lf:
            rc = subprocess.run(cmd, cwd=ctx.world, stdout=lf, stderr=subprocess.STDOUT).returncode
        wall = time.time() - t0
        if rc != 0 or not rj.exists():
            raise RuntimeError(f"episode {tag} failed (rc={rc}); see {log}")
        _write_json(meta_path, {"tag": tag, "wall_s": round(wall, 1), "cmd_knob_file": str(knob_file) if knob_file else None})
    with rj.open() as f:
        doc = json.load(f)
    m = metrics(doc)
    m.update({"tag": tag, "seed": seed, "track": track, "laps": laps,
              "knob_file": str(knob_file) if knob_file else None})
    if meta_path.exists():
        m["wall_s"] = json.loads(meta_path.read_text()).get("wall_s")
    m["race_sha256_file"] = str(rj)
    return m


def metrics(doc: dict) -> dict:
    cars = doc["cars"]
    contacts = sum(int(c["incidents"]["contacts"]) for c in cars)
    spins = sum(int(c["incidents"]["spins"]) for c in cars)
    retired_msgs = {m["text"] for m in doc["race_control"] if m.get("kind") == "retired"}
    retirements = len(retired_msgs)
    cars_retired = sum(1 for c in cars if c["retired"])
    laps_ms = [t for c in cars if not c["retired"] for t in c["lap_times_ms"]]
    mean_lap_ms = (sum(laps_ms) / len(laps_ms)) if laps_ms else None
    return {
        "contacts": contacts,
        "spins": spins,
        "retirements": retirements,
        "cars_retired_flag": cars_retired,
        "mean_lap_ms": mean_lap_ms,
        "timed_laps": len(laps_ms),
        "finished": bool(doc.get("finished")),
    }


def lap_loss_pct(m: dict, base: dict) -> float:
    if m["mean_lap_ms"] is None or base["mean_lap_ms"] is None:
        return 100.0  # no timed laps: a penalty, not a reward
    return 100.0 * (m["mean_lap_ms"] / base["mean_lap_ms"] - 1.0)


def reward(m: dict, base: dict, w: dict) -> float:
    return -(w["contacts"] * m["contacts"] + w["spins"] * m["spins"] + w["retirements"] * m["retirements"]) \
        - w["lap_time_pct"] * lap_loss_pct(m, base)


def run_many(ctx: Ctx, jobs: list[dict]) -> list[dict]:
    """jobs: dicts for run_episode. Each is retried once on failure; results come back in job order."""
    def one(j):
        for attempt in (1, 2):
            try:
                return run_episode(ctx, **j)
            except RuntimeError as e:
                if attempt == 2:
                    raise
                print(f"retry {j['tag']}: {e}", file=sys.stderr, flush=True)
        raise AssertionError("unreachable")

    with ThreadPoolExecutor(max_workers=ctx.workers) as ex:
        return list(ex.map(one, jobs))


def sample(rng: random.Random, mu: dict, sigma: dict, ctx: Ctx) -> dict:
    x = {}
    for k in ctx.knobs:
        b = ctx.cfg["knobs"][k]
        v = rng.gauss(mu[k], sigma[k])
        x[k] = min(b["hi"], max(b["lo"], v))
    return x


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--world", default="world")
    ap.add_argument("--f1-dir", default=".")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--generations", type=int, default=None)
    ap.add_argument("--population", type=int, default=None)
    ap.add_argument("--train-seeds", default=None)
    ap.add_argument("--skip-heldout", action="store_true")
    ap.add_argument("--heldout-only", action="store_true")
    args = ap.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text())
    if args.generations is not None:
        cfg["search"]["generations"] = args.generations
    if args.population is not None:
        cfg["search"]["population"] = args.population
    if args.train_seeds is not None:
        cfg["train_seeds"] = [int(s) for s in args.train_seeds.split(",")]
    out = Path(args.out).resolve()  # episodes run with cwd=world, so every path handed to them is absolute
    out.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(cfg, out, Path(args.world).resolve(), Path(args.f1_dir).resolve(), args.workers)
    _write_json(out / "config_used.json", cfg)
    log = out / "log.jsonl"
    w = cfg["reward_weights"]
    race = cfg["race"]
    train = cfg["train_seeds"]
    K = ctx.knobs
    s = cfg["search"]
    kb = cfg["knobs"]

    # ---- baseline: racecraft OFF on every training seed (the lap-time reference)
    base_path = out / "baseline_train.json"
    if base_path.exists():
        base = {int(k): v for k, v in json.loads(base_path.read_text()).items()}
    else:
        res = run_many(ctx, [dict(tag=f"base_off_s{sd}", seed=sd, track=race["track"], laps=race["laps"], knob_file=None) for sd in train])
        base = {r["seed"]: r for r in res}
        _write_json(base_path, {str(k): v for k, v in base.items()})
        for r in res:
            _append_jsonl(log, {"phase": "baseline", **r})

    # ---- CEM state
    state_path = out / "state.json"
    if state_path.exists():
        st = json.loads(state_path.read_text())
    else:
        mu0 = {k: kb[k]["init"] for k in K}
        sig0 = {k: s["sigma_init_frac"] * (kb[k]["hi"] - kb[k]["lo"]) for k in K}
        st = {"next_gen": 0, "mu": mu0, "sigma": sig0, "best": None, "gens": []}
    n_elite = max(2, round(s["elite_fraction"] * s["population"]))
    sigma_floor = {k: s["sigma_floor_frac"] * (kb[k]["hi"] - kb[k]["lo"]) for k in K}

    if not args.heldout_only:
        for gen in range(st["next_gen"], s["generations"]):
            rng = random.Random(cfg["search"]["sampler_seed"] * 1000 + gen)
            cands = []
            for c in range(s["population"]):
                if gen == 0 and c == 0:
                    cands.append({k: kb[k]["init"] for k in K})  # the reference point: the upstream defaults
                else:
                    cands.append(sample(rng, st["mu"], st["sigma"], ctx))
            # candidate knob files, then episodes (candidate x train seed)
            cfiles = []
            for c, x in enumerate(cands):
                kf = out / "candidates" / f"gen{gen:02d}_c{c:02d}.json"
                if not kf.exists():
                    _write_json(kf, knob_file_doc(ctx, x, f"EXPERIMENTAL CEM gen {gen} candidate {c}; ASSUMED"))
                cfiles.append(kf)
            jobs = [dict(tag=f"g{gen:02d}_c{c:02d}_s{sd}", seed=sd, track=race["track"], laps=race["laps"], knob_file=cfiles[c])
                    for c in range(len(cands)) for sd in train]
            res = run_many(ctx, jobs)
            per_cand = []
            for c, x in enumerate(cands):
                rs = [res[c * len(train) + i] for i in range(len(train))]
                rewards = [reward(r, base[r["seed"]], w) for r in rs]
                rec = {
                    "gen": gen, "cand": c, "knobs": {k: round(x[k], 6) for k in K},
                    "reward": sum(rewards) / len(rewards),
                    "contacts": sum(r["contacts"] for r in rs) / len(rs),
                    "spins": sum(r["spins"] for r in rs) / len(rs),
                    "retirements": sum(r["retirements"] for r in rs) / len(rs),
                    "lap_loss_pct": sum(lap_loss_pct(r, base[r["seed"]]) for r in rs) / len(rs),
                    "per_seed_reward": rewards,
                }
                per_cand.append(rec)
                _append_jsonl(log, {"phase": "train", **rec})
            ranked = sorted(per_cand, key=lambda r: r["reward"], reverse=True)
            elites = ranked[:n_elite]
            new_mu, new_sig = {}, {}
            for k in K:
                vals = [e["knobs"][k] for e in elites]
                m_ = sum(vals) / len(vals)
                sd_ = math.sqrt(sum((v - m_) ** 2 for v in vals) / len(vals))
                new_mu[k] = m_
                new_sig[k] = max(sigma_floor[k], s["sigma_smoothing"] * sd_ + (1 - s["sigma_smoothing"]) * st["sigma"][k])
            if st["best"] is None or ranked[0]["reward"] > st["best"]["reward"]:
                st["best"] = dict(ranked[0], gen_found=gen)
            st["gens"].append({
                "gen": gen, "best_reward": ranked[0]["reward"],
                "mean_reward": sum(r["reward"] for r in per_cand) / len(per_cand),
                "best_knobs": ranked[0]["knobs"], "elite_mean_reward": sum(e["reward"] for e in elites) / len(elites),
                "mu_next": new_mu, "sigma_next": new_sig,
            })
            st["mu"], st["sigma"], st["next_gen"] = new_mu, new_sig, gen + 1
            _write_json(state_path, st)
            print(f"gen {gen}: best {ranked[0]['reward']:.3f} mean {st['gens'][-1]['mean_reward']:.3f}", flush=True)

    # ---- outputs: learning curve + best knobs
    gens = st["gens"]
    with (out / "learning_curve.csv").open("w") as f:
        f.write("gen,best_reward,mean_reward,elite_mean_reward\n")
        for g in gens:
            f.write(f"{g['gen']},{g['best_reward']:.4f},{g['mean_reward']:.4f},{g['elite_mean_reward']:.4f}\n")
    _write_json(out / "best_knobs.json", {"status": "EXPERIMENTAL, ASSUMED", "best": st["best"], "selection": "highest mean reward over the train seeds, all generations"})
    best_knobs = st["best"]["knobs"]
    best_file = out / "candidates" / "best_knobs.json"
    _write_json(best_file, knob_file_doc(ctx, best_knobs, "EXPERIMENTAL best knobs from the CEM run; ASSUMED"))

    if args.skip_heldout:
        return 0

    # ---- held-out: three arms, each on the held-out seeds and the held-out circuit
    arms = {
        "racecraft_off": None,
        "on_proposal_defaults": ctx.f1 / "config" / "world" / "racecraft_defaults.json",
        "on_learned": best_file,
    }
    ho = cfg["heldout"]
    rows = []
    jobs = []
    for arm, kf in arms.items():
        for sd in ho["seeds"]:
            jobs.append(dict(tag=f"ho_{arm}_rwanda_s{sd}", seed=sd, track=race["track"], laps=race["laps"], knob_file=kf))
        for sd in ho["circuit"]["seeds"]:
            jobs.append(dict(tag=f"ho_{arm}_{ho['circuit']['track']}_s{sd}", seed=sd, track=ho["circuit"]["track"],
                             laps=ho["circuit"]["laps"], knob_file=kf))
    res = run_many(ctx, jobs)
    by_tag = {r["tag"]: r for r in res}
    # each arm is compared with the racecraft-off run of the same seed and track
    for arm in arms:
        for trk, seeds in [(race["track"], ho["seeds"]), (ho["circuit"]["track"], ho["circuit"]["seeds"])]:
            tr_key = "rwanda" if trk == race["track"] else trk
            for sd in seeds:
                r = by_tag[f"ho_{arm}_{tr_key}_s{sd}"]
                off = by_tag[f"ho_racecraft_off_{tr_key}_s{sd}"]
                row = {"arm": arm, "track": trk, "seed": sd, "contacts": r["contacts"], "spins": r["spins"],
                       "retirements": r["retirements"], "lap_change_pct": lap_loss_pct(r, off),
                       "off_contacts": off["contacts"], "off_spins": off["spins"], "off_retirements": off["retirements"]}
                rows.append(row)
                _append_jsonl(log, {"phase": "heldout", **row})
    with (out / "heldout_per_seed.csv").open("w") as f:
        keys = list(rows[0].keys())
        f.write(",".join(keys) + "\n")
        for r in rows:
            f.write(",".join(str(round(r[k], 4)) if isinstance(r[k], float) else str(r[k]) for k in keys) + "\n")
    lines = [f"{'arm':22s} {'track':22s} {'n':>2s} {'contacts':>9s} {'spins':>7s} {'retire':>7s} {'lap_chg%':>9s}"]
    for trk in (race["track"], ho["circuit"]["track"]):
        for arm in arms:
            rs = [r for r in rows if r["arm"] == arm and r["track"] == trk]
            n = len(rs)
            lines.append(f"{arm:22s} {trk:22s} {n:2d} {sum(r['contacts'] for r in rs)/n:9.2f} {sum(r['spins'] for r in rs)/n:7.2f} "
                         f"{sum(r['retirements'] for r in rs)/n:7.2f} {sum(r['lap_change_pct'] for r in rs)/n:9.3f}")
    text = "\n".join(lines) + "\n(means per race; lap_chg% vs racecraft_off on the same seed and track; EXPERIMENTAL, ASSUMED)\n"
    (out / "heldout_table.txt").write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

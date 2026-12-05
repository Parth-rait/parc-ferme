"""EXPERIMENTAL / MODELLED. Calibrate on Track A's clean tables, train Q-learning per circuit, grade held-out races.

    python -m parc.learn.real_run --clean-root data/clean --out outputs/learn/real_2026-12-04/<jobid> \
        --episodes 30000 --workers 8

Two modes, chosen from the built races and written into every output:

  PROPER_2022_23_FIT_2024_VALID  enough built 2022-23 fit races and 2024 races (MIN_FIT_RACES, MIN_VALID_RACES).
      Fit on 2022 and 2023, grade the 2024 races.
  PRELIMINARY_PARTIAL_DATA       too few. Fit on the built 2022-23 races that are not held out. Hold out the latest
      n // HOLDOUT_EVERY rounds of each fit season (round order) and every built 2024 race, then grade the held-out
      races. A held-out race at a circuit with no fit-year race is graded under the pooled coefficients with its own
      lap count (policy label POOLED_UNSEEN_CIRCUIT).

Writes calibration.json and eval.json into --out (refuses to overwrite). When there is no usable split, it writes both
files with the reason and exits 0. 2025 is never read (calibrate_real guards every race id).
"""

from __future__ import annotations

import argparse
import copy
import json
from multiprocessing import Pool
from pathlib import Path

import yaml

from parc.learn import calibrate_real as cal
from parc.learn.agents import QLearningAgent
from parc.learn.env_pit import PitParams
from parc.learn.real_env import (
    START_COMPOUND_INDEX,
    actual_plan,
    fixed_realised,
    greedy_cost,
    oracle_cost,
    params_from_calibration,
    replay_cost,
    train_agent,
)
from parc.learn.train import check_disjoint

SC_CODES = cal.SC_CODES

PROPER = "PROPER_2022_23_FIT_2024_VALID"
PRELIMINARY = "PRELIMINARY_PARTIAL_DATA"
MODELLED = "MODELLED/EXPERIMENTAL"
MIN_FIT_RACES = 6  # built 2022-23 races needed for the proper split
MIN_VALID_RACES = 3  # built 2024 races needed for the proper split
HOLDOUT_EVERY = 3  # preliminary: hold out n // HOLDOUT_EVERY latest rounds of each fit season

PRELIM_NOTE = (
    "PRELIMINARY_PARTIAL_DATA: too few built races for the 2022-23 fit / 2024 validation split. Fit on the built "
    "2022-23 races not held out; the held-out races are the latest rounds of each fit season and every built 2024 "
    "race. Results are indicative only and are not the proper validation."
)


def _winner(df) -> tuple[str, list[tuple[int, str]], str]:
    """Winner's pit-in laps with the compound fitted next, and the start compound. Both from features rows."""
    last = int(df["lap"].max())
    top = df[(df["lap"] == last) & (df["position"] == 1)]
    if top.empty:
        raise ValueError("no position-1 row on the final lap")
    drv = str(top["driver"].iloc[0])
    w = df[df["driver"] == drv].sort_values("lap")
    start = str(w.iloc[0]["compound"])
    stops = []
    for r in w[w["pit_in"].astype(bool)].itertuples(index=False):
        nxt = w[w["lap"] == int(r.lap) + 1]
        if not nxt.empty:
            stops.append((int(r.lap), str(nxt.iloc[0]["compound"])))
    return drv, stops, start


def _sc_by_lap(df, n: int) -> list[bool]:
    flags = [False] * n
    for r in df[["lap", "track_status"]].itertuples(index=False):
        if 1 <= int(r.lap) <= n and any(ch in SC_CODES for ch in str(r.track_status)):
            flags[int(r.lap) - 1] = True
    return flags


def _train_job(args):
    key, kw, episodes, seed = args
    agent = train_agent(kw, episodes, seed)
    return key, agent.q


def _grade_race(circ_name: str, rid: str, df, n: int, block: dict, q) -> dict:
    kw, _ = params_from_calibration(block)
    drv, stops, start = _winner(df)
    kw["start_compound"] = START_COMPOUND_INDEX.get(start, 1)
    rec: dict = {
        "race_id": rid,
        "circuit": circ_name,
        "winner": drv,
        "winner_stops": stops,
        "winner_start": start,
        "label": MODELLED,
    }
    if n != kw["laps"]:
        rec["skipped"] = f"lap count {n} differs from circuit calibration {kw['laps']}"
        return rec
    real = fixed_realised(kw, _sc_by_lap(df, n), block["pit_loss_s"]["value"])
    p = PitParams(**kw)

    agent = QLearningAgent(p, 0)
    agent.q = q
    o_cost, o_plan = oracle_cost(kw, real)
    rl_cost, rl_plan, rl_rule = greedy_cost(agent, kw, real)
    act_cost, act_err = replay_cost(kw, real, actual_plan(n, stops))
    rec.update(
        {
            "oracle_cost_s": round(o_cost, 3),
            "rl_cost_s": round(rl_cost, 3),
            "rl_rule_ok": rl_rule,
            "actual_cost_s": None if act_cost is None else round(act_cost, 3),
            "actual_not_replayable": act_err,
            "rl_minus_oracle_s": round(rl_cost - o_cost, 3),
            "actual_minus_oracle_s": None if act_cost is None else round(act_cost - o_cost, 3),
            "oracle_plan": list(o_plan),
            "rl_plan": list(rl_plan),
        }
    )
    return rec


def _order(rounds: dict[str, int]):
    return lambda r: (int(r[:4]), rounds.get(r, 0), r)


def choose_mode(ids) -> str:
    """PROPER only when there are enough built 2022-23 fit races and built 2024 races; otherwise PRELIMINARY."""
    fit = [r for r in ids if int(r[:4]) in cal.FIT_YEARS]
    valid = [r for r in ids if int(r[:4]) in cal.VALID_YEARS]
    return PROPER if len(fit) >= MIN_FIT_RACES and len(valid) >= MIN_VALID_RACES else PRELIMINARY


def preliminary_split(ids, rounds: dict[str, int] | None = None) -> tuple[list[str], list[str]]:
    """(fit, holdout) for partial data. Guards every id (2025 refused) and checks the two lists are disjoint.

    Holdout: the latest n // HOLDOUT_EVERY rounds of each fit season, plus every built 2024 race. If that holds out no
    fit-year race and there are at least two of them, the last fit-year race is held out. Either list may be empty.
    """
    rounds = rounds or {}
    ids = list(ids)
    cal.guard_years(ids)
    key = _order(rounds)
    fit_c = sorted((r for r in ids if int(r[:4]) in cal.FIT_YEARS), key=key)
    valid_c = sorted((r for r in ids if int(r[:4]) in cal.VALID_YEARS), key=key)
    hold: list[str] = []
    for year in cal.FIT_YEARS:
        rs = [r for r in fit_c if int(r[:4]) == year]
        k = len(rs) // HOLDOUT_EVERY
        if k:
            hold += rs[len(rs) - k :]
    if not hold and len(fit_c) >= 2:
        hold = [fit_c[-1]]
    fit = [r for r in fit_c if r not in hold]
    holdout = sorted(hold + valid_c, key=key)
    check_disjoint(fit, holdout)
    return fit, holdout


def unseen_block(pooled: dict, rid: str, laps: int) -> dict:
    """Pooled coefficients for a circuit with no fit-year race, with that race's own lap count."""
    blk = copy.deepcopy(pooled)
    blk["laps"] = {"label": "MEASURED", "value": float(laps), "source_races": [rid]}
    blk["block_label"] = "POOLED_UNSEEN_CIRCUIT"
    blk["note"] = (
        f"no fit-year race at {cal.circuit_of(rid)}: pooled coefficients, own lap count {laps}"
    )
    return blk


def _relabel_preliminary(doc: dict, fit_ids: list[str], holdout: list[str]) -> None:
    doc["mode"] = PRELIMINARY
    doc["label"] = PRELIMINARY
    doc["valid_years"] = []
    doc["valid_races"] = []
    doc["holdout_races"] = holdout
    doc["fit_races"] = fit_ids
    doc["split_check"] = (
        "preliminary: holdout disjoint from fit (check_disjoint); no 2025 (year guard)"
    )
    doc["notes"] = [PRELIM_NOTE] + list(doc.get("notes", []))
    for block in [doc["pooled_all_circuits"], *doc["circuits"].values()]:
        block.pop("validation_2024", None)
        block["mode_label"] = PRELIMINARY


def _plan(doc: dict, races: dict, holdout: list[str], mode: str, load_errors: dict[str, str]):
    """Policies to train ({key: circuit block}) and the grading list [(key, circuit, race_id, block)]."""
    policies: dict[str, dict] = {}
    todo: list = []
    skipped: list[dict] = []
    for rid in holdout:
        circ = cal.circuit_of(rid)
        if rid not in races:
            skipped.append(
                {
                    "race_id": rid,
                    "circuit": circ,
                    "skipped": f"could not load: {load_errors.get(rid)}",
                }
            )
            continue
        if circ in doc["circuits"]:
            key, block = circ, doc["circuits"][circ]
        elif mode == PRELIMINARY:
            key, block = (
                f"UNSEEN:{rid}",
                unseen_block(doc["pooled_all_circuits"], rid, races[rid][1]),
            )
        else:
            skipped.append(
                {"race_id": rid, "circuit": circ, "skipped": "no fit-year block for this circuit"}
            )
            continue
        policies.setdefault(key, block)
        todo.append((key, circ, rid, block))
    return policies, todo, skipped


def _train_all(policies: dict[str, dict], episodes: int, seed: int, workers: int) -> dict:
    jobs = [
        (key, params_from_calibration(block)[0], episodes, seed) for key, block in policies.items()
    ]
    qs: dict[str, object] = {}
    if jobs:
        with Pool(min(workers, len(jobs))) as pool:
            for key, q in pool.imap_unordered(_train_job, jobs):
                qs[key] = q
    return qs


def _rounds(config_dir: Path) -> dict[str, int]:
    """Round number per race id, for ordering the holdout. Empty when the config is not there (id order is used)."""
    try:
        config_dir = Path(config_dir)
        if (config_dir / "races").is_dir():
            config_dir = config_dir / "races"
        rounds = {}
        for path in sorted(config_dir.glob("*.yaml")):
            document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for race in document.get("races", []):
                rounds[str(race["race_id"])] = int(race["round"])
        return rounds
    except Exception:  # noqa: BLE001 - ordering falls back to the race id
        return {}


def _write_outputs(out: Path, doc: dict, summary: dict, races: list[dict]) -> None:
    (out / "eval.json").write_text(
        json.dumps({"summary": summary, "races": races}, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


def _insufficient(out: Path, ids: list[str], reason: str) -> int:
    doc = {
        "label": PRELIMINARY,
        "mode": PRELIMINARY,
        "status": "NOT_CALIBRATED",
        "reason": reason,
        "built_races": ids,
    }
    cal.write(doc, out / "calibration.json")
    summary = {
        "label": PRELIMINARY,
        "mode": PRELIMINARY,
        "n_graded": 0,
        "n_skipped": 0,
        "reason": reason,
        "built_races": ids,
    }
    _write_outputs(out, doc, summary, [])
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--clean-root", type=Path, default=Path("data/clean"))
    ap.add_argument("--config-dir", type=Path, default=Path("config/races"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--episodes", type=int, default=30000)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    if args.out.exists() and any(args.out.iterdir()):
        print(f"refusing to overwrite {args.out}")
        return 3
    args.out.mkdir(parents=True, exist_ok=True)

    ids = cal.discover(args.clean_root)
    mode = choose_mode(ids)
    rounds = _rounds(args.config_dir)
    print(f"built races: {len(ids)}; mode: {mode}")

    if mode == PROPER:
        fit_ids, holdout = cal.split_ids(ids)[0], cal.split_ids(ids)[1]
        doc = cal.calibrate(args.clean_root, ids, seed=args.seed)
        label = MODELLED
    else:
        fit_ids, holdout = preliminary_split(ids, rounds)
        if not fit_ids or not holdout:
            return _insufficient(
                args.out,
                ids,
                f"no usable preliminary split from {len(ids)} built race(s): "
                "need one fit race and one held-out race",
            )
        try:
            doc = cal.calibrate(args.clean_root, fit_ids, seed=args.seed)
        except RuntimeError as e:
            return _insufficient(args.out, ids, f"calibration failed: {e}")
        _relabel_preliminary(doc, fit_ids, holdout)
        label = PRELIMINARY

    cal.write(doc, args.out / "calibration.json")

    races: dict = {}
    load_errors: dict[str, str] = {}
    for r in holdout:
        try:
            races[r] = cal.load_race(args.clean_root, r)
        except Exception as e:  # noqa: BLE001 - one unreadable race must not hide the others
            load_errors[r] = f"{type(e).__name__}: {e}"

    policies, todo, grades = _plan(doc, races, holdout, mode, load_errors)
    qs = _train_all(policies, args.episodes, args.seed, args.workers)

    for key, circ, rid, block in todo:
        df, n = races[rid]
        try:
            rec = _grade_race(circ, rid, df, n, block, qs[key])
        except (ValueError, KeyError) as e:
            rec = {"race_id": rid, "circuit": circ, "skipped": str(e), "label": MODELLED}
        rec["label"] = label
        rec["mode"] = mode
        rec["policy"] = key
        rec["policy_block"] = block.get("block_label", block.get("label"))
        grades.append(rec)

    done = [g for g in grades if "rl_cost_s" in g]
    summary = {
        "label": label,
        "mode": mode,
        "n_fit_races": len(fit_ids),
        "n_holdout_races": len(holdout),
        "fit_races": fit_ids,
        "holdout_races": holdout,
        "validation": (
            "2024 races, fit on 2022-23 (proper split)"
            if mode == PROPER
            else "held-out races of the same seasons: latest rounds of each fit season and every built 2024 race; "
            "NOT the 2022-23 / 2024 split"
        ),
        "n_graded": len(done),
        "n_skipped": len(grades) - len(done),
        "mean_rl_minus_oracle_s": _mean([g["rl_minus_oracle_s"] for g in done]),
        "mean_actual_minus_oracle_s": _mean(
            [g["actual_minus_oracle_s"] for g in done if g["actual_minus_oracle_s"] is not None]
        ),
        "baseline_backend": "not run: BaselineBackend is a per-cut advice API, no whole-race plan output",
        "note": "Scored by the calibrated model that trained the policy; no World replay, so not validation.",
    }
    if mode == PRELIMINARY:
        summary["warning"] = PRELIM_NOTE
    _write_outputs(args.out, doc, summary, grades + [])
    return 0


def _mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


if __name__ == "__main__":
    raise SystemExit(main())

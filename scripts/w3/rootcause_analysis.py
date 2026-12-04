#!/usr/bin/env python3
"""W3 root-cause analysis (2026-12-03). Standard library only; run on the HPC against the diagnostic outputs under ~/f1/outputs.

  python3 scripts/w3/rootcause_analysis.py task1 OUTDIR   tick logs of the three seed-1 diagnostic runs (VRS lap 1)
  python3 scripts/w3/rootcause_analysis.py events OUTDIR  damage / spin / contact timelines from the full logged races (tasks 3, 4)

Every number is MODELLED (a World run). Contact 'impulse' and 'angle' are proxies from the incident fields the World reports
(impact speed, lateral speeds, the frame count); the World's applied velocity deltas are not logged. Each output file records its own inputs.
"""
from __future__ import annotations

import csv
import json
import math
import os
import statistics
import sys
from collections import defaultdict

HOME = os.environ.get("F1_ROOT", os.path.expanduser("~/f1"))  # F1_ROOT: the project root holding outputs/ (local copies)
OUT_ROOT = os.path.join(HOME, "outputs", "w3_rootcause_2026-12-03")
TICK_DT = 1.0 / 120.0
EP_GAP_S = 1.0  # a new contact episode after 1 s without overlap (ai-opponents.ts noteContact)
# trace column indices (race-export.ts TRACE_COLUMNS order; checked against outputs/w3C_A_s1/traces/VRS.json)
TR_ELAPSED, TR_LAP, TR_DIST, TR_CUM, TR_SPEED, TR_X, TR_Z, TR_YAW, TR_THROTTLE, TR_BRAKE, TR_STEER = 3, 4, 5, 6, 7, 8, 10, 11, 17, 18, 19


def fnum(v: str):
    if v == "" or v is None:
        return None
    return float(v)


def load_ticks(path: str) -> dict[str, list[dict]]:
    """code -> rows in time order; numeric columns as floats ('inf'/'nan' parse as floats), empty wall_atms as None"""
    out: dict[str, list[dict]] = defaultdict(list)
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            rec = {}
            for k, v in row.items():
                if k in ("code", "mode"):
                    rec[k] = v
                elif k == "wall_atms":
                    rec[k] = fnum(v)
                else:
                    rec[k] = float(v)
            out[rec["code"]].append(rec)
    return out


def by_time(rows: list[dict]) -> dict[float, dict]:
    return {round(r["t_s"], 6): r for r in rows}


def first(rows: list[dict], pred):
    for r in rows:
        if pred(r):
            return r
    return None


def snap(r: dict) -> dict:
    keys = ["t_s", "mode", "s_m", "lat_m", "half_width_m", "off_road", "speed_mps", "slip_rad", "head_err_rad", "yaw_rate_radps",
            "steer", "throttle", "brake", "line_offset_m", "bias_m", "target_offset_m", "speed_cap_mps", "target_speed_mps",
            "wall_atms", "contact", "damage_overall"]
    return {k: (round(r[k], 4) if isinstance(r[k], float) else r[k]) for k in keys}


def task1(outdir: str) -> None:
    runs = {
        "C_normal_full_field": os.path.join(HOME, "outputs", "w3rc_w3b_c", "diag", "tick_log.csv"),
        "A_vrs_alone": os.path.join(HOME, "outputs", "w3rc_w3b_solo_vrs", "diag", "tick_log.csv"),
        "B_full_grid_no_car_contact": os.path.join(HOME, "outputs", "w3rc_w3b_nocontact", "diag", "tick_log.csv"),
    }
    ticks = {k: load_ticks(p) for k, p in runs.items()}
    V = {k: t.get("VRS", []) for k, t in ticks.items()}
    res: dict = {"schema": "parc.w3-rootcause-task1/1", "label": "MODELLED", "inputs": runs,
                 "reference_trace": os.path.join(HOME, "outputs", "w3B_repair_tyres_s1", "traces", "VRS.json")}

    # 1. start identity: C's VRS against the original gate's 10 Hz trace (the same config), first 25 s
    ref_path = res["reference_trace"]
    with open(ref_path) as f:
        ref_rows = json.load(f)
    c_by_t = by_time(V["C_normal_full_field"])
    diffs = []
    matched = 0
    for row in ref_rows:
        el = row[TR_ELAPSED]
        if el > 25.0:
            break
        key = round(el, 6)
        hit = c_by_t.get(key)
        if hit is None:
            continue
        matched += 1
        diffs.append(max(abs(hit["x_m"] - row[TR_X]), abs(hit["z_m"] - row[TR_Z]), abs(hit["speed_mps"] - row[TR_SPEED])))
    res["validation_C_vs_gate_trace"] = {
        "samples_matched": matched,
        "max_abs_diff_x_z_speed": max(diffs) if diffs else None,
        "note": "0 or ~1e-3 m means the diagnostic run reproduces the original gate's VRS exactly (10 Hz sample times).",
    }

    # 2. first divergence of VRS from C: A (no other cars) and B (no car-to-car contact)
    def first_div(other: list[dict]) -> dict | None:
        oc = by_time(other)
        for r in V["C_normal_full_field"]:
            k = round(r["t_s"], 6)
            o = oc.get(k)
            if o is None:
                continue
            d = max(abs(r["x_m"] - o["x_m"]), abs(r["z_m"] - o["z_m"]), abs(r["speed_mps"] - o["speed_mps"]))
            if d > 1e-6:
                return {"t_s": round(r["t_s"], 4), "max_abs_diff": d}
        return None

    res["first_divergence_from_C"] = {
        "A_vrs_alone": first_div(V["A_vrs_alone"]),
        "B_no_car_contact": first_div(V["B_full_grid_no_car_contact"]),
    }

    # 3. per scenario: first off-road, first contact, first wall hit, first brake, first mode change, lateral and speed at those
    summary = {}
    for name, rows in V.items():
        if not rows:
            summary[name] = {"rows": 0}
            continue
        off = first(rows, lambda r: r["off_road"] == 1)
        con = first(rows, lambda r: r["contact"] == 1)
        wall = first(rows, lambda r: r["wall_atms"] is not None)
        brk = first(rows, lambda r: r["brake"] > 0.2)
        mode = first(rows, lambda r: r["mode"] != "racing")
        summary[name] = {
            "rows": len(rows),
            "t_last_s": round(rows[-1]["t_s"], 4),
            "first_off_road": snap(off) if off else None,
            "first_contact": snap(con) if con else None,
            "first_wall_hit": snap(wall) if wall else None,
            "first_brake_over_0.2": snap(brk) if brk else None,
            "first_non_racing_mode": snap(mode) if mode else None,
            "contact_rows": sum(1 for r in rows if r["contact"] == 1),
            "max_abs_lat_m": round(max(abs(r["lat_m"]) for r in rows), 3),
        }
    res["scenarios"] = summary

    # 4. the 0.25 s table for C and A over the first 25 s (the state of the car as the field steps it)
    table = {}
    for name in ("C_normal_full_field", "A_vrs_alone"):
        keep = []
        nxt = 0.0
        for r in V[name]:
            if r["t_s"] + 1e-9 >= nxt:
                keep.append(snap(r))
                nxt += 0.25
        table[name] = keep
    res["table_0p25s"] = table

    # 5. the first 3 s of braking into turn 1 region: rows with brake > 0.2 in C, the first 12 such rows
    brakes = [snap(r) for r in V["C_normal_full_field"] if r["brake"] > 0.2][:12]
    res["C_first_brake_rows"] = brakes

    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "task1_vrs_lap1.json"), "w") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    print(json.dumps({"validation": res["validation_C_vs_gate_trace"], "first_divergence_from_C": res["first_divergence_from_C"],
                      "scenarios": {k: {kk: v[kk] for kk in ("first_off_road", "first_contact") if kk in v} for k, v in summary.items() if "rows" in v and v["rows"]}},
                     indent=1))


def load_events(path: str) -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def episodes(contacts: list[dict]) -> list[dict]:
    """Contact episodes per pair: a new one after EP_GAP_S without an overlapping frame (noteContact's rule)."""
    by_pair: dict[tuple, list[dict]] = defaultdict(list)
    for c in sorted(contacts, key=lambda e: e["t_s"]):
        by_pair[tuple(sorted((c["a"], c["b"])))].append(c)
    out = []
    for pair, lst in by_pair.items():
        cur = None
        last = None
        for c in lst:
            if cur is None or c["t_s"] - last > EP_GAP_S:
                cur = {"pair": list(pair), "start_s": c["t_s"], "end_s": c["t_s"], "frames": []}
                out.append(cur)
            cur["frames"].append(c)
            cur["end_s"] = c["t_s"]
            last = c["t_s"]
    out.sort(key=lambda e: e["start_s"])
    for e in out:
        fr = e["frames"]
        e["n_frames"] = len(fr)
        e["duration_s"] = round(e["end_s"] - e["start_s"], 4)
        e["max_impact_mps"] = round(max(f["impactMs"] for f in fr), 3)
        e["impact_speed_sum_mps_x_frame_dt"] = round(sum(f["impactMs"] for f in fr) * TICK_DT, 4)
        e["impulse_proxy_note"] = "sum of impact speed x 1/120 s over the overlap frames: a proxy, not the applied impulse"
        e["angle_proxy_rad_first_frame"] = round(math.atan2(abs(fr[0]["aLatSpeedMs"] - fr[0]["bLatSpeedMs"]), max(fr[0]["impactMs"], 1e-6)), 4)
        del e["frames"]
    return out


def trace_by_time(run_dir: str, code: str) -> dict[float, list]:
    with open(os.path.join(run_dir, "traces", f"{code}.json")) as f:
        rows = json.load(f)
    return {round(r[TR_ELAPSED], 6): r for r in rows}


def pair_timeline(run_dir: str, a: str, b: str) -> list[dict]:
    A = trace_by_time(run_dir, a)
    B = trace_by_time(run_dir, b)
    out = []
    for t in sorted(set(A) & set(B)):
        ra, rb = A[t], B[t]
        if ra[TR_CUM] >= rb[TR_CUM]:
            fc, bc, fr, br = a, b, ra, rb
        else:
            fc, bc, fr, br = b, a, rb, ra
        gap = fr[TR_CUM] - br[TR_CUM]
        closing = br[TR_SPEED] - fr[TR_SPEED]
        out.append({
            "t_s": t, "front": fc, "back": bc, "gap_m": round(gap, 3), "gap_s": round(gap / max(fr[TR_SPEED], 1.0), 4),
            "closing_mps": round(closing, 3), "ttc_s": round(gap / closing, 3) if closing > 0.05 else None,
            "v_front_mps": round(fr[TR_SPEED], 3), "v_back_mps": round(br[TR_SPEED], 3),
            "back_throttle": round(br[TR_THROTTLE], 3), "back_brake": round(br[TR_BRAKE], 3), "back_steer": round(br[TR_STEER], 3),
            "front_throttle": round(fr[TR_THROTTLE], 3), "front_brake": round(fr[TR_BRAKE], 3),
        })
    return out


def attack_spans(tl: list[dict], react_gap_s: float = 0.6) -> list[dict]:
    """Spans where the car behind is within react_gap_s of the car ahead (the World's reactGapS) and closing on it."""
    spans: list[dict] = []
    cur = None
    for r in tl:
        on = r["gap_s"] < react_gap_s and r["closing_mps"] > 0.0 and r["gap_m"] > -5.0
        if on and cur is None:
            cur = {"start_s": r["t_s"], "end_s": r["t_s"], "attacker": r["back"], "defender": r["front"], "min_gap_m": r["gap_m"],
                   "max_closing_mps": r["closing_mps"], "n": 0}
        if on and cur is not None:
            cur["end_s"] = r["t_s"]
            cur["min_gap_m"] = min(cur["min_gap_m"], r["gap_m"])
            cur["max_closing_mps"] = max(cur["max_closing_mps"], r["closing_mps"])
            cur["n"] += 1
        if not on and cur is not None:
            spans.append(cur)
            cur = None
    if cur is not None:
        spans.append(cur)
    for sp in spans:
        sp["duration_s"] = round(sp["end_s"] - sp["start_s"], 2)
        sp["min_gap_m"] = round(sp["min_gap_m"], 3)
        sp["max_closing_mps"] = round(sp["max_closing_mps"], 3)
    return spans


def task_events(outdir: str, run_dir: str, label: str, cars_of_interest: list[str], pairs: list[tuple[str, str]]) -> dict:
    ev = load_events(os.path.join(run_dir, "diag", "events.jsonl"))
    with open(os.path.join(run_dir, "race.json")) as f:
        race = json.load(f)
    rc_cars = {c["code"]: c for c in race["cars"]}
    contacts = [e for e in ev if e.get("kind") == "contact"]
    dmg_inc = [e for e in ev if e.get("kind") == "damage"]
    modes = [e for e in ev if e.get("kind") == "mode"]
    dstates = [e for e in ev if e.get("kind") == "damage_state"]
    offs = [e for e in ev if e.get("kind") == "off_road"]
    retired = [e for e in ev if e.get("kind") == "retired"]
    eps = episodes(contacts)

    # validation: race.json's contacts counter against the episodes this log reconstructs
    counts = defaultdict(int)
    for e in eps:
        counts[e["pair"][0]] += 1
        counts[e["pair"][1]] += 1
    validation = {}
    for code in rc_cars:
        validation[code] = {"race_json_contacts": rc_cars[code]["incidents"]["contacts"], "episodes_from_log": counts.get(code, 0)}

    cars = {}
    for code in cars_of_interest:
        c_eps = [e for e in eps if code in e["pair"]]
        c_raw = sum(1 for e in contacts if code in (e["a"], e["b"]))
        c_dmg = [d for d in dmg_inc if d["code"] == code]
        c_modes = [m for m in modes if m["code"] == code]
        c_states = [d for d in dstates if d["code"] == code]
        c_offs = [o for o in offs if o["code"] == code]
        spins = [m for m in c_modes if m["to"] == "spinning"]
        first_dmg_t = min((st["t_s"] for st in c_states if st["overall"] > 0), default=None)
        first_damage_incident = min((d["t_s"] for d in c_dmg), default=None)
        first_dmg = min((x for x in (first_dmg_t, first_damage_incident) if x is not None), default=None)
        spin_rows = []
        for s in spins:
            prior = [st for st in c_states if st["t_s"] <= s["t_s"]]
            last_state = prior[-1] if prior else None
            prev_contacts = [e for e in c_eps if e["start_s"] <= s["t_s"] <= e["end_s"] + 3.0]
            spin_rows.append({
                "t_s": s["t_s"], "from_mode": s["from"], "speed_mps": s["speed_mps"], "lat_m": s["lat_m"],
                "head_err_rad": s["head_err_rad"], "slip_rad": s["slip_rad"], "yaw_rate_radps": s["yaw_rate_radps"],
                "damage_overall_at_spin": last_state["overall"] if last_state else 0.0,
                "damage_components_at_spin": {k: last_state[k] for k in ("front", "rear", "left", "right")} if last_state else None,
                "contact_episode_within_3s_before_or_during": [{"start_s": e["start_s"], "end_s": e["end_s"], "pair": e["pair"]} for e in prev_contacts],
                "trigger": ("knock" if s["from"] == "startled" else "autopilot_slide_no_knock" if s["from"] == "racing" else "re_spin_after_rejoin" if s["from"] == "rejoining" else s["from"]),
            })
        transitions = defaultdict(int)
        for m in c_modes:
            transitions[f"{m['from']}->{m['to']}"] += 1
        recover = [m for m in c_modes if m["from"] == "spinning" and m["to"] == "racing"]
        stop = [m for m in c_modes if m["from"] == "spinning" and m["to"] == "stopped"]
        last_state = c_states[-1] if c_states else None
        laps = [l for l in json.load(open(os.path.join(run_dir, "laps.json"))) if l["driver_id"] == code]
        lt = [l["lap_time_s"] for l in sorted(laps, key=lambda r: r["lap_number"])]
        base = statistics.median(lt[1:4]) if len(lt) >= 4 else None
        drift = [round(100.0 * (x - base) / base, 2) for x in lt] if base else []
        cars[code] = {
            "grid_position": rc_cars[code]["grid_position"],
            "race_json_incidents": rc_cars[code]["incidents"],
            "race_json_retired": rc_cars[code].get("retired"),
            "contacts_raw_frames": c_raw,
            "contacts_unique_episodes": len(c_eps),
            "contact_episodes": c_eps,
            "damage_registrations": len(c_dmg),
            "damage_registration_severity_sum": round(sum(d["report"]["severity"] for d in c_dmg), 4),
            "damage_registration_by_source": {src: sum(1 for d in c_dmg if d.get("source") == src) for src in ("car", "wall")},
            "first_damage_s": first_dmg,
            "final_damage_components": ({k: round(last_state[k], 4) for k in ("front", "rear", "left", "right")} | {"overall": round(last_state["overall"], 4), "suspension": last_state["suspension"], "punctured": last_state["punctured"], "terminal": last_state["terminal"]}) if last_state else None,
            "spins_counter_entries_into_spinning": len(spins),
            "spin_timeline": spin_rows,
            "spins_before_first_damage": sum(1 for s in spin_rows if s["damage_overall_at_spin"] == 0.0),
            "spin_recoveries_to_racing": len(recover),
            "spin_stops": len(stop),
            "mode_transitions": dict(transitions),
            "off_road_enter_count": sum(1 for o in c_offs if o["state"] == "enter"),
            "off_road_episodes": [{"enter_s": o["t_s"]} for o in c_offs if o["state"] == "enter"],
            "lap_times_s": lt,
            "lap_time_drift_pct_vs_laps_2_4": drift,
        }
    # pairs: gap, closing speed and time-to-collision from the 10 Hz traces; attack spans; contacts; the modes of both cars
    pair_out = {}
    for a, b in pairs:
        key = tuple(sorted((a, b)))
        pe = [e for e in eps if tuple(e["pair"]) == key]
        tl = pair_timeline(run_dir, a, b)
        near = [r for r in tl if r["gap_m"] < 40.0 or any(abs(r["t_s"] - e["start_s"]) <= 15.0 for e in pe)]
        spans = attack_spans(tl)
        for sp in spans:
            sp["contact_inside"] = [{"start_s": e["start_s"], "pair": e["pair"]} for e in pe if sp["start_s"] - 1.0 <= e["start_s"] <= sp["end_s"] + 1.0]
            sp["modes_inside"] = [{"t_s": m["t_s"], "code": m["code"], "from": m["from"], "to": m["to"]} for m in modes if m["code"] in (a, b) and sp["start_s"] - 1.0 <= m["t_s"] <= sp["end_s"] + 1.0]
        pair_out[f"{a}/{b}"] = {
            "contact_episodes": pe,
            "contacts_raw_frames": sum(1 for e in contacts if tuple(sorted((e["a"], e["b"]))) == key),
            "min_gap_m": min((r["gap_m"] for r in tl), default=None),
            "time_of_min_gap_s": min(tl, key=lambda r: r["gap_m"])["t_s"] if tl else None,
            "attack_spans_gap_below_reactGapS_0p6_and_closing": spans,
            "timeline_near_samples_10hz": near[:4000],
            "timeline_note": "front = larger cumulative race distance; gap_m = cum distance difference; closing = back speed - front speed; ttc = gap/closing when closing > 0.05 m/s; gap_s = gap / front speed (10 Hz trace samples, MODELLED)",
        }
    # damage stacking: a contact episode that registers damage on more than one frame (the World's registerImpact has no cooldown)
    stack = {"episodes": len(eps), "episodes_with_damage_on_2plus_frames": 0, "max_damage_registrations_in_one_episode": 0,
             "contact_frames_total": len(contacts), "damage_registrations_total": len(dmg_inc)}
    for e in eps:
        n = sum(1 for d in dmg_inc if d["t_s"] >= e["start_s"] - 1e-9 and d["t_s"] <= e["end_s"] + 1e-9 and d["code"] in e["pair"])
        e["damage_registrations_in_episode"] = n
        stack["max_damage_registrations_in_one_episode"] = max(stack["max_damage_registrations_in_one_episode"], n)
        if n >= 2:
            stack["episodes_with_damage_on_2plus_frames"] += 1
    stack["confirmed_per_frame_stacking"] = stack["episodes_with_damage_on_2plus_frames"] > 0
    res = {"schema": "parc.w3-rootcause-events/1", "label": "MODELLED", "run": label, "run_dir": run_dir, "damage_stacking": stack,
           "validation_contacts_vs_race_json": validation,
           "retirements": [{"t_s": r["t_s"], "code": r["code"]} for r in retired],
           "cars": cars, "pairs": pair_out}
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, f"events_{label}.json")
    with open(path, "w") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    print(label, "->", path)
    return res


def prefix(outdir: str, run: str, orig: str, until_s: float) -> None:
    """Trace prefix check: the rerun's 10 Hz trace rows against the original run's rows, elapsed <= until_s, x, z, speed."""
    rd = os.path.join(HOME, "outputs", run, "traces")
    od = os.path.join(HOME, "outputs", orig, "traces")
    out = {"schema": "parc.w3-rootcause-prefix/1", "label": "MODELLED", "rerun": run, "original": orig, "until_s": until_s, "cars": {}}
    worst = 0.0
    for fn in sorted(os.listdir(od)):
        if not fn.endswith(".json") or not os.path.exists(os.path.join(rd, fn)):
            continue
        with open(os.path.join(od, fn)) as f:
            orig_rows = {round(r[TR_ELAPSED], 6): r for r in json.load(f) if r[TR_ELAPSED] <= until_s}
        with open(os.path.join(rd, fn)) as f:
            new_rows = [r for r in json.load(f) if r[TR_ELAPSED] <= until_s]
        mx = 0.0
        n = 0
        for r in new_rows:
            o = orig_rows.get(round(r[TR_ELAPSED], 6))
            if o is None:
                continue
            n += 1
            mx = max(mx, abs(r[TR_X] - o[TR_X]), abs(r[TR_Z] - o[TR_Z]), abs(r[TR_SPEED] - o[TR_SPEED]))
        out["cars"][fn[:-5]] = {"rows_compared": n, "rows_rerun": len(new_rows), "max_abs_diff_x_z_speed": mx}
        worst = max(worst, mx)
    out["worst_max_abs_diff"] = worst
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "prefix_check.json"), "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    print("prefix: worst max abs diff", worst, "cars", len(out["cars"]))


def contacts(outdir: str, run_dir: str, t0: float, t1: float, codes: list[str]) -> None:
    """Every contact and damage registration in [t0, t1] for the given codes (impact speed, lateral speeds, separation)."""
    ev = load_events(os.path.join(run_dir, "diag", "events.jsonl"))
    rows = [e for e in ev if e.get("kind") in ("contact", "damage", "mode", "damage_state", "retired") and t0 <= e.get("t_s", -1) <= t1
            and (e.get("kind") == "contact" and (e["a"] in codes or e["b"] in codes) or e.get("code") in codes)]
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "contacts_window.json"), "w") as f:
        json.dump({"schema": "parc.w3-rootcause-contacts/1", "label": "MODELLED", "run_dir": run_dir, "window_s": [t0, t1], "events": rows}, f, indent=1)
        f.write("\n")
    print("contacts/events in window:", len(rows))


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, outdir = argv[1], argv[2]
    if cmd == "task1":
        task1(outdir)
    elif cmd == "prefix":
        prefix(outdir, argv[3], argv[4], float(argv[5]))
    elif cmd == "contacts":
        contacts(outdir, os.path.join(HOME, "outputs", argv[3]), float(argv[4]), float(argv[5]), argv[6].split(","))
    elif cmd == "events":
        for label, run, cars, pairs in [
            ("w3C_A_s2_to4900", "w3rc_w3c_a_s2_u4900", ["HDJ", "ALN", "LCL", "STL", "SNZ", "NRR", "HMD"], [("STL", "SNZ"), ("NRR", "HMD")]),
        ]:
            d = os.path.join(HOME, "outputs", run)
            if os.path.exists(os.path.join(d, "diag", "events.jsonl")):
                task_events(outdir, d, label, cars, pairs)
            else:
                print("missing", d)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

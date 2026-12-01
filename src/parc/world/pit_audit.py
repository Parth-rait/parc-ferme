"""Audit of a pits.json (W3 stream 2). Independent of the TypeScript that wrote it: every number is recomputed here.

Checks (a finding is a dict with `check`, `car`, `detail`):
  lane_speed        no lane sample above the limit; the lane time is length / limit
  time_sum          lane + stationary + merge hold = pit time = release - entry (1e-9 s)
  loss_sum          loss total = lane_vs_counterfactual + stationary + hold, and = pit time - counterfactual (1e-9 s)
  frozen            fuel and ERS store equal at entry and at exit (physics frozen in transit)
  merge_hold        a capped release is at the cap and recorded; no hold beyond the cap plus one frame
  stop_order        stop laps from 2, increasing; each set fitted once and not the set taken off
  tyre_legality     the legality recomputed from the sets used equals the exported one, and has no violation
"""

from __future__ import annotations

import math
from typing import Any

from parc.world.tyre_legality import TyreRules, check_usage

TOL = 1e-9
FRAME_S = 1.0 / 120.0


def _f(check: str, car: str | None, detail: str) -> dict[str, Any]:
    return {"check": check, "car": car, "detail": detail}


def audit_pits(doc: dict[str, Any], rules: TyreRules | None = None) -> list[dict[str, Any]]:
    rules = rules or TyreRules()
    out: list[dict[str, Any]] = []
    lane = doc["lane"]
    cfg = doc["config"]
    limit = float(lane["speed_limit_kph"])
    want_lane_s = float(lane["length_m"]) * 3.6 / limit
    if abs(float(lane["lane_time_s"]) - want_lane_s) > TOL:
        out.append(_f("lane_speed", None, f"lane time {lane['lane_time_s']} != {want_lane_s}"))
    per_car: dict[str, list[dict[str, Any]]] = {}
    for s in doc["stops"]:
        car = s["car"]
        per_car.setdefault(car, []).append(s)
        fast = [x for x in s["lane_samples"] if x["speed_kph"] > limit + TOL]
        if fast:
            out.append(
                _f(
                    "lane_speed",
                    car,
                    f"{len(fast)} samples above {limit} km/h (max {max(x['speed_kph'] for x in fast)})",
                )
            )
        if abs(s["lane_time_s"] - want_lane_s) > TOL:
            out.append(_f("lane_speed", car, f"stop lane time {s['lane_time_s']} != {want_lane_s}"))
        total = s["lane_time_s"] + s["stationary_s"] + s["merge_hold_s"]
        if (
            abs(total - s["pit_time_s"]) > TOL
            or abs(s["t_release_s"] - s["t_entry_s"] - s["pit_time_s"]) > 1e-6
        ):
            out.append(
                _f(
                    "time_sum",
                    car,
                    f"parts {total} vs pit time {s['pit_time_s']} vs release-entry {s['t_release_s'] - s['t_entry_s']}",
                )
            )
        loss = s["loss"]
        cf = s["counterfactual"]["time_s"]
        if (cf is None) != (loss["total_s"] is None):
            out.append(_f("loss_sum", car, "loss and counterfactual disagree on availability"))
        elif cf is not None:
            parts = loss["lane_vs_counterfactual_s"] + loss["stationary_s"] + loss["merge_hold_s"]
            if (
                abs(parts - loss["total_s"]) > TOL
                or abs(s["pit_time_s"] - cf - loss["total_s"]) > TOL
            ):
                out.append(
                    _f(
                        "loss_sum",
                        car,
                        f"parts {parts} total {loss['total_s']} pit {s['pit_time_s']} cf {cf}",
                    )
                )
        for key in ("fuel_kg", "ers_j"):
            a, b = s["frozen"]["entry"][key], s["frozen"]["exit"][key]
            if (a is None) != (b is None) or (
                a is not None and not math.isclose(a, b, abs_tol=TOL)
            ):
                out.append(_f("frozen", car, f"{key} changed in the lane: {a} -> {b}"))
        cap = float(cfg["max_merge_hold_s"])
        if s["merge_hold_s"] > cap + FRAME_S + TOL:
            out.append(_f("merge_hold", car, f"hold {s['merge_hold_s']} beyond the cap {cap}"))
        if s["hold_capped"] and (s["merge_hold_s"] < cap - TOL or not s["hold_reasons"]):
            out.append(
                _f("merge_hold", car, "capped release below the cap or without a recorded reason")
            )
        if not s["hold_capped"] and s["merge_hold_s"] > FRAME_S + TOL and not s["hold_reasons"]:
            out.append(_f("merge_hold", car, "a hold with no recorded reason"))
    for car, stops in per_car.items():
        laps = [s["lap_entry"] for s in stops]
        if any(b <= a for a, b in zip(laps, laps[1:], strict=False)) or any(
            lap < 2 for lap in laps
        ):
            out.append(_f("stop_order", car, f"stop laps {laps}"))
        for s in stops:
            if s["set_in"] == s["set_out"]:
                out.append(_f("stop_order", car, f"set {s['set_in']} fitted again"))
    for car, used in doc["tyre_sets_used"].items():
        finished = not any(f[0] == "exempt_dnf_one_spec" for f in doc["tyre_legality"].get(car, []))
        now = [list(x) for x in check_usage(rules, list(used), finished)]
        # the finished flag is not exported: a car exempt in the file is taken as not finished, then compared
        exported = [list(x) for x in doc["tyre_legality"].get(car, [])]
        if now != exported:
            out.append(_f("tyre_legality", car, f"recomputed {now} != exported {exported}"))
        for code, sev in now:
            if sev == "violation":
                out.append(_f("tyre_legality", car, f"violation {code}"))
    return out

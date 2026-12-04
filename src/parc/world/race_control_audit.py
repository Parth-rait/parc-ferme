"""Independent audit of the race-control rows and traces of a World export with --race-events on (W3 stream 1).

Written without reading the TypeScript machine: it rebuilds the race mode from the ROW KINDS alone (never from the `detail`
text) and checks the exported rows and the traces against the FIA text the plan quotes:

* the chain is legal (VSC or SC only from green or as an escalation, restart only after the safety car entered the pit lane,
  one chequered flag, last);
* VSC: green 10 to 15 s after "VSC ENDING" (B5.12.4), the hold counted in leader laps;
* SC: "SAFETY CAR IN THIS LAP" only after the hold laps and never on the last lap (B5.13.8);
* no change of order on the track (cumulative distance) while a VSC, an SC or the restart window is in force (B5.12.2c,
  B5.13.2c);
* under the SC no car is closer than zero nose to tail (the car length is the manifest's), and the gaps are reported;
* VSC: no car reaches a sector end earlier than the minimum-time schedule (green reference sector time / VSC factor,
  cumulative, no recovery), measured from the traces with the reference times the manifest records.
A finding is reported, never adjusted away; a check the export cannot support is listed under `not_auditable`.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

MACHINE = "race_control_machine"
# kind -> (modes it may start from, mode after); None keeps the mode
_CHAIN: dict[str, tuple[set[str], str | None]] = {
    "vsc_deployed": ({"GREEN"}, "VSC"),
    "vsc_ending": ({"VSC"}, None),
    "vsc_green": ({"VSC"}, "GREEN"),
    "vsc_green_lights_off": ({"GREEN"}, None),
    "sc_deployed": ({"GREEN", "RESTART"}, "SC"),
    "event_escalated": ({"VSC"}, "SC"),
    "sc_in_this_lap": ({"SC"}, None),
    "sc_pit_entry": ({"SC"}, "RESTART"),
    "restart_green": ({"RESTART"}, "GREEN"),
    "chequered": ({"GREEN", "VSC", "SC", "RESTART"}, "CHEQUERED"),
    "event_ignored": ({"GREEN", "VSC", "SC", "RESTART"}, None),
}
DEFAULT_CAR_LENGTH_M = 5.0


@dataclass(frozen=True)
class RcFinding:
    code: str
    severity: str  # violation | info
    message: str
    at_s: float | None = None


@dataclass
class RcReport:
    findings: list[RcFinding] = field(default_factory=list)
    not_auditable: list[str] = field(default_factory=list)
    windows: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    def violations(self) -> list[RcFinding]:
        return [f for f in self.findings if f.severity == "violation"]

    def add(self, code: str, message: str, at_s: float | None = None, severity: str = "violation"):
        self.findings.append(RcFinding(code, severity, message, at_s))


def audit_race_control(
    params: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    traces: Iterable[Mapping[str, Any]],
    *,
    early_tolerance_s: float = 0.0,
    retired: Mapping[str, float] | None = None,
) -> RcReport:
    """`retired` maps a driver code to the time (s, the trace clock) the car left the race. From that time on the car is
    dropped from the overtake, gap and spread checks: a retired car stands still on the track and every car going past it
    under the SC is not an overtake (owner rule: a retired car is out of the race from then on). Default: none retired."""
    rep = RcReport()
    ev = params
    try:
        race_laps = int(ev["race_laps"])
        d = ev["defaults"]
        events = list(ev["events"])
        deployments = list(ev["deployments"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "race_control_params.json lacks the race_events fields the audit needs"
        ) from exc
    retired_at = {str(k): float(v) for k, v in (retired or {}).items()}
    if retired_at:
        rep.stats["retired_excluded"] = dict(sorted(retired_at.items()))
    car_len = float(ev.get("sc_tuning", {}).get("carLengthM", DEFAULT_CAR_LENGTH_M))
    pit_windows: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for w in ev.get("pit_lane_windows") or []:  # absent in older exports: then nothing is excluded
        pit_windows[str(w["driver"])].append((float(w["entry_t_s"]), float(w["release_t_s"])))
    sector_ends = [float(x) for x in ev["sector_ends_m"]]
    track_len = sector_ends[-1]

    mrows = sorted((r for r in rows if r.get("source") == MACHINE), key=lambda r: r["event_index"])
    mode = "GREEN"
    done = False
    windows: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for r in mrows:
        kind, t, lap = str(r["kind"]), float(r["elapsed_time_s"]), int(r["lap_number"])
        if done:
            rep.add("row_after_chequered", f"{kind} after the chequered flag", t)
            continue
        rule = _CHAIN.get(kind)
        if rule is None:
            rep.add("unknown_kind", f"unknown race-control kind {kind}", t)
            continue
        if mode not in rule[0]:
            rep.add("illegal_transition", f"{kind} while the race is in {mode}", t)
        # B5.13.2: the restart may follow only a safety car that has entered the pit lane
        if kind in ("vsc_deployed", "sc_deployed", "event_escalated"):
            kind_ev = "vsc" if kind == "vsc_deployed" else "sc"
            matches = [e for e in events if e.get("kind") == kind_ev]
            n_seen = sum(1 for w in windows if w["kind"] == kind_ev) + (
                1 if cur and cur["kind"] == kind_ev else 0
            )
            e = matches[n_seen] if n_seen < len(matches) else {}
            hold = int(e.get("holdLaps", d["vscHoldLaps"] if kind_ev == "vsc" else d["scHoldLaps"]))
            if kind == "event_escalated" and cur is not None:
                cur["end"] = t
                windows.append(cur)
            cur = {
                "kind": kind_ev,
                "start": t,
                "lap": lap,
                "hold": hold,
                "end": None,
                "flagged": False,
            }
        if kind == "vsc_ending" and cur is not None:
            # leader laps held: crossings between deploy and now
            if lap - cur["lap"] < cur["hold"]:
                rep.add(
                    "hold_too_short",
                    f"VSC ENDING after {lap - cur['lap']} lap(s), hold is {cur['hold']}",
                    t,
                )
            cur["ending"] = t
        if kind == "vsc_green" and cur is not None:
            delay = t - cur.get("ending", math.nan)
            if not (10.0 - 1e-6 <= delay <= 15.0 + 1e-6):
                rep.add(
                    "vsc_green_delay",
                    f"green {delay:.2f} s after VSC ENDING (B5.12.4: 10 to 15 s)",
                    t,
                )
            cur["end"] = t
            windows.append(cur)
            cur = None
        if kind == "sc_in_this_lap":
            if lap >= race_laps:
                rep.add("sc_in_on_last_lap", "SAFETY CAR IN THIS LAP on the last lap (B5.13.8)", t)
            if cur is not None and lap - cur["lap"] < cur["hold"]:
                rep.add(
                    "hold_too_short",
                    f"SC in this lap after {lap - cur['lap']} lap(s), hold is {cur['hold']}",
                    t,
                )
        if kind == "restart_green" and cur is not None:
            cur["end"] = t
            windows.append(cur)
            cur = None
        if kind == "chequered":
            done = True
            if cur is not None:
                cur["end"] = t
                windows.append(cur)
                cur = None
        if rule[1] is not None:
            mode = rule[1]
    if cur is not None:
        cur["end"] = None
        windows.append(cur)
    if not done and mrows:
        rep.add("no_chequered", "the log has no chequered flag", None)
    rep.windows = windows
    rep.stats["modes_seen"] = sorted({w["kind"] for w in windows})

    # ---- traces
    by_sample: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
    by_driver: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for tr in traces:
        by_sample[int(tr["sample_index"])].append(tr)
        by_driver[str(tr["driver_id"])].append(tr)
    if not by_sample:
        rep.not_auditable.append("no trace rows: overtaking, gap and sector-time checks not run")
        return rep
    for rows_d in by_driver.values():
        rows_d.sort(key=lambda r: r["sample_index"])
    for w in windows:
        end = w["end"] if w["end"] is not None else math.inf
        prev: dict[str, float] | None = None
        swaps = 0
        for si in sorted(by_sample):
            t = float(by_sample[si][0]["elapsed_time_s"])
            # a car in the pit lane is frozen in the trace and its distance jumps at the exit: it is not on the track
            # a retired car is out of the race from its retirement time: stationary on the track, it is passed, not overtaken
            group = [
                g
                for g in by_sample[si]
                if not _in_pit(pit_windows, str(g["driver_id"]), t)
                and t < retired_at.get(str(g["driver_id"]), math.inf)
            ]
            if not group:
                continue
            if not (w["start"] < t <= end):
                prev = None
                continue
            cur_d = {str(g["driver_id"]): float(g["cumulative_distance_m"]) for g in group}
            if prev is not None:
                ids = [i for i in cur_d if i in prev]
                for a in ids:
                    for b in ids:
                        if a < b and (prev[a] - prev[b]) * (cur_d[a] - cur_d[b]) < 0:
                            swaps += 1
                            rep.add(
                                "overtake_in_window",
                                f"{a} and {b} changed order under {w['kind']}",
                                t,
                            )
            prev = cur_d
            if w["kind"] == "sc":
                order = sorted(cur_d.values(), reverse=True)
                for hi, lo in zip(order, order[1:], strict=False):
                    gap = hi - lo - car_len
                    w["min_gap_m"] = min(w.get("min_gap_m", math.inf), gap)
                    if gap < 0:
                        rep.add(
                            "negative_gap_under_sc", f"nose-to-tail gap {gap:.2f} m under the SC", t
                        )
                w["end_spread_m"] = order[0] - order[-1]
        w["order_swaps"] = swaps
    _vsc_sector_check(
        rep,
        windows,
        deployments,
        d,
        by_driver,
        sector_ends,
        track_len,
        early_tolerance_s,
        pit_windows,
    )
    return rep


def _cross_time(rows: list[Mapping[str, Any]], target: float) -> float | None:
    """Time the cumulative distance first reaches `target` (linear between samples)."""
    for a, b in zip(rows, rows[1:], strict=False):
        da, db = float(a["cumulative_distance_m"]), float(b["cumulative_distance_m"])
        if da < target <= db:
            ta, tb = float(a["elapsed_time_s"]), float(b["elapsed_time_s"])
            return ta + (tb - ta) * (target - da) / (db - da)
    return None


def _in_pit(pit_windows, driver: str, t: float) -> bool:
    return any(a <= t <= b for a, b in pit_windows.get(driver, ()))


def _vsc_sector_check(
    rep, windows, deployments, d, by_driver, sector_ends, track_len, tol, pit_windows=None
):
    pit_windows = pit_windows or {}
    skipped: list[str] = []
    vsc_deps = [x for x in deployments if x.get("kind") == "vsc"]
    vsc_wins = [w for w in windows if w["kind"] == "vsc"]
    if len(vsc_deps) != len(vsc_wins):
        if vsc_wins:
            rep.not_auditable.append(
                "VSC sector check: manifest deployments do not match the VSC windows"
            )
        return
    factor = float(d["vscSpeedFactor"])
    n_checked = 0
    worst = math.inf
    for w, dep in zip(vsc_wins, vsc_deps, strict=True):
        ref = [float(x) / 1.0 for x in dep["referenceSectorTimesS"]]
        minimum = [x / factor for x in ref]
        end = w["end"] if w["end"] is not None else math.inf
        for driver, rows_d in by_driver.items():
            t0 = next((r for r in rows_d if float(r["elapsed_time_s"]) >= w["start"]), None)
            if t0 is None:
                continue
            dist0 = float(t0["cumulative_distance_m"])
            time0 = float(t0["elapsed_time_s"])
            lap = math.floor(dist0 / track_len)
            pos = dist0 - lap * track_len
            k = next(i for i, e in enumerate(sector_ends) if pos < e)
            start_k = 0.0 if k == 0 else sector_ends[k - 1]
            deadline = time0 + (sector_ends[k] - pos) / (sector_ends[k] - start_k) * minimum[k]
            target = lap * track_len + sector_ends[k]
            prev_t = time0
            while True:
                t_arr = _cross_time(rows_d, target)
                if t_arr is None or t_arr > end:
                    break
                delta = t_arr - deadline
                # a sector the car spent partly in the pit lane holds the exit jump: its time is not a driven time
                in_pit = any(a < t_arr and b > prev_t for a, b in pit_windows.get(driver, ()))
                prev_t = t_arr
                if in_pit:
                    skipped.append(f"{driver} sector end {k + 1} at {t_arr:.1f} s")
                else:
                    n_checked += 1
                    worst = min(worst, delta)
                if not in_pit and delta < -tol - 1e-9:
                    rep.add(
                        "vsc_sector_too_fast",
                        f"{driver} reached sector end {k + 1} {-delta:.3f} s before its minimum-time schedule",
                        t_arr,
                    )
                k = (k + 1) % len(sector_ends)
                if k == 0:
                    lap += 1
                start_k = 0.0 if k == 0 else sector_ends[k - 1]
                deadline += minimum[k]
                target = lap * track_len + sector_ends[k]
    rep.stats["vsc_sector_ends_checked"] = n_checked
    rep.stats["vsc_sector_ends_skipped_pit"] = skipped
    rep.stats["vsc_worst_delta_s"] = None if worst is math.inf else worst

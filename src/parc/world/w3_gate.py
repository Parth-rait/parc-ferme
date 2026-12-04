"""The W3 exit-gate verdict (W3 plan section 5): every audit on one export directory, one JSON verdict.

The gate reads an export written by `race-export.ts` (JSON tables, manifest, race_control_params.json, the pits document)
and runs: the race distance derived from the 305 km floor, 12 unique drivers from the grid to the flag, the W2 rules audit,
the energy reconcile, the race-control audit, the pit audit, the tyre legality of every car and the race stability
(retirements and pace drift against config/world/race_stability.yaml). A check that cannot run is
`not_run` and fails the gate: nothing is assumed. Nothing here edits an export."""

from __future__ import annotations

import json
import math
import tempfile
from collections import defaultdict
from collections.abc import Callable, Collection
from pathlib import Path
from statistics import median
from typing import Any

import yaml

from parc.world import energy_reconcile as ER
from parc.world import export_parquet as P
from parc.world import race_control_audit as RCA
from parc.world import race_control_config as RC
from parc.world import rules_audit as RA
from parc.world.pit_audit import audit_pits
from parc.world.tyre_legality import TyreRules, check_usage

SCHEMA = "parc.w3-gate/1"
PITS_SCHEMA = "parc.pits/0"
STABILITY_PATH = Path(__file__).resolve().parents[3] / "config" / "world" / "race_stability.yaml"


MAX_LISTED = 20


def _listed(items: Any) -> list[dict[str, Any]]:
    """The first findings as plain dicts (code, at_s, message, ...), so a verdict explains itself."""
    out = []
    for f in list(items)[:MAX_LISTED]:
        out.append(dict(vars(f)) if hasattr(f, "__dict__") else dict(f))
    return out


def _check(cid: str, fn: Callable[[], tuple[bool, str, dict[str, Any]]]) -> dict[str, Any]:
    try:
        ok, detail, data = fn()
        return {"id": cid, "status": "pass" if ok else "fail", "detail": detail, "data": data}
    except FileNotFoundError as exc:
        return {"id": cid, "status": "not_run", "detail": f"missing input: {exc}", "data": {}}
    except Exception as exc:  # a crash is a failed gate, not a pass
        return {"id": cid, "status": "error", "detail": f"{type(exc).__name__}: {exc}", "data": {}}


def _read(src: Path, name: str) -> Any:
    return json.loads((src / name).read_text(encoding="utf-8"))


def find_pits_document(src: Path) -> dict[str, Any]:
    """The pits document is the top-level JSON file whose schema is parc.pits/0."""
    for p in sorted(src.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("schema") == PITS_SCHEMA:
            return d
    raise FileNotFoundError("no top-level JSON file with schema parc.pits/0 in the export")


def check_distance(manifest: dict[str, Any], floor_km: float) -> tuple[bool, str, dict[str, Any]]:
    inp = manifest["replay"]["inputs"]
    want = RC.race_laps(floor_km, float(inp["track_length_m"]))
    got = int(inp["laps"])
    return (
        got == want,
        f"the run has {got} laps; {floor_km:g} km over {inp['track_length_m']} m gives {want}",
        {"laps": got, "derived": want},
    )


def classify_drivers(src: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """finished | DNF | DNS for every grid driver (owner rule: a retired car is out of the race from then on).

    DNS: never started, i.e. the car is not in race.json's car list (when race.json lists cars). DNF: any car that started and
    retired, including one that retired on lap 1 with no lap completed (laps_completed 0). That lap-1 case was once
    classified DNS; the change is from the W3 root-cause round, 2026-12-03. The reason is `stuck_car` when stuck_cars.json lists the car (the exporter's safety
    net retired it), `damage` when the World's own log holds a retirement message for it, else `other`. A car that is neither
    retired nor on the full distance is `unclassified`. With no race.json car list, a car with no completed lap is DNS."""
    laps_n = int(manifest["replay"]["inputs"]["laps"])
    grid = _read(src, "grid.json")
    laps = _read(src, "laps.json")
    by_car: dict[str, set[int]] = defaultdict(set)
    for r in laps:
        by_car[r["driver_id"]].add(int(r["lap_number"]))
    # the flag: the leader's crossing of lap N; a car that crosses the line after it finishes, however many laps down
    crossings = _read(src, "intervals.json")
    last_cross: dict[str, float] = {}
    for r in crossings:
        last_cross[r["driver_id"]] = max(
            last_cross.get(r["driver_id"], -1.0), float(r["elapsed_time_s"])
        )
    at_n = [float(r["elapsed_time_s"]) for r in crossings if int(r["lap_number"]) == laps_n]
    flag_s = min(at_n) if at_n else None
    try:
        race = _read(src, "race.json")
    except FileNotFoundError:
        race = {"cars": [], "race_control": []}
    retired = {c["code"] for c in race.get("cars", []) if c.get("retired")}
    started = {c["code"] for c in race.get("cars", [])}
    try:
        stuck = {f["driver_id"]: f for f in _read(src, "stuck_cars.json")["findings"]}
    except FileNotFoundError:
        stuck = {}
    world_log = [
        m for m in race.get("race_control", []) if "retire" in str(m.get("kind", "")).lower()
    ]
    out = []
    for g in sorted(grid, key=lambda x: x["grid_position"]):
        d = g["driver_id"]
        done = len(by_car.get(d, ()))
        row: dict[str, Any] = {
            "driver_id": d,
            "grid_position": g["grid_position"],
            "laps_completed": done,
        }
        if d in retired or d in stuck:
            reason = "stuck_car" if d in stuck else "other"
            when = stuck[d]["t_s"] if d in stuck else None
            if d not in stuck:
                for m in world_log:
                    if d in str(m.get("text", "")) or d in str(m.get("detail", "")):
                        reason, when = "damage", m.get("at_s")
                        break
            # started (it is in race.json) and retired: DNF, even with no lap completed (a lap-1 retirement)
            never_started = bool(race.get("cars")) and d not in started
            row |= {
                "status": "DNS" if never_started else "DNF",
                "retire_time_s": when,
                "reason": reason,
            }
        elif (race.get("cars") and d not in started) or done == 0:
            row |= {"status": "DNS", "retire_time_s": None, "reason": "other"}
        elif flag_s is not None and last_cross.get(d, -1.0) >= flag_s - 1e-9:
            row |= {
                "status": "finished",
                "retire_time_s": None,
                "reason": None,
                "laps_down": laps_n - done,
            }
        else:
            row |= {"status": "unclassified", "retire_time_s": None, "reason": None}
        out.append(row)
    return out


def summarise(classification: list[dict[str, Any]]) -> str:
    n = {
        k: sum(c["status"] == k for c in classification)
        for k in ("finished", "DNF", "DNS", "unclassified")
    }
    text = f"{n['finished']} finished, {n['DNF']} DNF, {n['DNS']} DNS"
    return text + (f", {n['unclassified']} unclassified" if n["unclassified"] else "")


def check_drivers(
    src: Path, manifest: dict[str, Any], cars: int
) -> tuple[bool, str, dict[str, Any]]:
    laps_n = int(manifest["replay"]["inputs"]["laps"])
    drivers = list(manifest["replay"]["drivers"])
    grid = _read(src, "grid.json")
    classification = classify_drivers(src, manifest)
    problems = []
    if len(set(drivers)) != cars or len(drivers) != len(set(drivers)):
        problems.append(f"{len(set(drivers))} unique drivers, expected {cars}")
    if sorted(g["grid_position"] for g in grid) != list(range(1, cars + 1)):
        problems.append("grid positions are not 1..N once each")
    if {g["driver_id"] for g in grid} != set(drivers):
        problems.append("grid drivers differ from the manifest drivers")
    bad = [c["driver_id"] for c in classification if c["status"] == "unclassified"]
    if bad:
        problems.append(f"drivers neither finished nor retired: {bad}")
    laps_by = defaultdict(set)
    for r in _read(src, "laps.json"):
        laps_by[r["driver_id"]].add(int(r["lap_number"]))
    gaps = [
        c["driver_id"]
        for c in classification
        if c["status"] == "finished"
        and laps_by[c["driver_id"]] != set(range(1, c["laps_completed"] + 1))
    ]
    if gaps:
        problems.append(f"finished drivers with gaps in their laps: {gaps}")
    if not any(c["status"] == "finished" and c["laps_completed"] == laps_n for c in classification):
        problems.append("no driver completed the full distance")
    if not manifest["replay"].get("finished"):
        problems.append("the run did not finish")
    summary = summarise(classification)
    return (
        not problems,
        "; ".join(problems) or f"{cars} unique drivers classified: {summary}",
        {"drivers": drivers, "classification": classification, "summary": summary},
    )


def load_stability(path: Path | None = None) -> dict[str, Any]:
    """The race_stability thresholds. A missing, unlabelled or unusable entry is an error (nothing is assumed silently)."""
    source = Path(path) if path is not None else STABILITY_PATH
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    try:
        for node in (raw, raw["max_retirements"], raw["pace_drift"]["max_pct"]):
            if not str(node.get("status", "")).strip():
                raise ValueError("a status line is required")
        mx = raw["max_retirements"]["value"]
        pct = raw["pace_drift"]["max_pct"]["value"]
        lo, hi = raw["pace_drift"]["baseline_laps"]
        if type(mx) is not int or mx < 0:
            raise ValueError("max_retirements.value must be a non-negative integer")
        if type(pct) not in (int, float) or not math.isfinite(pct) or pct <= 0:
            raise ValueError("pace_drift.max_pct.value must be a positive finite number")
        if not (type(lo) is int and type(hi) is int and 2 <= lo <= hi):
            raise ValueError(
                "pace_drift.baseline_laps must be [first, last] with 2 <= first <= last"
            )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"{source}: unusable entry ({type(exc).__name__}: {exc})") from exc
    except ValueError as exc:
        raise ValueError(f"{source}: {exc}") from exc
    return {"max_retirements": mx, "max_pct": float(pct), "baseline": (lo, hi), "raw": raw}


def check_race_stability(
    src: Path, manifest: dict[str, Any], settings: dict[str, Any] | None = None
) -> tuple[bool, str, dict[str, Any]]:
    """The race must hold together: few retirements, and every running car keeps its own pace.

    Retirements: DNF + DNS from `classify_drivers` against the declared maximum. Pace: for each car that did not retire,
    the median of its green-flag laps (lap 1, pit-in/out laps, laps not under a green track state and laps ending after
    the car's retirement time are left out) against the median of the same kind of laps 2-4; a drift beyond max_pct
    either way fails. A running car with no usable baseline or no green laps cannot be judged and fails too.
    Contacts ("Causing a collision" penalties in race.json) are reported, not judged."""
    cfg = settings or load_stability()
    lo, hi = cfg["baseline"]
    classification = classify_drivers(src, manifest)
    n = len(classification)
    out = [c["driver_id"] for c in classification if c["status"] in ("DNF", "DNS")]
    gone = set(out)
    retired_at = retirement_times(src)
    by_car: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _read(src, "laps.json"):
        by_car[r["driver_id"]].append(r)
    drift: dict[str, float] = {}
    unjudged: list[str] = []
    for c in classification:
        d = c["driver_id"]
        if d in gone:
            continue
        cut = retired_at.get(d, math.inf)
        usable = [
            r
            for r in by_car.get(d, ())
            if int(r["lap_number"]) >= 2
            and r.get("track_state") == "green"
            and not r.get("pit_in")
            and not r.get("pit_out")
            and float(r.get("lap_end_elapsed_s", 0.0)) <= cut
        ]
        base = [float(r["lap_time_s"]) for r in usable if lo <= int(r["lap_number"]) <= hi]
        if not base or not usable:
            unjudged.append(d)
            continue
        drift[d] = 100.0 * (median(float(r["lap_time_s"]) for r in usable) / median(base) - 1.0)
    drifters = {d: v for d, v in drift.items() if abs(v) > cfg["max_pct"]}
    try:
        rc = _read(src, "race.json").get("race_control", [])
    except FileNotFoundError:
        rc = []
    contacts = sum(
        m.get("kind") == "penalty" and str(m.get("detail", "")).startswith("Causing a collision")
        for m in rc
    )
    problems = []
    if len(out) > cfg["max_retirements"]:
        problems.append(f"{len(out)} of {n} retired (max {cfg['max_retirements']})")
    if drifters:
        worst = sorted(drifters.items(), key=lambda kv: -abs(kv[1]))
        problems.append(
            "pace drift: "
            + ", ".join(f"{d} {v:+.0f}%" for d, v in worst)
            + f" (max {cfg['max_pct']:g}%)"
        )
    if unjudged:
        problems.append(f"no green baseline to judge pace: {', '.join(unjudged)}")
    detail = (
        "; ".join(problems)
        or f"{len(out)} of {n} retired (max {cfg['max_retirements']}); pace within {cfg['max_pct']:g}%"
    )
    detail += f"; {contacts} collision penalties (reported only)"
    data = {
        "retired": out,
        "max_retirements": cfg["max_retirements"],
        "pace_drift_pct": {d: round(v, 2) for d, v in sorted(drift.items())},
        "max_pace_drift_pct": cfg["max_pct"],
        "pace_unjudged": unjudged,
        "collision_penalties": contacts,
        "threshold_status": "ASSUMED (config/world/race_stability.yaml)",
    }
    return (not problems, detail, data)


def retirement_times(src: Path) -> dict[str, float]:
    """driver code -> time (s) the car left the race: the World's `retired` log (race.json race_control, kind "retired",
    the code is the first word of `text`, time `at_s`) and stuck_cars.json findings (`t_s`), the earlier of the two. The
    times are on the same clock as the trace `elapsed_time_s` (the World log is written in race seconds)."""
    out: dict[str, float] = {}

    def note(code: Any, t: Any) -> None:
        if code and t is not None:
            out[str(code)] = min(float(t), out.get(str(code), math.inf))

    try:
        race = _read(src, "race.json")
    except FileNotFoundError:
        race = {}
    for m in race.get("race_control", []):
        words = str(m.get("text", "")).split()
        if m.get("kind") == "retired" and words:
            note(words[0], m.get("at_s"))
    try:
        findings = _read(src, "stuck_cars.json")["findings"]
    except FileNotFoundError:
        findings = []
    for f in findings:
        note(f.get("driver_id"), f.get("t_s"))
    return out


def check_legality(
    doc: dict[str, Any], cars: list[str], non_finishers: Collection[str] = ()
) -> tuple[bool, str, dict[str, Any]]:
    """Tyre-set legality. `non_finishers` (DNF or DNS cars) are checked with finished=False, so the two-specification rule
    (B6.3.6) is reported as info for them, not as a violation. ASSUMED: the rule text says only that each driver must use at
    least two specifications during the Race and has no retirement clause; a car that retired before its planned stop
    cannot meet it, so the rule is not applied to non-finishers."""
    used = doc["tyre_sets_used"]
    problems = []
    exempt: list[str] = []
    for c in cars:
        if c not in used:
            problems.append(f"{c}: no tyre history")
            continue
        for code, sev in check_usage(TyreRules(), list(used[c]), c not in non_finishers):
            if sev == "violation":
                problems.append(f"{c}: {code}")
            elif code == "exempt_dnf_one_spec":
                exempt.append(c)
    detail = "; ".join(problems) or "every car's sets are legal"
    if exempt:
        detail += f"; B6.3.6 not applied to non-finishers (ASSUMED): {', '.join(exempt)}"
    data = {"cars": len(used), "exempt_dnf_one_spec": exempt, "exemption_basis": "ASSUMED"}
    return (not problems, detail, data)


def _windows(rows: list[dict[str, Any]]) -> list[tuple[str, float, float]]:
    """(kind, start, end) of every VSC and SC window, from the machine row kinds only."""
    out: list[tuple[str, float, float]] = []
    cur: tuple[str, float] | None = None
    for r in sorted(
        (x for x in rows if x.get("source") == RCA.MACHINE), key=lambda x: x["event_index"]
    ):
        k, t = r["kind"], float(r["elapsed_time_s"])
        if k in ("vsc_deployed", "sc_deployed", "event_escalated"):
            if cur and k == "event_escalated":
                out.append((cur[0], cur[1], t))
            cur = ("vsc" if k == "vsc_deployed" else "sc", t)
        elif k in ("vsc_green", "restart_green", "chequered") and cur:
            out.append((cur[0], cur[1], t))
            cur = None
    return out


def check_stops_under_neutralisation(
    doc: dict[str, Any], rows: list[dict[str, Any]]
) -> tuple[bool, str, dict[str, Any]]:
    """At least one stop entered under a VSC or SC, and the neutralised stops lost less time than the green ones on average."""
    wins = _windows(rows)
    neutral: list[float] = []
    green: list[float] = []
    for s in doc["stops"]:
        loss = s["loss"]["total_s"]
        if loss is None:
            continue
        t = float(s["t_entry_s"])
        (neutral if any(a <= t < b for _, a, b in wins) else green).append(float(loss))
    mean = lambda x: sum(x) / len(x)  # noqa: E731
    data = {"neutralised_stops": len(neutral), "green_stops": len(green)}
    if not neutral or not green:
        return False, f"need stops in both kinds of lap, got {data}", data
    data |= {"mean_loss_neutralised_s": mean(neutral), "mean_loss_green_s": mean(green)}
    ok = mean(neutral) < mean(green)
    return (
        ok,
        f"mean loss {mean(neutral):.2f} s under VSC/SC ({len(neutral)} stops) against {mean(green):.2f} s green ({len(green)} stops)",
        data,
    )


def run_gate(
    export_dir: Path, *, cars: int = 12, floor_km: float | None = None, work_dir: Path | None = None
) -> dict[str, Any]:
    src = Path(export_dir)
    floor = (
        floor_km if floor_km is not None else float(RC.load_defaults()["race_distance_floor_km"])
    )
    manifest = _read(src, "manifest.json")
    checks = [_check("race_distance", lambda: check_distance(manifest, floor))]
    checks.append(
        _check("twelve_drivers_start_to_finish", lambda: check_drivers(src, manifest, cars))
    )
    caveats: list[str] = []
    traces: list[Any] | None = None
    converted = None
    try:
        dst = (work_dir or Path(tempfile.mkdtemp(prefix="w3gate-"))) / "pq"
        P.convert_json_export(src, dst)
        converted = P.read_parquet_export(dst)
        traces = list(converted.tables["traces"])
    except Exception as exc:
        checks.append(
            {
                "id": "convert_export",
                "status": "error",
                "detail": f"{type(exc).__name__}: {exc}",
                "data": {},
            }
        )

    def rules() -> tuple[bool, str, dict[str, Any]]:
        rep = RA.audit_rules(converted.manifest, traces, RA.load_settings())  # type: ignore[union-attr]
        caveats.extend(rep.not_auditable)
        n = rep.overshoot_counts()
        return (
            not rep.violations(),
            f"{len(rep.violations())} violations; DC power overshoots {n}",
            {"overshoots": n, "violations": _listed(rep.violations())},
        )

    def energy() -> tuple[bool, str, dict[str, Any]]:
        rep = ER.reconcile_energy(converted.manifest, traces, ER.load_settings())  # type: ignore[union-attr]
        return (
            not rep.findings,
            f"{len(rep.findings)} findings; maxima {rep.maxima()}",
            {"maxima": rep.maxima(), "violations": _listed(rep.findings)},
        )

    def control() -> tuple[bool, str, dict[str, Any]]:
        params = _read(src, "race_control_params.json")
        rows = _read(src, "race_control.json")
        rep = RCA.audit_race_control(
            params,
            rows,
            traces,  # type: ignore[arg-type]
            retired=retirement_times(src),
        )
        caveats.extend(rep.not_auditable)
        kinds = {r["kind"] for r in rows if r.get("source") == RCA.MACHINE}
        ran = {"vsc_deployed", "sc_deployed"} <= kinds
        return (
            not rep.violations() and ran,
            f"{len(rep.violations())} violations; windows {[w['kind'] for w in rep.windows]}"
            + ("" if ran else "; the run holds no VSC and SC"),
            {"stats": rep.stats, "violations": _listed(rep.violations())},
        )

    def pits() -> tuple[bool, str, dict[str, Any]]:
        doc = find_pits_document(src)
        found = audit_pits(doc)
        return (
            not found,
            f"{len(found)} findings {found[:3]}",
            {"stops": len(doc["stops"]), "violations": found[:MAX_LISTED]},
        )

    def neutral_stops() -> tuple[bool, str, dict[str, Any]]:
        return check_stops_under_neutralisation(
            find_pits_document(src), _read(src, "race_control.json")
        )

    def legality() -> tuple[bool, str, dict[str, Any]]:
        try:
            out = {
                c["driver_id"]
                for c in classify_drivers(src, manifest)
                if c["status"] in ("DNF", "DNS")
            }
        except FileNotFoundError:  # no classification possible: stay strict, no exemption
            out = set()
        return check_legality(
            find_pits_document(src), list(manifest["replay"]["drivers"]), non_finishers=out
        )

    if converted is not None:
        checks.append(_check("rules_audit_w2", rules))
        checks.append(_check("energy_reconcile", energy))
        checks.append(_check("race_control_audit", control))
    checks.append(_check("pit_audit", pits))
    checks.append(_check("pit_loss_under_neutralisation", neutral_stops))
    checks.append(_check("tyre_legality", legality))
    checks.append(_check("race_stability", lambda: check_race_stability(src, manifest)))
    ok = all(c["status"] == "pass" for c in checks)
    return {
        "schema": SCHEMA,
        "export_dir": str(src),
        "verdict": "PASS" if ok else "FAIL",
        "expected": {"cars": cars, "floor_km": floor},
        "checks": checks,
        "not_auditable_at_this_trace_rate": sorted(set(caveats)),
        "origin": "MODELLED: a World run; the audits judge the World against the rules text, not real cars",
    }

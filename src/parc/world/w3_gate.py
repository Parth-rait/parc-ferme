"""The W3 exit-gate verdict (W3 plan section 5): every audit on one export directory, one JSON verdict.

The gate reads an export written by `race-export.ts` (JSON tables, manifest, race_control_params.json, the pits document)
and runs: the race distance derived from the 305 km floor, 12 unique drivers from the grid to the flag, the W2 rules audit,
the energy reconcile, the race-control audit, the pit audit and the tyre legality of every car. A check that cannot run is
`not_run` and fails the gate: nothing is assumed. Nothing here edits an export."""

from __future__ import annotations

import json
import tempfile
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from parc.world import energy_reconcile as ER
from parc.world import export_parquet as P
from parc.world import race_control_audit as RCA
from parc.world import race_control_config as RC
from parc.world import rules_audit as RA
from parc.world.pit_audit import audit_pits
from parc.world.tyre_legality import TyreRules, check_usage

SCHEMA = "parc.w3-gate/1"
PITS_SCHEMA = "parc.pits/0"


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


def check_drivers(
    src: Path, manifest: dict[str, Any], cars: int
) -> tuple[bool, str, dict[str, Any]]:
    laps_n = int(manifest["replay"]["inputs"]["laps"])
    drivers = list(manifest["replay"]["drivers"])
    grid = _read(src, "grid.json")
    laps = _read(src, "laps.json")
    inter = _read(src, "intervals.json")
    by_car: dict[str, set[int]] = defaultdict(set)
    for r in laps:
        by_car[r["driver_id"]].add(int(r["lap_number"]))
    problems = []
    if len(set(drivers)) != cars or len(drivers) != len(set(drivers)):
        problems.append(f"{len(set(drivers))} unique drivers, expected {cars}")
    if sorted(g["grid_position"] for g in grid) != list(range(1, cars + 1)):
        problems.append("grid positions are not 1..N once each")
    if {g["driver_id"] for g in grid} != set(drivers):
        problems.append("grid drivers differ from the manifest drivers")
    short = {
        d: len(by_car.get(d, ()))
        for d in drivers
        if by_car.get(d, set()) != set(range(1, laps_n + 1))
    }
    if short:
        problems.append(f"drivers without laps 1..{laps_n}: {short}")
    final = {r["driver_id"] for r in inter if int(r["lap_number"]) == laps_n}
    if final != set(drivers):
        problems.append(f"drivers missing from the final-lap order: {sorted(set(drivers) - final)}")
    if not manifest["replay"].get("finished"):
        problems.append("the run did not finish")
    return (
        not problems,
        "; ".join(problems) or f"{cars} unique drivers from the grid to the flag",
        {"drivers": drivers},
    )


def check_legality(doc: dict[str, Any], cars: list[str]) -> tuple[bool, str, dict[str, Any]]:
    used = doc["tyre_sets_used"]
    problems = []
    for c in cars:
        if c not in used:
            problems.append(f"{c}: no tyre history")
            continue
        for code, sev in check_usage(TyreRules(), list(used[c]), True):
            if sev == "violation":
                problems.append(f"{c}: {code}")
    return (not problems, "; ".join(problems) or "every car's sets are legal", {"cars": len(used)})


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
        rep = RCA.audit_race_control(params, rows, traces)  # type: ignore[arg-type]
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
        return check_legality(find_pits_document(src), list(manifest["replay"]["drivers"]))

    if converted is not None:
        checks.append(_check("rules_audit_w2", rules))
        checks.append(_check("energy_reconcile", energy))
        checks.append(_check("race_control_audit", control))
    checks.append(_check("pit_audit", pits))
    checks.append(_check("pit_loss_under_neutralisation", neutral_stops))
    checks.append(_check("tyre_legality", legality))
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

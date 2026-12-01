"""Reading the 2026 rules bundle as rules (W2 T2). Logic behind RuleSet.from_bundle.

The bundle (config/rules/2026/fia-2026-rules-bundle.yaml) holds one entry per rule with a status. A strict
read refuses any needed value that is OPEN and names the rule ids. With allow_open the FIA text candidate
kept in an OPEN entry's notes is used instead and the result is marked not rule-correct. An ASSUMED value
(for example an event file's) is used but also makes the result not rule-correct.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from parc.lab.rules import (
    BundleDryTyreRules,
    BundleRuleSet,
    EnergyRules,
    ERSCurve,
    FuelFlowRules,
    OpenRuleError,
)

CANDIDATE_PREFIX = "FIA text candidate, not used while OPEN: "
RACE_SCOPES = ("all", "race")
USED_OK = ("SOURCED", "SOURCED_UNVERIFIED")


def _day(value: Any) -> date | None:
    if value is None:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def load_bundle_entries(path: str | Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path}: a rules bundle is a YAML list of entries")
    return data


def _load_event(event: str | None, events_dir: Path) -> dict[str, Any] | None:
    if event is None:
        return None
    path = Path(events_dir) / f"{event}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"event file {path} does not exist")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if doc.get("event_id") != event:
        raise ValueError(f"{path}: event_id {doc.get('event_id')!r} is not {event!r}")
    return doc


def _in_force(entry: dict[str, Any], on: date) -> bool:
    start, end = _day(entry.get("effective_from")), _day(entry.get("effective_to"))
    return (
        entry.get("scope", "all") in RACE_SCOPES
        and (start is None or start <= on)
        and (end is None or on < end)
    )


class _Resolved:
    """The entries in force on a date, event overrides replacing bundle entries of the same rule id."""

    def __init__(
        self, entries: Iterable[dict[str, Any]], on: date, event_doc: dict[str, Any] | None
    ):
        self.on = on
        self.by_id: dict[str, list[dict[str, Any]]] = {}
        for e in entries:
            if _in_force(e, on):
                self.by_id.setdefault(e["rule_id"], []).append(e)
        self.known = {e["rule_id"] for e in entries}
        self.event_doc = event_doc
        if event_doc:
            overrides: dict[str, list[dict[str, Any]]] = {}
            for e in event_doc.get("entries") or []:
                if _in_force(e, on):
                    overrides.setdefault(e["rule_id"], []).append(e)
            self.by_id.update(overrides)

    def find(self, rule_id: str) -> dict[str, Any] | None:
        """The one entry in force for a rule id, or None if there is none (never an OPEN refusal)."""
        found = self.by_id.get(rule_id, [])
        if len(found) > 1:
            raise ValueError(
                f"rule {rule_id}: {len(found)} entries in force on {self.on.isoformat()}"
            )
        return found[0] if found else None

    def get(self, rule_id: str) -> dict[str, Any]:
        found = self.by_id.get(rule_id, [])
        if not found:
            raise OpenRuleError(
                [rule_id], f"no entry in force on {self.on.isoformat()} for rule {rule_id}"
            )
        if len(found) > 1:
            raise ValueError(
                f"rule {rule_id}: {len(found)} entries in force on {self.on.isoformat()}"
            )
        return found[0]


def _candidate(entry: dict[str, Any]) -> dict[str, Any] | None:
    for note in entry.get("notes") or []:
        if isinstance(note, str) and note.startswith(CANDIDATE_PREFIX):
            items = json.loads(note[len(CANDIDATE_PREFIX) :])
            return {c["name"]: {k: v for k, v in c.items() if k != "name"} for c in items}
    return None


class _Reader:
    def __init__(self, resolved: _Resolved, allow_open: bool):
        self.resolved = resolved
        self.allow_open = allow_open
        self.open_needed: list[str] = []
        self.open_used: list[str] = []
        self.assumed: list[str] = []
        self.provenance: dict[str, tuple[str, str]] = {}

    def value(self, rule_id: str, *, optional: bool = False) -> tuple[dict[str, Any] | None, str]:
        """The value of a rule and the status it was read under. OPEN: candidate or refusal."""
        entry = self.resolved.get(rule_id)
        status = entry["status"]
        if status == "OPEN":
            cand = _candidate(entry)
            if not self.allow_open or cand is None:
                if optional:
                    return None, status
                self.open_needed.append(rule_id)
                return None, status
            self.open_used.append(rule_id)
            return cand, status
        if status == "ASSUMED":
            self.assumed.append(rule_id)
        if entry.get("value") is None:
            self.open_needed.append(rule_id)
            return None, status
        return entry["value"], status

    def note(self, fieldname: str, rule_id: str, status: str) -> None:
        self.provenance[fieldname] = (rule_id, status)

    def refuse_if_open(self) -> None:
        if self.open_needed:
            ids = sorted(set(self.open_needed))
            raise OpenRuleError(ids, "OPEN or missing values needed: " + ", ".join(ids))


def _pick(value: dict[str, Any], prefix: str) -> tuple[str, dict[str, Any]]:
    for k, v in value.items():
        if k.startswith(prefix):
            return k, v
    raise ValueError(f"no value named {prefix}* in {sorted(value)}")


def _formula(spec: dict[str, Any], variable: str) -> tuple[float, float]:
    m = re.fullmatch(rf"\s*([\d.]+)\s*\*\s*{variable}\s*\+\s*([\d.]+)\s*", spec["formula"])
    if not m:
        raise ValueError(f"cannot read formula {spec['formula']!r}")
    return float(m.group(1)), float(m.group(2))


ASSUMPTIONS_NAME = "assumptions.yaml"


def load_owner_assumptions(path: str | Path) -> dict[str, dict[str, Any]]:
    """The owner's non-event assumptions, by rule id. Every entry must be ASSUMED and carry a value."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"owner assumptions file {path} does not exist")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    entries = doc.get("entries") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise ValueError(f"owner assumptions file {path}: expected a mapping with a list `entries`")
    out: dict[str, dict[str, Any]] = {}
    for i, e in enumerate(entries):
        rid = e.get("rule_id") if isinstance(e, dict) else None
        if not isinstance(rid, str) or not rid:
            raise ValueError(f"owner assumptions file {path}: entry {i} has no rule_id")
        if rid in out:
            raise ValueError(f"owner assumptions file {path}: {rid} appears more than once")
        if e.get("status") != "ASSUMED":
            raise ValueError(
                f"owner assumptions file {path}: {rid} has status {e.get('status')!r}; every "
                "entry in this file must be ASSUMED"
            )
        if e.get("value") is None:
            raise ValueError(f"owner assumptions file {path}: {rid} has no value")
        out[rid] = {k: v for k, v in e.items() if k != "rule_id"}
    return out


def _restricted_sectors(entry: dict[str, Any]) -> tuple[str, ...] | None:
    """The sector list of an EVENT_RESTRICTED_SECTORS entry; None if the entry is OPEN (the event does not say)."""
    value = entry.get("value")
    if entry["status"] == "OPEN" and value is None:
        return None
    sectors = value.get("sectors") if isinstance(value, dict) else None
    if (
        not isinstance(sectors, list)
        or not all(isinstance(s, str) and s for s in sectors)
        or set(value) != {"sectors"}
    ):
        raise ValueError(
            "EVENT_RESTRICTED_SECTORS: value must be {sectors: [names]}, an empty list meaning "
            f"no restricted sector at this event; got {value!r}"
        )
    return tuple(sectors)


def _detection_gap_s(entry: dict[str, Any]) -> float | None:
    """Seconds, from an OVERTAKE_DETECTION_GAP entry; None if the entry is OPEN with no value."""
    value = entry.get("value")
    if entry["status"] == "OPEN" and value is None:
        return None
    gap = value.get("detection_gap") if isinstance(value, dict) else None
    number = gap.get("value") if isinstance(gap, dict) else None
    if (
        not isinstance(gap, dict)
        or gap.get("unit") != "s"
        or isinstance(number, bool)
        or not isinstance(number, int | float)
        or not math.isfinite(number)
        or number < 0
    ):
        raise ValueError(
            "OVERTAKE_DETECTION_GAP: value must be {detection_gap: {value: seconds >= 0, unit: s}}; "
            f"got {value!r}"
        )
    return float(number)


def build_rule_set(
    path: str | Path,
    *,
    on: date,
    event: str | None,
    events_dir: Path | None,
    allow_open: bool,
    assumptions_path: Path | None = None,
    uses_assumptions: tuple[str, ...] | None = None,
) -> BundleRuleSet:
    path = Path(path)
    event_doc = _load_event(event, events_dir if events_dir is not None else path.parent / "events")
    rd = _Reader(_Resolved(load_bundle_entries(path), on, event_doc), allow_open)
    wants_reduced = bool(event_doc and event_doc.get("applies_reduced_recharge"))

    # Owner assumptions: an explicit path must exist; otherwise assumptions.yaml beside the bundle if present
    owner: dict[str, dict[str, Any]] = {}
    if assumptions_path is not None:
        owner = load_owner_assumptions(assumptions_path)
    elif (path.parent / ASSUMPTIONS_NAME).is_file():
        owner = load_owner_assumptions(path.parent / ASSUMPTIONS_NAME)
    # An owner assumption counts as used only when the run says it uses it (it is exposed either way)
    wanted = tuple(uses_assumptions or ())
    missing_assumptions = sorted(set(wanted) - set(owner))
    if missing_assumptions:
        raise ValueError(
            "uses_assumptions names ids the owner assumptions file does not hold: "
            + ", ".join(missing_assumptions)
        )
    rd.assumed.extend(wanted)

    # The event's restricted sectors: an empty list means no sector is restricted, so the 250 kW cap is not applied
    sectors_entry = rd.resolved.find("EVENT_RESTRICTED_SECTORS")
    restricted_sectors = None if sectors_entry is None else _restricted_sectors(sectors_entry)
    cap_applies = restricted_sectors is None or len(restricted_sectors) > 0
    if sectors_entry is not None and restricted_sectors is not None:
        if sectors_entry["status"] == "ASSUMED":
            rd.assumed.append("EVENT_RESTRICTED_SECTORS")

    gap_entry = rd.resolved.find("OVERTAKE_DETECTION_GAP")
    detection_gap = None if gap_entry is None else _detection_gap_s(gap_entry)
    if detection_gap is not None and gap_entry is not None and gap_entry["status"] == "ASSUMED":
        rd.assumed.append("OVERTAKE_DETECTION_GAP")

    dc, dc_s = rd.value("ERSK_DC_POWER_MAX")
    normal, n_s = rd.value("ERSK_CAP_NORMAL")
    over, o_s = rd.value("ERSK_CAP_OVERTAKE")
    restr, r_s = rd.value("ERSK_CAP_RESTRICTED_SECTORS") if cap_applies else (None, "")
    soc, soc_s = rd.value("ES_SOC_SWING")
    rech, rech_s = rd.value("RECHARGE_LAP_LIMIT")
    red, red_s = rd.value("RECHARGE_REDUCED_7MJ", optional=not wants_reduced)
    fmax, fm_s = rd.value("FUEL_FLOW_MAX")
    flow, fl_s = rd.value("FUEL_FLOW_LOW_RPM")
    part, p_s = rd.value("FUEL_FLOW_PARTIAL_LOAD")
    rd.refuse_if_open()

    assert dc and normal and over and (restr or not cap_applies) and soc and rech and fmax
    assert flow and part
    cap = float(normal["cap_kw"])
    n0, n1 = normal["pieces"][0], normal["pieces"][1]
    o0 = over["pieces"][0]
    if cap_applies:
        assert restr is not None
        rkey, rspec = _pick(restr, "cap_below_")
        restricted_cap_kw = float(rspec["value"])
        restricted_below_kph = float(rkey[len("cap_below_") :])
    else:
        # No restricted sector at this event: the cap is never asked for; these values restrict nothing
        restricted_cap_kw = float(dc["ers_k_dc_power_max"]["value"])
        restricted_below_kph = 0.0
    rpm_key, rpm_spec = _pick(flow, "ef_below_")
    slope_rpm, intercept_rpm = _formula(rpm_spec, "N")
    floor_key, floor_spec = _pick(part, "ef_at_or_below_minus")
    above_key, above_spec = _pick(part, "ef_above_minus")
    slope_p, intercept_p = _formula(above_spec, "P")

    ers = ERSCurve(
        max_power_kw=float(dc["ers_k_dc_power_max"]["value"]),
        normal_full_until_kph=(cap - float(n0["intercept_kw"])) / float(n0["slope_kw_per_kph"]),
        normal_first_end_kph=float(n0["until_kph"]),
        normal_first_intercept_kw=float(n0["intercept_kw"]),
        normal_first_slope=float(n0["slope_kw_per_kph"]),
        normal_second_end_kph=float(n1["until_kph"]),
        normal_second_intercept_kw=float(n1["intercept_kw"]),
        normal_second_slope=float(n1["slope_kw_per_kph"]),
        overtake_full_until_kph=(cap - float(o0["intercept_kw"])) / float(o0["slope_kw_per_kph"]),
        overtake_end_kph=float(o0["until_kph"]),
        overtake_intercept_kw=float(o0["intercept_kw"]),
        overtake_slope=float(o0["slope_kw_per_kph"]),
        restricted_sector_cap_kw=restricted_cap_kw,
        restricted_sector_apply_below_kph=restricted_below_kph,
    )
    reduced = None if red is None else float(red["recharge_per_lap_max"]["value"])
    base = float(rech["recharge_per_lap_max"]["value"])
    energy = EnergyRules(
        usable_window_mj=float(soc["max_minus_min_state_of_charge"]["value"]),
        recharge_per_lap_mj=reduced if (wants_reduced and reduced is not None) else base,
        reduced_recharge_per_lap_mj=reduced,
    )
    fuel = FuelFlowRules(
        maximum_mj_per_hour=float(fmax["fuel_energy_flow_max"]["value"]),
        maximum_per_cylinder_mj_per_hour=float(fmax["per_cylinder_max"]["value"]),
        rpm_threshold=float(re.search(r"(\d+)", rpm_key).group(1)),  # type: ignore[union-attr]
        rpm_intercept_mj_per_hour=intercept_rpm,
        rpm_slope_mj_per_hour_per_rpm=slope_rpm,
        partial_load_threshold_kw=-float(re.search(r"(\d+)", floor_key).group(1)),  # type: ignore[union-attr]
        partial_load_floor_mj_per_hour=float(floor_spec["value"]),
        partial_load_intercept_mj_per_hour=intercept_p,
        partial_load_slope_mj_per_hour_per_kw=slope_p,
    )
    _ = above_key
    for f in ("max_power_kw",):
        rd.note(f"ers.{f}", "ERSK_DC_POWER_MAX", dc_s)
    for f in (
        "normal_full_until_kph",
        "normal_first_end_kph",
        "normal_first_intercept_kw",
        "normal_first_slope",
        "normal_second_end_kph",
        "normal_second_intercept_kw",
        "normal_second_slope",
    ):
        rd.note(f"ers.{f}", "ERSK_CAP_NORMAL", n_s)
    for f in (
        "overtake_full_until_kph",
        "overtake_end_kph",
        "overtake_intercept_kw",
        "overtake_slope",
    ):
        rd.note(f"ers.{f}", "ERSK_CAP_OVERTAKE", o_s)
    for f in ("restricted_sector_cap_kw", "restricted_sector_apply_below_kph"):
        if cap_applies:
            rd.note(f"ers.{f}", "ERSK_CAP_RESTRICTED_SECTORS", r_s)
        elif sectors_entry is not None:
            rd.note(f"ers.{f}", "EVENT_RESTRICTED_SECTORS", sectors_entry["status"])
    if detection_gap is not None and gap_entry is not None:
        rd.note("overtake_detection_gap_s", "OVERTAKE_DETECTION_GAP", gap_entry["status"])
    rd.note("energy.usable_window_mj", "ES_SOC_SWING", soc_s)
    rd.note(
        "energy.recharge_per_lap_mj",
        "RECHARGE_REDUCED_7MJ" if wants_reduced else "RECHARGE_LAP_LIMIT",
        red_s if wants_reduced else rech_s,
    )
    if red is not None:
        rd.note("energy.reduced_recharge_per_lap_mj", "RECHARGE_REDUCED_7MJ", red_s)
    for f in ("maximum_mj_per_hour", "maximum_per_cylinder_mj_per_hour"):
        rd.note(f"fuel_flow.{f}", "FUEL_FLOW_MAX", fm_s)
    for f in ("rpm_threshold", "rpm_intercept_mj_per_hour", "rpm_slope_mj_per_hour_per_rpm"):
        rd.note(f"fuel_flow.{f}", "FUEL_FLOW_LOW_RPM", fl_s)
    for f in (
        "partial_load_threshold_kw",
        "partial_load_floor_mj_per_hour",
        "partial_load_intercept_mj_per_hour",
        "partial_load_slope_mj_per_hour_per_kw",
    ):
        rd.note(f"fuel_flow.{f}", "FUEL_FLOW_PARTIAL_LOAD", p_s)

    open_used = tuple(sorted(set(rd.open_used)))
    assumed = tuple(sorted(set(rd.assumed)))
    return BundleRuleSet(
        ers=ers,
        energy=energy,
        fuel_flow=fuel,
        rule_correct=not open_used and not assumed,
        open_rule_ids=open_used,
        assumed_rule_ids=assumed,
        provenance=dict(rd.provenance),
        owner_assumptions=owner,
        restricted_sectors=restricted_sectors,
        restricted_sector_cap_applies=cap_applies,
        overtake_detection_gap_s=detection_gap,
    )


_FORMAT_KEYS = {
    "standard": "dry_sets_usable_standard",
    "alternative": "alternative",
    "standard_with_ICTT": "standard_with_ICTT",
}


def build_dry_tyre_rules(
    path: str | Path,
    *,
    on: date,
    event: str | None,
    events_dir: Path | None,
    allow_open: bool,
    competition_format: str,
) -> BundleDryTyreRules:
    path = Path(path)
    event_doc = _load_event(event, events_dir if events_dir is not None else path.parent / "events")
    rd = _Reader(_Resolved(load_bundle_entries(path), on, event_doc), allow_open)
    used, used_s = rd.value("TYRE_SETS_USED_MAX")
    two, two_s = rd.value("TYRE_TWO_SPECIFICATIONS_RULE")
    rd.refuse_if_open()
    assert used and two
    if competition_format not in _FORMAT_KEYS:
        raise ValueError(
            f"unknown competition format {competition_format!r}; known {sorted(_FORMAT_KEYS)}"
        )
    minimum = two.get("min_different_dry_specifications", {}).get("value")
    if minimum is None:
        raise OpenRuleError(
            ["TYRE_TWO_SPECIFICATIONS_RULE"], "no minimum number of dry specifications in the entry"
        )
    rd.note("maximum_dry_sets", "TYRE_SETS_USED_MAX", used_s)
    rd.note("require_two_dry_compounds", "TYRE_TWO_SPECIFICATIONS_RULE", two_s)
    open_used = tuple(sorted(set(rd.open_used)))
    assumed = tuple(sorted(set(rd.assumed)))
    return BundleDryTyreRules(
        maximum_dry_sets=int(used[_FORMAT_KEYS[competition_format]]),
        require_two_dry_compounds=int(minimum) >= 2,
        status=(
            f"bundle {path.name} on {on.isoformat()}: TYRE_SETS_USED_MAX {used_s}; "
            f"TYRE_TWO_SPECIFICATIONS_RULE {two_s}"
        ),
        rule_correct=not open_used and not assumed,
        open_rule_ids=open_used,
        assumed_rule_ids=assumed,
        provenance=dict(rd.provenance),
    )


def rule_value(
    path: str | Path,
    rule_id: str,
    *,
    on: date,
    event: str | None = None,
    events_dir: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """The value and status of one rule in force on a date (an event entry replaces the bundle's). A rule that is OPEN
    or has no entry in force is an OpenRuleError: this never reads a candidate."""
    path = Path(path)
    event_doc = _load_event(event, events_dir if events_dir is not None else path.parent / "events")
    entry = _Resolved(load_bundle_entries(path), on, event_doc).get(rule_id)
    if entry["status"] == "OPEN" or entry.get("value") is None:
        raise OpenRuleError([rule_id], f"rule {rule_id} is OPEN or has no value")
    return entry["value"], entry["status"]

"""Semantic validation of a World race's output (race.json and its audit file).

``validate_race_output`` checks what a race file must say about the request that made it, and that the
numbers in it are usable. Every check runs, whatever the others found, and each returns
``{"name", "ok", "detail"}``; a malformed document fails checks and never raises. Pure functions of their
arguments: nothing here reads a clock or the environment.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# Bump on any change to what is checked or how; the id and version are named in every run's
# validation/report.json, which is part of the run's manifest.
VALIDATOR_ID = "parc.world.race_output"
VALIDATOR_VERSION = "1"

RACE_SCHEMA_VERSION = "parc.race-canonical/1"
AUDIT_SCHEMA_VERSION = "parc.race-canonical-audit/1"
INPUT_KEYS = ("track", "car", "laps", "cars", "seed", "damage")
_UNSEEDED = ("math_random_other", "system_clock_reads", "monotonic_clock_reads", "crypto_calls")

Check = dict[str, Any]


def validator_code_sha256() -> str:
    """sha256 of this module's own bytes: all the validator's check logic is here (it imports nothing
    from ``parc``). Recorded in every run's validation report so a later reader can tell which build judged it."""
    return "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def make_check(name: str, ok: bool, detail: str = "") -> Check:
    """One entry of a validator's checks list."""
    return {"name": name, "ok": bool(ok), "detail": detail}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _finite_positive(value: Any) -> bool:
    return _is_number(value) and math.isfinite(value) and value > 0


def _same(a: Any, b: Any) -> bool:
    """Equal and of the same kind (True is not 1)."""
    return type(a) is type(b) and a == b


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _non_finite_paths(value: Any, path: str = "$", out: list[str] | None = None) -> list[str]:
    out = [] if out is None else out
    if isinstance(value, float) and not math.isfinite(value):
        out.append(path)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            _non_finite_paths(item, f"{path}.{key}", out)
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            _non_finite_paths(item, f"{path}[{i}]", out)
    return out


def _input_mismatches(actual: Mapping[str, Any], expected: Mapping[str, Any]) -> list[str]:
    return [
        f"{key}: file has {actual.get(key)!r}, request has {expected[key]!r}"
        for key in INPUT_KEYS
        if key not in actual or not _same(actual[key], expected[key])
    ]


def validate_race_output(
    race: Any, expected: Mapping[str, Any], world_commit: str
) -> tuple[bool, list[Check]]:
    """Checks of a parsed race.json against the request's race arguments (``expected``) and commit."""
    doc = _mapping(race)
    inputs = _mapping(doc.get("inputs"))
    raw_cars = doc.get("cars")
    cars = [_mapping(c) for c in raw_cars] if isinstance(raw_cars, list) else []
    checks: list[Check] = []

    checks.append(
        make_check(
            "schema_version",
            doc.get("schema_version") == RACE_SCHEMA_VERSION,
            f"{doc.get('schema_version')!r}, expected {RACE_SCHEMA_VERSION!r}",
        )
    )
    mismatches = _input_mismatches(inputs, expected)
    checks.append(make_check("inputs_match_request", not mismatches, "; ".join(mismatches)))
    checks.append(
        make_check("learning_off", inputs.get("learning") is False, f"{inputs.get('learning')!r}")
    )
    checks.append(
        make_check(
            "world_commit",
            doc.get("world_commit") == world_commit,
            f"{doc.get('world_commit')!r}, expected {world_commit!r}",
        )
    )
    checks.append(
        make_check(
            "car_count",
            isinstance(raw_cars, list) and len(cars) == expected["cars"],
            f"{len(cars)} cars in the file, {expected['cars']} requested",
        )
    )

    codes = [c.get("code") for c in cars]
    duplicates = sorted({str(c) for c in codes if codes.count(c) > 1})
    checks.append(
        make_check("unique_car_codes", not duplicates, f"duplicate car code(s) {duplicates}")
    )
    effective = inputs.get("cars")
    order_len = len(doc["final_order"]) if isinstance(doc.get("final_order"), list) else None
    checks.append(
        make_check(
            "result_count",
            type(effective) is int and len(cars) == effective and order_len == effective,
            f"{len(cars)} car results, {order_len} in final_order, the race used {effective!r} cars",
        )
    )
    order = doc.get("final_order")
    permutation = (
        isinstance(order, list)
        and all(isinstance(x, str) for x in order)
        and len(set(codes)) == len(codes)
        and sorted(order) == sorted(c for c in codes if isinstance(c, str))
        and len(order) == len(codes)
    )
    checks.append(
        make_check("final_order_permutation", permutation, f"final_order {order!r}, cars {codes!r}")
    )
    checks.append(make_check("finished", doc.get("finished") is True, f"{doc.get('finished')!r}"))

    bad_laps: list[str] = []
    for car in cars:
        times = car.get("lap_times_ms")
        if not isinstance(times, list):
            bad_laps.append(f"{car.get('code')}: lap_times_ms missing")
            continue
        bad_laps += [
            f"{car.get('code')} lap {i + 1}: {t!r}"
            for i, t in enumerate(times)
            if not _finite_positive(t)
        ]
    checks.append(
        make_check("lap_times_valid", bool(cars) and not bad_laps, "; ".join(bad_laps[:5]))
    )

    wrong_count: list[str] = []
    for car in cars:
        finished_car = car.get("retired") is not True and car.get("race_time_s") is not None
        times = car.get("lap_times_ms")
        if finished_car and not (isinstance(times, list) and len(times) == expected["laps"]):
            n = len(times) if isinstance(times, list) else "no"
            wrong_count.append(f"{car.get('code')}: {n} laps, {expected['laps']} requested")
    checks.append(make_check("lap_count", bool(cars) and not wrong_count, "; ".join(wrong_count)))

    end = doc.get("sim_end_time_s")
    checks.append(make_check("sim_end_time", _finite_positive(end), f"{end!r}"))
    nan_paths = _non_finite_paths(race)
    checks.append(make_check("no_nan", not nan_paths, ", ".join(nan_paths[:5])))
    return all(c["ok"] for c in checks), checks


def _parse(path: Path, name: str) -> tuple[Any, list[Check]]:
    def refuse(token: str) -> Any:
        raise ValueError(f"{token} is not valid JSON")

    try:
        return json.loads(Path(path).read_bytes(), parse_constant=refuse), []
    except (
        OSError,
        ValueError,
    ) as exc:  # a missing, unreadable or malformed file is a failed check
        return None, [make_check(name, False, f"{Path(path).name}: {exc}")]


def validate_race_file(
    path: Path, expected: Mapping[str, Any], world_commit: str
) -> tuple[bool, list[Check]]:
    """``validate_race_output`` on a file; NaN and Infinity tokens, bad JSON or a missing file fail."""
    doc, problems = _parse(path, "parse")
    if problems:
        return False, problems
    ok, checks = validate_race_output(doc, expected, world_commit)
    return ok, [make_check("parse", True, Path(path).name), *checks]


def validate_audit(
    audit: Any, expected: Mapping[str, Any], world_commit: str
) -> tuple[bool, list[Check]]:
    """Checks of the run's audit file: it belongs to this request and saw no unseeded draw."""
    doc = _mapping(audit)
    mismatches = _input_mismatches(_mapping(doc.get("race_inputs")), expected)
    during = _mapping(_mapping(doc.get("entropy_probe")).get("during_race"))
    unseeded = [k for k in _UNSEEDED if not (type(during.get(k)) is int and during[k] == 0)]
    checks = [
        make_check(
            "audit_schema",
            doc.get("schema_version") == AUDIT_SCHEMA_VERSION,
            f"{doc.get('schema_version')!r}",
        ),
        make_check("audit_inputs_match_request", not mismatches, "; ".join(mismatches)),
        make_check(
            "audit_world_commit",
            doc.get("world_commit") == world_commit,
            f"{doc.get('world_commit')!r}",
        ),
        make_check(
            "no_unseeded_draws",
            not unseeded,
            f"not zero or missing: {unseeded}"
            if unseeded
            else "no Math.random outside three.js uuids, no clock, no crypto",
        ),
    ]
    return all(c["ok"] for c in checks), checks


def validate_audit_file(
    path: Path, expected: Mapping[str, Any], world_commit: str
) -> tuple[bool, list[Check]]:
    doc, problems = _parse(path, "audit_parse")
    if problems:
        return False, problems
    return validate_audit(doc, expected, world_commit)

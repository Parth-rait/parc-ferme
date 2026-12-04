"""The World's 12-car field, from config/world/field_2026.yaml (6 fictional teams x 2 drivers).

The World never parses YAML. `canonical_json` turns the YAML into config/world/field_2026.json (the file the TypeScript
reads: fictional names, codes and colours, pace, aggression, consistency bias, the YAML's sha256 inside) and a test pins the
committed file to it. The real-world inspirations stay in the YAML only: they are never written to the JSON, so the World
and every interface show the fictional field alone. Every pace is MODELLED output of ASSUMED formulas on CITED inputs."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

SCHEMA = "parc.world-field/1"
JSON_SCHEMA = "parc.world-field-json/1"
TEAMS, DRIVERS_PER_TEAM = 6, 2
# the codes of the upstream World's AI drivers: a display code must not clash with them
UPSTREAM_CODES = frozenset({"KIG", "MUS", "NYA", "RUB", "HUY"})
BIAS_RANGE = (-0.1, 0.1)  # the World's AiDriverDef.consistencyBias
# formulas 3-5 of the YAML (all ASSUMED): the constants are the YAML's own rule text
RATING_CLAMP, PACE_BASE, PACE_SPAN, RATING_SPAN = (1450.0, 2050.0), 0.940, 0.035, 600.0
CHAMPION_POINTS, CAR_GAP = 709.0, 0.025
PACE_CLAMP = (0.936, 0.975)
TOLERANCE = 6e-5  # the stored values carry 4 decimals; rounding error is below 5e-5
DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "world" / "field_2026.yaml"
_CODE = re.compile(r"^[A-Z]{3}$")


def driver_pace(rating: float) -> float:
    """Formula 3 (ASSUMED): 0.940 + 0.035 x (clamp(rating, 1450, 2050) - 1450) / 600."""
    r = min(max(rating, RATING_CLAMP[0]), RATING_CLAMP[1])
    return PACE_BASE + PACE_SPAN * (r - RATING_CLAMP[0]) / RATING_SPAN


def car_level(team_points: float, gap: float = CAR_GAP, scale: float = 1.0) -> float:
    """Formula 4 (ASSUMED): scale x (1 - gap x (1 - sqrt(points / 709))); the baseline field has gap 0.025 and scale 1."""
    return scale * (1.0 - gap * (1.0 - math.sqrt(team_points / CHAMPION_POINTS)))


def final_pace(driver: float, car: float, clamp: tuple[float, float] = PACE_CLAMP) -> float:
    """Formula 5 (ASSUMED): clamp(driver_pace x car_level, 0.936, 0.975) (a variant file may state its own clamp)."""
    return min(max(driver * car, clamp[0]), clamp[1])


# Driver styles of a variant field (W3C, ASSUMED). CLAUDE.md invariant 11: a style must not come from a real driver's reputation
# or temperament. The scheme reads only the FICTIONAL display code: the codes are ranked by sha256("parc-style-v1|" + code) and given
# the evenly spaced values of -STYLE_MAX..+STYLE_MAX in that order. The real inspiration, the team, the pace and the grid slot play no part.
STYLE_SCHEME = "sha256_code_rank_v1"
STYLE_SALT = "parc-style-v1|"
STYLE_MAX = 0.4


def style_aggression(codes: list[str]) -> dict[str, float]:
    """The deterministic aggression of each fictional code (ASSUMED): see STYLE_SCHEME."""
    n = len(codes)
    ranked = sorted(codes, key=lambda c: hashlib.sha256((STYLE_SALT + c).encode()).hexdigest())
    step = 2 * STYLE_MAX / (n - 1) if n > 1 else 0.0
    return {c: round(-STYLE_MAX + step * i, 2) for i, c in enumerate(ranked)}


def _num(path: Path, what: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise ValueError(f"{path}: {what} must be a finite number")
    return float(v)


def _close(path: Path, what: str, stored: float, expected: float) -> None:
    if abs(stored - expected) > TOLERANCE:
        raise ValueError(f"{path}: {what} is {stored}, the formula gives {expected:.5f}")


def variant_params(path: Path, raw: Mapping[str, Any]) -> dict[str, Any]:
    """The optional `variant:` block of a derived field (W3C): car_gap, car_scale, pace_clamp, styles. Absent: the baseline's own constants."""
    v = raw.get("variant")
    out: dict[str, Any] = {
        "car_gap": CAR_GAP,
        "car_scale": 1.0,
        "pace_clamp": PACE_CLAMP,
        "styles": None,
        "is_variant": v is not None,
    }
    if v is None:
        return out
    if not isinstance(v, Mapping) or not isinstance(v.get("of"), str) or not v["of"].strip():
        raise ValueError(f"{path}: variant must be a mapping naming the file it is `of`")
    out["car_gap"] = _num(path, "variant car_gap", v.get("car_gap", CAR_GAP))
    out["car_scale"] = _num(path, "variant car_scale", v.get("car_scale", 1.0))
    clamp = v.get("pace_clamp", list(PACE_CLAMP))
    if not isinstance(clamp, list) or len(clamp) != 2:
        raise ValueError(f"{path}: variant pace_clamp must be [low, high]")
    lo, hi = _num(path, "pace_clamp low", clamp[0]), _num(path, "pace_clamp high", clamp[1])
    if not 0 < lo < hi <= 1:
        raise ValueError(f"{path}: variant pace_clamp must satisfy 0 < low < high <= 1")
    out["pace_clamp"] = (lo, hi)
    if not 0 < out["car_gap"] < 1 or not 0.9 < out["car_scale"] < 1.1:
        raise ValueError(f"{path}: variant car_gap must be in (0, 1) and car_scale near 1")
    styles = v.get("styles")
    if styles is not None:
        if not isinstance(styles, Mapping) or styles.get("scheme") != STYLE_SCHEME:
            raise ValueError(f"{path}: variant styles.scheme must be {STYLE_SCHEME}")
        if "ASSUMED" not in str(styles.get("status", "")):
            raise ValueError(f"{path}: variant styles must be labelled ASSUMED")
        out["styles"] = styles
    return out


def _read(path: Path) -> Mapping[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping) or raw.get("schema") != SCHEMA:
        raise ValueError(f"{path}: schema must be {SCHEMA}")
    var = variant_params(path, raw)
    # the baseline is the owner's; a derived variant is only a proposal until the owner accepts it
    decided = {"owner", "proposed"} if var["is_variant"] else {"owner"}
    if raw.get("decided_by") not in decided or not raw.get("decided_on"):
        raise ValueError(
            f"{path}: decided_by must be {' or '.join(sorted(decided))}, with decided_on"
        )
    teams, drivers = raw.get("teams"), raw.get("drivers")
    if not isinstance(teams, list) or len(teams) != TEAMS:
        raise ValueError(f"{path}: need exactly {TEAMS} teams")
    if not isinstance(drivers, list) or len(drivers) != TEAMS * DRIVERS_PER_TEAM:
        raise ValueError(f"{path}: need exactly {TEAMS * DRIVERS_PER_TEAM} drivers")
    by_team: dict[str, Mapping[str, Any]] = {}
    for t in teams:
        for key in ("inspiration", "display_name", "display_colour"):
            if not isinstance(t.get(key), str) or not t[key].strip():
                raise ValueError(f"{path}: every team needs a {key}")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", t["display_colour"]):
            raise ValueError(f"{path}: {t['display_name']}: display_colour must be #rrggbb")
        if t["inspiration"] in by_team:
            raise ValueError(f"{path}: team {t['inspiration']} listed twice")
        by_team[t["inspiration"]] = t
        pts = _num(path, f"{t['display_name']} points", t.get("points"))
        _close(
            path,
            f"{t['display_name']} car_level",
            _num(path, "car_level", t.get("car_level")),
            car_level(pts, var["car_gap"], var["car_scale"]),
        )
    if len({t["display_name"] for t in teams}) != TEAMS:
        raise ValueError(f"{path}: team display names must be unique")
    codes = [d.get("display_code") for d in drivers]
    bad = [c for c in codes if not isinstance(c, str) or not _CODE.match(c)]
    if bad:
        raise ValueError(f"{path}: display codes must be 3 uppercase letters, got {bad}")
    if len(set(codes)) != len(codes):
        raise ValueError(f"{path}: display codes must be unique")
    if clash := sorted(set(codes) & UPSTREAM_CODES):
        raise ValueError(f"{path}: display codes clash with the upstream codes {clash}")
    names = [d.get("display_name") for d in drivers]
    if any(not isinstance(n, str) or not n.strip() for n in names) or len(set(names)) != len(names):
        raise ValueError(f"{path}: every driver needs a unique display_name")
    per_team: dict[str, int] = {k: 0 for k in by_team}
    for d in drivers:
        if d.get("team") not in by_team:
            raise ValueError(
                f"{path}: {d.get('display_code')} is in an unknown team {d.get('team')}"
            )
        per_team[d["team"]] += 1
    if any(n != DRIVERS_PER_TEAM for n in per_team.values()):
        raise ValueError(f"{path}: every team needs exactly {DRIVERS_PER_TEAM} drivers: {per_team}")
    for d in drivers:
        code = d["display_code"]
        bias = _num(path, f"{code} consistency_bias", d.get("consistency_bias"))
        if not BIAS_RANGE[0] <= bias <= BIAS_RANGE[1]:
            raise ValueError(f"{path}: {code} consistency_bias {bias} is outside {BIAS_RANGE}")
        rating = _num(path, f"{code} rating", d.get("rating"))
        stored_dp = _num(path, "driver_pace", d.get("driver_pace"))
        _close(path, f"{code} driver_pace", stored_dp, driver_pace(rating))
        # formula 5 is applied to the stored (4-decimal) driver_pace and car_level, as the YAML's values were made
        stored_cl = _num(path, "car_level", by_team[d["team"]]["car_level"])
        _close(
            path,
            f"{code} final_pace",
            _num(path, "final_pace", d.get("final_pace")),
            final_pace(stored_dp, stored_cl, var["pace_clamp"]),
        )
        agg = d.get("aggression", 0)
        if isinstance(agg, bool) or not isinstance(agg, int | float) or not -1 <= agg <= 1:
            raise ValueError(f"{path}: {code} aggression must be a number in [-1, 1]")
        if var["styles"] is None and agg != 0:
            raise ValueError(
                f"{path}: {code} has an aggression but the file states no variant styles scheme"
            )
    if var["styles"] is not None:
        want = style_aggression(codes)
        for d in drivers:
            if abs(float(d.get("aggression", 0)) - want[d["display_code"]]) > 1e-9:
                raise ValueError(
                    f"{path}: {d['display_code']} aggression {d.get('aggression')} is not the {STYLE_SCHEME} value {want[d['display_code']]}"
                )
    paces = [float(d["final_pace"]) for d in drivers]
    if paces != sorted(paces, reverse=True):
        raise ValueError(
            f"{path}: drivers must be listed in grid order (final_pace, fastest first)"
        )
    return raw


def load_field(path: str | Path | None = None) -> dict[str, Any]:
    """The validated field: `teams` and `drivers` (grid order, fastest first) as in the YAML."""
    raw = _read(Path(path) if path is not None else DEFAULT_PATH)
    return {
        "decided_on": str(raw["decided_on"]),
        "teams": [dict(t) for t in raw["teams"]],
        "drivers": [dict(d) for d in raw["drivers"]],
        "variant": dict(raw["variant"]) if raw.get("variant") else None,
    }


def canonical_json(path: str | Path | None = None) -> str:
    """The JSON the World reads: sorted keys, compact, a trailing newline, the YAML's sha256 inside. No inspirations."""
    source = Path(path) if path is not None else DEFAULT_PATH
    field = load_field(source)
    colour = {t["inspiration"]: t for t in field["teams"]}
    styled = bool(field["variant"] and field["variant"].get("styles"))
    doc = {
        "schema": JSON_SCHEMA,
        "field_sha256": "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest(),
        "decided_by": "owner",
        "decided_on": field["decided_on"],
        "labels": {
            "pace": "ASSUMED: formulas 3-5 of the field YAML applied to CITED driver Elo ratings and CITED team points; "
            "every simulated result from it is MODELLED",
            "consistencyBias": "ASSUMED (owner call): 0 unless the YAML gives a value",
            "aggression": (
                f"ASSUMED: a fixed spread of -{STYLE_MAX}..+{STYLE_MAX} by the {STYLE_SCHEME} scheme (a sha256 rank of the fictional code; "
                "not derived from any real driver, CLAUDE.md invariant 11)"
                if styled
                else "ASSUMED: 0 for every driver"
            ),
            "name_team_colour": "ASSUMED (owner choice): fictional display values; plain colours, no marks",
        },
        "drivers": [
            {
                "code": d["display_code"],
                "name": d["display_name"],
                "team": colour[d["team"]]["display_name"],
                "teamColorHex": colour[d["team"]]["display_colour"],
                "pace": float(d["final_pace"]),
                "aggression": d.get("aggression", 0),
                "consistencyBias": float(d["consistency_bias"]),
            }
            for d in field["drivers"]
        ],
    }
    if field["variant"]:
        v = field["variant"]
        doc["status"] = "PROPOSED variant (not owner-accepted): " + str(v.get("status", ""))
        doc["labels"]["variant"] = (
            f"ASSUMED: derived from {v['of']}; car_gap {v.get('car_gap', CAR_GAP)}, car_scale {v.get('car_scale', 1.0)}, "
            f"pace_clamp {v.get('pace_clamp', list(PACE_CLAMP))}; every simulated result from it is MODELLED"
        )
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"

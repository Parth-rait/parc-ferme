"""Build the W3C field variants from config/world/field_2026.yaml (the owner-accepted baseline, never modified).

    uv run python scripts/w3/make_field_variants.py            # write the YAMLs and JSONs
    uv run python scripts/w3/make_field_variants.py --report   # print the spread options only

Each variant keeps the same 12 drivers, teams, names and driver_pace, and changes only (a) the car-level component:
    car_level = scale x (1 - gap x (1 - sqrt(points / 709)))      (baseline: gap 0.025, scale 1)
with `scale` solved so the MEAN of the 12 final paces equals the baseline mean, and (b) the aggression of each driver by the
sha256-of-the-fictional-code scheme (field_config.style_aggression; ASSUMED; no link to any real driver, CLAUDE.md invariant 11).
Clean-air spread = (fastest final pace - slowest) / fastest. Every number is ASSUMED; every simulated result is MODELLED.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

from parc.world import field_config as F

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "config" / "world" / "field_2026.yaml"
R4 = 4  # the stored values carry 4 decimals, as the baseline's


def _raw() -> dict[str, Any]:
    return yaml.safe_load(BASE.read_text(encoding="utf-8"))


def spread(paces: list[float]) -> float:
    return (max(paces) - min(paces)) / max(paces)


def solve(
    gap: float, clamp: tuple[float, float], target_mean: float, raw: dict[str, Any]
) -> dict[str, Any]:
    """Solve `scale` for the mean of the 12 stored final paces = target_mean (to within the 4-decimal storage), at this gap and clamp."""
    pts = {t["inspiration"]: t["points"] for t in raw["teams"]}

    def paces(scale: float) -> tuple[list[float], dict[str, float]]:
        lv = {k: round(F.car_level(p, gap, scale), R4) for k, p in pts.items()}
        return [
            round(F.final_pace(d["driver_pace"], lv[d["team"]], clamp), R4) for d in raw["drivers"]
        ], lv

    lo, hi = 0.9, 1.1
    for _ in range(80):
        mid = (lo + hi) / 2
        if sum(paces(mid)[0]) / 12 < target_mean:
            lo = mid
        else:
            hi = mid
    scale = round((lo + hi) / 2, 6)
    fp, lv = paces(scale)
    return {
        "gap": gap,
        "scale": scale,
        "levels": lv,
        "paces": fp,
        "mean": sum(fp) / 12,
        "spread": spread(fp),
    }


def order_kept(raw: dict[str, Any], paces: list[float]) -> list[tuple[str, str]]:
    """Pairs of drivers (baseline grid order) whose order is lost: the later one is now faster than the earlier."""
    codes = [d["display_code"] for d in raw["drivers"]]
    base = [d["final_pace"] for d in raw["drivers"]]
    return [
        (codes[i], codes[j])
        for i in range(12)
        for j in range(i + 1, 12)
        if base[i] > base[j] and paces[i] <= paces[j]
    ]


def options(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    base = [d["final_pace"] for d in raw["drivers"]]
    mean0 = sum(base) / 12
    clamp = F.PACE_CLAMP
    out: dict[str, dict[str, Any]] = {
        "baseline": {
            "gap": F.CAR_GAP,
            "scale": 1.0,
            "paces": base,
            "mean": mean0,
            "spread": spread(base),
            "clamp": clamp,
        }
    }
    strict = None
    for i in range(
        25, 400
    ):  # the widest gap that keeps every baseline driver order (strictly where the baseline is strict)
        r = solve(i / 1000, clamp, mean0, raw)
        if order_kept(raw, r["paces"]):
            break
        strict = r
    out["i_driver_order_kept"] = {**strict, "clamp": clamp}  # type: ignore[dict-item]
    wide = None
    for i in range(
        25, 400
    ):  # the smallest gap that reaches the clamp-limited maximum spread (team order is always kept)
        r = solve(i / 1000, clamp, mean0, raw)
        if wide is None or r["spread"] > wide["spread"] + 1e-6:
            wide = r
        if max(r["paces"]) >= clamp[1] - 1e-9 and min(r["paces"]) <= clamp[0] + 1e-9:
            wide = r
            break
    out["i_clamp_max_team_order_only"] = {**wide, "clamp": clamp}  # type: ignore[dict-item]
    # (ii) 4.5% with the floor lowered: the ceiling stays 0.975; the floor F is solved so (max - min) / max = 4.5% with the mean kept
    for tag, gap in (("baseline_gap", F.CAR_GAP), ("order_kept_gap", strict["gap"])):
        floor = clamp[0]
        for _ in range(60):
            r = solve(gap, (floor, clamp[1]), mean0, raw)
            floor = round(max(r["paces"]) * (1 - 0.045), 5)
        r = solve(gap, (floor, clamp[1]), mean0, raw)
        out[f"ii_4p5_floor_lowered_{tag}"] = {
            **r,
            "clamp": (floor, clamp[1]),
            "floor_needed": floor,
            "order_lost": order_kept(raw, r["paces"]),
        }
    for k in ("i_driver_order_kept", "i_clamp_max_team_order_only"):
        out[k]["order_lost"] = order_kept(raw, out[k]["paces"])
        out[k]["ties_at_floor"] = sum(1 for p in out[k]["paces"] if p <= clamp[0] + 1e-9)
        out[k]["ties_at_ceiling"] = sum(1 for p in out[k]["paces"] if p >= clamp[1] - 1e-9)
    return out


def write_variant(name: str, raw: dict[str, Any], opt: dict[str, Any] | None, note: str) -> None:
    """Write config/world/<name>.yaml and .json. opt None: the baseline car levels and clamp (styles only)."""
    doc = {k: v for k, v in raw.items() if k not in ("drivers", "teams")}
    teams = [dict(t) for t in raw["teams"]]
    drivers = [dict(d) for d in raw["drivers"]]
    variant: dict[str, Any] = {"of": "field_2026.yaml", "status": note}
    if opt is not None:
        for t in teams:
            t["car_level"] = opt["levels"][t["inspiration"]]
        lv = {t["inspiration"]: t["car_level"] for t in teams}
        clamp = tuple(opt["clamp"])
        for d in drivers:
            d["final_pace"] = round(F.final_pace(d["driver_pace"], lv[d["team"]], clamp), R4)
            d.pop("note", None)
            if d["final_pace"] <= clamp[0] + 1e-9:
                d["note"] = f"floored; unclamped {d['driver_pace'] * lv[d['team']]:.4f}"
        variant.update(
            {"car_gap": opt["gap"], "car_scale": opt["scale"], "pace_clamp": [clamp[0], clamp[1]]}
        )
    codes = [d["display_code"] for d in drivers]
    agg = F.style_aggression(codes)
    for d in drivers:
        d["aggression"] = agg[d["display_code"]]
    variant["styles"] = {
        "scheme": F.STYLE_SCHEME,
        "status": "ASSUMED",
        "max_abs": F.STYLE_MAX,
        "rule": "codes ranked by sha256('parc-style-v1|' + fictional display code); evenly spaced -0.4..+0.4 in that order; "
        "no link to the real inspirations, teams, pace or grid slot (CLAUDE.md invariant 11)",
    }
    drivers.sort(key=lambda d: -d["final_pace"])  # stable: baseline order breaks ties
    doc.update(
        {
            "decided_by": "proposed",
            "decided_on": "2026-12-02",
            "status": "PROPOSED variant, not owner-accepted: " + note,
            "variant": variant,
            "teams": teams,
            "drivers": drivers,
        }
    )
    head = f"# W3C field variant `{name}` (agent proposal 2026-12-02, NOT owner-accepted). Derived from field_2026.yaml by scripts/w3/make_field_variants.py.\n# {note}\n"
    path = ROOT / "config" / "world" / f"{name}.yaml"
    path.write_text(
        head + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=200), encoding="utf-8"
    )
    (ROOT / "config" / "world" / f"{name}.json").write_text(
        F.canonical_json(path), encoding="utf-8"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    raw = _raw()
    opts = options(raw)
    for k, v in opts.items():
        print(
            f"{k}: gap {v['gap']} scale {v['scale']} clamp {tuple(round(x, 4) for x in v['clamp'])} spread {v['spread'] * 100:.2f}% "
            f"max {max(v['paces']):.4f} min {min(v['paces']):.4f} mean {v['mean']:.5f} order_lost {v.get('order_lost', [])} floor/ceiling ties {v.get('ties_at_floor')}/{v.get('ties_at_ceiling')}"
        )
    if a.report:
        return 0
    write_variant(
        "field_2026_racecraft",
        raw,
        None,
        "baseline car levels and clamp, plus the ASSUMED driver styles",
    )
    write_variant(
        "field_2026_spread",
        raw,
        opts["i_driver_order_kept"],
        "option (i): widest car-level gap that keeps every driver's order (spread {:.2f}%)".format(
            opts["i_driver_order_kept"]["spread"] * 100
        ),
    )
    write_variant(
        "field_2026_spread_wide",
        raw,
        opts["i_clamp_max_team_order_only"],
        "option (i) clamp-limited: spread {:.2f}%, team order kept, some driver order lost".format(
            opts["i_clamp_max_team_order_only"]["spread"] * 100
        ),
    )
    o45 = opts["ii_4p5_floor_lowered_order_kept_gap"]
    write_variant(
        "field_2026_spread45",
        raw,
        o45,
        "option (ii): the order-kept car-level gap with the floor lowered to {:.4f} for a {:.2f}% spread (a floor change needs the owner's evidence rule)".format(
            o45["floor_needed"], o45["spread"] * 100
        ),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

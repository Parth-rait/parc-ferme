"""EXPERIMENTAL / MODELLED. Calibrates the pit-env coefficients from Track A's clean 2022 to 2024 tables.

Reads only `data/clean/<race_id>/features.parquet` (Track A's feature_view at the last lap, one row per driver and lap)
and `data/clean/<race_id>.status.json`. Fits on 2022 and 2023 only, validates on 2024 only. 2025 is never named,
listed or opened: the race-id guard refuses any year outside 2022 to 2024 before a single read (D48, D45).

Model fitted per circuit (or pooled, when a circuit has fewer than two fit-year races):
    lap_s = race_base + off[compound] + deg[compound] * tyre_age + fuel * (N_race - lap) + sc_delta * is_sc_lap + noise
    (off relative to MEDIUM; the fit is Huber IRLS, numpy only, so it is robust to traffic and mistakes)
Pit loss per stop = in-lap + out-lap - 2 * median green lap of the same race within +-5 laps.
SC/VSC rate = SC/VSC-flagged laps / observed laps, with a Wilson 95 percent interval.
Every estimate carries a bootstrap standard error and a 95 percent percentile interval over races (or stops),
its label (MEASURED for a circuit's own races, POOLED when pooled over all circuits) and its source race ids.

Track A's `strategy/fitting.py` is a different (W3/Lab) fit and is not reused here; this module reads the
clean tables directly so the fit can be checked against raw lap times. Uses pandas (track-a extra) and numpy only.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

BUILD_YEARS = (2022, 2023, 2024)
FIT_YEARS = (2022, 2023)
VALID_YEARS = (2024,)
COMPOUNDS = ("SOFT", "MEDIUM", "HARD")
SC_CODES = frozenset("467")  # FastF1 track status: 4 SC, 6 VSC, 7 VSC ending
GREEN = "1"
FUEL_PRIOR_S_PER_LAP = 0.03  # ASSUMED fuel effect per remaining lap; not measured from these data
N_BOOT = 200
N_BOOT_STOPS = 500
SCHEMA = "parc.learn.calibration/1"
_RACE_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)$")


class YearGuardError(ValueError):
    """A race id outside 2022 to 2024 (or not a race id at all) was offered to the calibration."""


def guard_years(race_ids) -> None:
    """Refuse any race id outside the build years. Runs before every read (2025 is the holdout, D48)."""
    for rid in race_ids:
        m = _RACE_RE.match(rid)
        if not m:
            raise YearGuardError(f"not a race id: {rid!r}")
        if int(m.group(1)) not in BUILD_YEARS:
            raise YearGuardError(f"{rid}: year outside 2022 to 2024 is refused (2025 is the holdout, D48)")


def split_ids(race_ids) -> tuple[list[str], list[str]]:
    """(fit, validation) race ids. Split by season: fit on 2022 and 2023, validate on 2024."""
    race_ids = list(race_ids)
    guard_years(race_ids)
    fit = sorted(r for r in race_ids if int(r[:4]) in FIT_YEARS)
    valid = sorted(r for r in race_ids if int(r[:4]) in VALID_YEARS)
    from parc.learn.train import check_disjoint  # overlap check on race-id lists

    check_disjoint(fit, valid)
    return fit, valid


def discover(clean_root: Path) -> list[str]:
    """Built race ids for 2022 to 2024. Globs each build year explicitly; never `data/clean/*`."""
    out: list[str] = []
    for year in BUILD_YEARS:
        for st in sorted(Path(clean_root).glob(f"{year}_*.status.json")):
            if st.name.endswith(".features.status.json"):
                continue
            rid = st.name[: -len(".status.json")]
            try:
                status = json.loads(st.read_text(encoding="utf-8")).get("status")
            except (OSError, json.JSONDecodeError):
                continue
            if status == "built" and (Path(clean_root) / rid / "features.parquet").exists():
                out.append(rid)
    guard_years(out)
    return sorted(out)


def circuit_of(race_id: str) -> str:
    return _RACE_RE.match(race_id).group(2)


def load_race(clean_root: Path, race_id: str) -> tuple[pd.DataFrame, int]:
    """Cleaned lap rows of one race, and its lap count N (the last lap any car completed)."""
    guard_years([race_id])
    df = pd.read_parquet(Path(clean_root) / race_id / "features.parquet")
    df = df.copy()
    df["track_status"] = df["track_status"].astype(str)
    df["compound"] = df["compound"].astype(str).str.upper()
    n = int(df["lap"].max())
    return df, n


def _lap_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Rows used for the lap-time fit: accurate, not in or out of the pit, green or SC/VSC, dry compound."""
    ok = (
        df["is_accurate"].astype(bool)
        & ~df["pit_in"].astype(bool)
        & ~df["pit_out"].astype(bool)
        & df["lap_time_s"].notna()
        & (df["lap"] > 1)
        & df["compound"].isin(COMPOUNDS)
        & df["tyre_age"].notna()
    )
    status = df["track_status"]
    is_sc = status.map(lambda s: any(ch in SC_CODES for ch in s))
    ok &= is_sc | (status == GREEN)
    out = df.loc[ok, ["driver", "lap", "lap_time_s", "compound", "tyre_age"]].copy()
    out["is_sc"] = is_sc[ok].astype(float)
    return out


def _huber(X: np.ndarray, y: np.ndarray, k: float = 1.345, iters: int = 50) -> np.ndarray:
    """Huber M-estimate by iteratively reweighted least squares (MAD scale). Numpy only."""
    w = np.ones(len(y))
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        sw = np.sqrt(w)
        beta = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)[0]
        r = y - X @ beta
        s = 1.4826 * np.median(np.abs(r - np.median(r)))
        s = s if s > 1e-9 else 1e-9
        u = np.abs(r) / (k * s)
        w_new = np.where(u <= 1.0, 1.0, 1.0 / np.maximum(u, 1e-12))
        if np.allclose(w_new, w, rtol=1e-6, atol=1e-9):
            w = w_new
            break
        w = w_new
    return beta


_NAMES = ["off_SOFT", "off_HARD", "deg_SOFT", "deg_MEDIUM", "deg_HARD", "fuel", "sc_delta"]


def _fit_pairs(pairs: list[tuple[str, pd.DataFrame, int]]) -> dict:
    """Fit the lap model on (race key, lap rows, N) triples. Returns coefficients and per-race bases."""
    keys = [k for k, _, _ in pairs]
    r_index = {k: i for i, k in enumerate(keys)}
    R = len(keys)
    rows, ys = [], []
    for key, lap_rows, n in pairs:
        for rec in lap_rows.itertuples(index=False):
            x = np.zeros(R + len(_NAMES))
            x[r_index[key]] = 1.0
            c = rec.compound
            if c == "SOFT":
                x[R + 0] = 1.0
            elif c == "HARD":
                x[R + 1] = 1.0
            x[R + 2 + COMPOUNDS.index(c)] = float(rec.tyre_age)
            x[R + 6] = float(rec.is_sc)
            rows.append(x)
            # fuel is fixed at a prior: within a stint that starts on lap 1, age equals lap, so fuel
            # (laps remaining) is collinear with age and the race intercept and cannot be measured here
            ys.append(float(rec.lap_time_s) - FUEL_PRIOR_S_PER_LAP * (n - rec.lap))
    X = np.vstack(rows)
    y = np.asarray(ys)
    beta = _huber(X, y)
    coef = dict(zip(_NAMES, beta[R:].tolist()))
    coef["fuel"] = FUEL_PRIOR_S_PER_LAP
    bases = {k: float(beta[i]) for k, i in r_index.items()}
    return {"coef": coef, "race_base": bases, "n_laps": int(len(y))}


def _stops(df: pd.DataFrame, n: int) -> list[float]:
    """Pit loss per stop (s) for one race. Excludes stops on SC/VSC laps and stops on the final lap."""
    green = _lap_rows(df)
    green = green[green["is_sc"] == 0.0]
    losses: list[float] = []
    stops = df[df["pit_in"].astype(bool) & (df["lap"] < n)]
    by_key = {(r.driver, int(r.lap)): float(r.lap_time_s) for r in df.itertuples(index=False)}
    for s in stops.itertuples(index=False):
        if "SC" in str(s.track_status) or any(ch in SC_CODES for ch in str(s.track_status)):
            continue
        lap_in = by_key.get((s.driver, int(s.lap)))
        lap_out = by_key.get((s.driver, int(s.lap) + 1))
        if lap_in is None or lap_out is None or not (math.isfinite(lap_in) and math.isfinite(lap_out)):
            continue
        near = green[(green["lap"] - int(s.lap)).abs() <= 5]["lap_time_s"]
        if len(near) < 3:
            continue
        losses.append(lap_in + lap_out - 2.0 * float(near.median()))
    return losses


def _est(value, lo, hi, se, label, sources, n, method) -> dict:
    return {
        "value": _f(value),
        "lo": _f(lo),
        "hi": _f(hi),
        "se": _f(se),
        "label": label,
        "source_races": list(sources),
        "n": int(n),
        "method": method,
    }


def _f(x):
    return None if x is None or not math.isfinite(float(x)) else round(float(x), 5)


def _pct(xs: np.ndarray) -> tuple[float, float, float]:
    return float(np.percentile(xs, 2.5)), float(np.percentile(xs, 97.5)), float(np.std(xs, ddof=1))


def _wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def calibrate_group(
    group: str,
    races: dict[str, tuple[pd.DataFrame, int]],
    fit_ids: list[str],
    label: str,
    rng: np.random.Generator,
) -> dict:
    """Calibrated coefficients for one group of fit-year races (one circuit, or all circuits pooled)."""
    fit_ids = [r for r in fit_ids if r in races]
    pairs = [(r, _lap_rows(races[r][0]), races[r][1]) for r in fit_ids]
    point = _fit_pairs(pairs)
    boots: dict[str, list[float]] = {k: [] for k in _NAMES}
    base_means: list[float] = []
    for _ in range(N_BOOT if len(pairs) > 1 else 0):
        pick = rng.integers(0, len(pairs), len(pairs))
        sample = [(f"{pairs[i][0]}#{j}", pairs[i][1], pairs[i][2]) for j, i in enumerate(pick)]
        fit = _fit_pairs(sample)
        for k in _NAMES:
            boots[k].append(fit["coef"][k])
        base_means.append(float(np.mean(list(fit["race_base"].values()))))

    def coef_est(name: str, value: float) -> dict:
        xs = np.asarray(boots[name]) if boots[name] else None
        if xs is None or len(xs) < 2:
            return _est(value, None, None, None, label, fit_ids, len(fit_ids), "fit, no bootstrap (one race)")
        lo, hi, se = _pct(xs)
        return _est(value, lo, hi, se, label, fit_ids, len(fit_ids), f"Huber IRLS, race bootstrap B={len(xs)}")

    out: dict = {"label": label, "fit_races": fit_ids, "n_fit_races": len(fit_ids), "n_lap_rows": point["n_laps"]}
    out["offsets_s"] = {
        "SOFT": coef_est("off_SOFT", point["coef"]["off_SOFT"]),
        "MEDIUM": _est(0.0, None, None, None, label, fit_ids, len(fit_ids), "reference compound"),
        "HARD": coef_est("off_HARD", point["coef"]["off_HARD"]),
    }
    out["deg_s_per_lap"] = {c: coef_est(f"deg_{c}", point["coef"][f"deg_{c}"]) for c in COMPOUNDS}
    out["fuel_s_per_lap"] = _est(FUEL_PRIOR_S_PER_LAP, None, None, None, "ASSUMED", fit_ids, len(fit_ids),
                                 "fixed prior, not measured (collinear with tyre age in these data)")
    out["sc_lap_delta_s"] = coef_est("sc_delta", point["coef"]["sc_delta"])
    base_v = float(np.mean(list(point["race_base"].values())))
    if len(base_means) > 1:
        lo, hi, se = _pct(np.asarray(base_means))
        out["base_lap_s"] = _est(base_v, lo, hi, se, label, fit_ids, len(fit_ids), "mean race intercept")
    else:
        out["base_lap_s"] = _est(base_v, None, None, None, label, fit_ids, len(fit_ids), "mean race intercept")

    stops, stop_src = [], []
    for r in fit_ids:
        s = _stops(races[r][0], races[r][1])
        stops += s
        stop_src += [r] * len(s)
    if stops:
        arr = np.asarray(stops)
        med = float(np.median(arr))
        meds = [float(np.median(arr[rng.integers(0, len(arr), len(arr))])) for _ in range(N_BOOT_STOPS)]
        lo, hi, se = _pct(np.asarray(meds))
        out["pit_loss_s"] = _est(med, lo, hi, se, label, sorted(set(stop_src)), len(stops),
                                 f"median per-stop loss, bootstrap over stops B={N_BOOT_STOPS}")
    else:
        out["pit_loss_s"] = _est(None, None, None, None, label, fit_ids, 0, "no clean stops")

    k_sc = 0
    n_obs = 0
    for r in fit_ids:
        df = races[r][0]
        st = df["track_status"]
        n_obs += len(st)
        k_sc += int(st.map(lambda s: any(ch in SC_CODES for ch in s)).sum())
    lo, hi = _wilson(k_sc, n_obs)
    rate = k_sc / n_obs if n_obs else None
    out["sc_rate_per_lap"] = _est(rate, lo, hi, None, label, fit_ids, n_obs,
                                  f"SC/VSC laps {k_sc} of {n_obs}, Wilson 95 percent")
    laps = [races[r][1] for r in fit_ids]
    out["laps"] = _est(float(np.median(laps)) if laps else None, min(laps) if laps else None,
                       max(laps) if laps else None, None, label, fit_ids, len(laps), "median race lap count")
    return out


def _validation(circuit_fit: dict, races: dict, valid_ids: list[str], label: str) -> dict | None:
    """Fits the same model on the 2024 races of this circuit alone and compares it with the fit-year values.
    Gives no pass or fail. Shape check: per-race-demeaned RMSE of the fit-year coefficients on 2024 green laps."""
    if not valid_ids:
        return None
    pairs = [(r, _lap_rows(races[r][0]), races[r][1]) for r in valid_ids]
    val = _fit_pairs(pairs)
    comp = {}
    for k in ("fuel", "sc_delta"):
        comp[k] = {"fit": circuit_fit[k if k == "fuel" else "sc_lap_delta_s"]["value"], "y2024": val["coef"][k]}
    for c in COMPOUNDS:
        comp[f"deg_{c}"] = {"fit": circuit_fit["deg_s_per_lap"][c]["value"], "y2024": val["coef"][f"deg_{c}"]}
    res = []
    for key, lap_rows, n in pairs:
        X = []
        y = []
        for rec in lap_rows.itertuples(index=False):
            off = {"SOFT": circuit_fit["offsets_s"]["SOFT"]["value"], "MEDIUM": 0.0,
                   "HARD": circuit_fit["offsets_s"]["HARD"]["value"]}[rec.compound]
            deg = circuit_fit["deg_s_per_lap"][rec.compound]["value"]
            pred = off + deg * rec.tyre_age + circuit_fit["fuel_s_per_lap"]["value"] * (n - rec.lap)
            pred += circuit_fit["sc_lap_delta_s"]["value"] * rec.is_sc
            X.append(pred)
            y.append(rec.lap_time_s)
        X = np.asarray(X)
        y = np.asarray(y)
        res.append(y - X - np.mean(y - X))  # per-race intercept removed (its own mean)
    rmse = float(np.sqrt(np.mean(np.concatenate(res) ** 2))) if res else None
    return {"label": label, "valid_races": valid_ids, "coef_2024_alone_vs_fit": comp,
            "shape_rmse_s_after_race_intercept": _f(rmse)}


def calibrate(clean_root: Path, race_ids: list[str] | None = None, seed: int = 0) -> dict:
    """Full calibration. Returns the JSON-ready document (see SCHEMA)."""
    clean_root = Path(clean_root)
    ids = list(race_ids) if race_ids is not None else discover(clean_root)
    fit_ids, valid_ids = split_ids(ids)
    if not fit_ids:
        raise RuntimeError("no fit-year (2022 or 2023) races built: nothing to calibrate")
    races = {r: load_race(clean_root, r) for r in ids}
    rng = np.random.default_rng(seed)

    circuits: dict[str, dict] = {}
    by_circuit: dict[str, list[str]] = {}
    for r in fit_ids:
        by_circuit.setdefault(circuit_of(r), []).append(r)
    pooled = calibrate_group("ALL", races, fit_ids, "POOLED", rng)
    for circ in sorted(by_circuit):
        own = by_circuit[circ]
        if len(own) >= 2:
            cal = calibrate_group(circ, races, own, "MEASURED", rng)
        else:
            cal = dict(pooled)
            cal["fit_races"] = own
            cal["label"] = "POOLED"
            cal["pooled_from_all_circuits"] = True
            cal["note"] = f"{len(own)} fit-year race(s) at this circuit: pooled estimates used, labelled POOLED"
        cal["validation_2024"] = _validation(cal, races, [r for r in valid_ids if circuit_of(r) == circ], "MEASURED_2024")
        circuits[circ] = cal

    return {
        "schema": SCHEMA,
        "status": "MODELLED/EXPERIMENTAL",
        "fit_years": list(FIT_YEARS),
        "valid_years": list(VALID_YEARS),
        "fit_races": fit_ids,
        "valid_races": valid_ids,
        "split_check": "parc.learn.train.check_disjoint on race ids, plus year guard (2022 to 2024 only)",
        "pooled_all_circuits": pooled,
        "circuits": circuits,
        "coef_names": _NAMES,
        "notes": [
            "Lap model is per-compound linear in tyre age, linear in laps remaining, Huber-robust.",
            "Compound offsets assume SOFT, MEDIUM and HARD have the same meaning across 2022 to 2024 (they do not, "
            "C-numbers shift by year and race); treat offsets as an approximation.",
            "Pit loss is an approximation from in-lap plus out-lap minus two green laps.",
            "Driver-level and car-level pace differences are absorbed by nothing in this model except the race intercept.",
        ],
    }


def write(doc: dict, out_path: Path) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    out_path.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")

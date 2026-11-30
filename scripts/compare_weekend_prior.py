"""The frozen comparison of the weekend prior (PLAN_TRACK_A.md A2b; docs/COMPARISON_RULE.md).

    uv run --extra track-a python scripts/compare_weekend_prior.py            (the real run)
    uv run --extra track-a python scripts/compare_weekend_prior.py --smoke ...  (a test of the harness)

For every eligible race of 2022 to 2024 that has practice or sprint long runs, and each of the three
variants (`off`, `best_session`, `all_sessions`), it scores the cuts after laps 5, 10 and 15 on
rest-of-stint lap-time error (against the real laps) and stop-lap regret (by our own simulator,
circular), with a fixed seed, the same seed for every variant (common random numbers) and at least
1000 runs per what-if. It writes a per-race table, a pooled table, `mc_se` beside every regret and
the decision (default ON only if the rule is met) as JSON and Markdown under `outputs/`.

**The harness is `ex_post`.** It reads the real laps after each cut to score a variant, and reads
them in two named places only: `ex_post_actual_laps` (the store at the final cut) and
`expost.actual_rival_strategies` (the real stops). The prediction it scores is `ex_ante`: the fit
and the simulator input of `parc.strategy.fitting` at the cut, which read the rows visible at the cut
and the weekend sessions only. Nothing in `src/parc/strategy` reads anything new for this script.

**2025 is never opened** (D48): every race id passes `assert_build_race` before the clean folder is
looked at, and races are discovered from the 2022 to 2024 configuration files only.

The variant is set on a copy of the config object (`model_copy`), never by editing
`config/strategy.yaml`; the script never changes the default, it writes what the rule says.
The pure metric functions are in `scripts/weekend_prior_metrics.py`.
"""

from __future__ import annotations

import os

# one thread per process, set before numpy loads, so N shards do not oversubscribe the cores
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from collections import Counter  # noqa: E402
from collections.abc import Callable, Mapping, Sequence  # noqa: E402
from dataclasses import asdict, dataclass, field  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import weekend_prior_metrics as wm  # noqa: E402
import yaml  # noqa: E402

from parc.core import Cut  # noqa: E402
from parc.data.models import RaceConfig  # noqa: E402
from parc.data.store import RaceStore  # noqa: E402
from parc.features import gap_ahead_s, is_clean_lap, long_runs  # noqa: E402
from parc.strategy import expost, fitting, sim  # noqa: E402
from parc.strategy.baseline import BaselineBackend  # noqa: E402
from parc.strategy.config import StrategyConfig, load_strategy_config  # noqa: E402
from parc.strategy.weekend import PACE_ROLES  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RULE_FILE = ROOT / "docs" / "COMPARISON_RULE.md"
CONFIG_DIR = ROOT / "config" / "races"  # the real run's races: every one configured here, 2022-2024
DEFAULT_CLEAN_ROOT = ROOT / "data" / "clean"
CONFIG_SEED = 42  # config/strategy.yaml's what_if seed; a real run uses it
HARNESS_FILES = (Path(__file__).resolve(), Path(wm.__file__).resolve())


def harness_code_version() -> str:
    """A version string of the harness: the SHA-256 of the two script files, so a resumed per-race
    file is reused only by the same code."""
    h = hashlib.sha256()
    for p in HARNESS_FILES:
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def rule_sha256() -> str | None:
    return hashlib.sha256(RULE_FILE.read_bytes()).hexdigest() if RULE_FILE.is_file() else None


# ---- configuration of a run ---------------------------------------------------------------------


@dataclass(frozen=True)
class CompareConfig:
    """What a run does. A real run is the rule exactly: three variants, cuts 5, 10 and 15, at least
    1000 runs, the first ten of the start order. Anything else is a smoke run (`smoke=True`): it tests the harness, is
    marked as such in its report and cannot change the default."""

    clean_root: Path
    out_dir: Path
    race_ids: tuple[str, ...]
    n_runs: int = wm.MIN_RUNS
    seed: int = 42
    cuts: tuple[int, ...] = wm.CUTS
    variants: tuple[str, ...] = wm.VARIANTS
    drivers: tuple[str, ...] | None = None  # smoke only: score these drivers only
    max_drivers: int = wm.MAX_DRIVERS  # the first N of the start order; a real run uses 10
    smoke: bool = False
    resume: bool = False
    shard: tuple[int, int] | None = (
        None  # (I, N): score races with index % N == I; not fingerprinted
    )

    def validate(self) -> None:
        for rid in self.race_ids:
            wm.assert_build_race(rid)
        if wm.REFERENCE_VARIANT not in self.variants or len(set(self.variants)) != len(
            self.variants
        ):
            raise ValueError("the variants include off, once each")
        unknown = set(self.variants) - set(wm.VARIANTS)
        if unknown:
            raise ValueError(f"unknown variants {sorted(unknown)}")
        if self.n_runs < 1:
            raise ValueError("n_runs is at least 1")
        if self.max_drivers < 1:
            raise ValueError("max_drivers is at least 1")
        if self.shard is not None:
            i, n = self.shard
            if n < 1 or not 0 <= i < n:
                raise ValueError(f"shard {i}/{n}: need 0 <= I < N")
        if not self.smoke:
            if self.n_runs < wm.MIN_RUNS:
                raise ValueError(
                    f"n_runs {self.n_runs} is below the rule's {wm.MIN_RUNS}: pass smoke=True "
                    "(--smoke) for a harness test, which cannot decide"
                )
            if tuple(self.cuts) != wm.CUTS or tuple(self.variants) != wm.VARIANTS:
                raise ValueError("a real run uses the rule's cuts and variants; use --smoke")
            if self.drivers is not None:
                raise ValueError("a real run scores the rule's drivers only; use --smoke")
            if self.max_drivers != wm.MAX_DRIVERS:
                raise ValueError(f"a real run uses max_drivers={wm.MAX_DRIVERS}; use --smoke")
            if self.seed != CONFIG_SEED:
                raise ValueError(f"a real run uses the config seed {CONFIG_SEED}; use --smoke")
            if Path(self.clean_root).resolve() != DEFAULT_CLEAN_ROOT.resolve():
                raise ValueError(f"a real run reads {DEFAULT_CLEAN_ROOT} only; use --smoke")
            if list(self.race_ids) != configured_race_ids(CONFIG_DIR):
                raise ValueError(
                    "a real run scores every configured race of 2022 to 2024, in calendar order "
                    "(no subset, no extra); use --smoke"
                )

    def fingerprint(self) -> dict:
        return {
            "rule_sha256": rule_sha256(),
            "code_version": harness_code_version(),
            "clean_root": str(Path(self.clean_root).resolve()),
            "n_runs": self.n_runs,
            "seed": self.seed,
            "cuts": list(self.cuts),
            "variants": list(self.variants),
            "drivers": list(self.drivers) if self.drivers else None,
            "max_drivers": self.max_drivers,
            "smoke": self.smoke,
        }


# ---- which races --------------------------------------------------------------------------------


def configured_race_ids(config_dir: Path) -> list[str]:
    """The race ids of config/races for 2022 to 2024, in calendar order. Only those years' files are
    read, so the 2025 file is never opened."""
    races: list[RaceConfig] = []
    for year in wm.BUILD_YEARS:
        path = Path(config_dir) / f"{year}.yaml"
        if not path.is_file():
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        races.extend(RaceConfig(**e) for e in data.get("races", []))
    return [r.race_id for r in sorted(races, key=lambda r: (r.year, r.round))]


def _n_pace_long_runs(store: RaceStore, cfg: StrategyConfig) -> int:
    """Long runs of the practice and sprint sessions (qualifying is never pace), by the same
    thresholds the weekend prior uses."""
    wl = store.weekend_table("weekend_laps", Cut(race_id=store.race_id, lap=0))
    wl = wl[wl["role"].isin(PACE_ROLES)] if "role" in wl.columns else wl.iloc[0:0]
    return int(len(long_runs(wl, cfg.weekend_params.long_runs))) if len(wl) else 0


def discover_races(
    clean_root: Path, race_ids: Sequence[str], cfg: StrategyConfig
) -> tuple[list[str], list[wm.Excluded]]:
    """(races to run, races excluded with their reason) among `race_ids`. A race is run when its
    clean table exists, its eligibility is ok and it has a practice or sprint long run. Raises
    `HoldoutRefused` for an id outside 2022 to 2024 before any folder is looked at."""
    for rid in race_ids:
        wm.assert_build_race(rid)
    run: list[str] = []
    excluded: list[wm.Excluded] = []
    for rid in race_ids:
        root = Path(clean_root) / rid
        if not (root / "manifest.json").is_file() or not (root / "eligibility.json").is_file():
            excluded.append(wm.Excluded(rid, "no clean table (refused at coverage, or not built)"))
            continue
        store = RaceStore(root)
        if store.eligibility != "ok":
            excluded.append(wm.Excluded(rid, f"refused: {store.eligibility}"))
            continue
        try:
            n = _n_pace_long_runs(store, cfg)
        except FileNotFoundError:
            excluded.append(wm.Excluded(rid, "no weekend laps table"))
            continue
        if n == 0:
            excluded.append(wm.Excluded(rid, "no practice or sprint long run"))
            continue
        run.append(rid)
    return run, excluded


# ---- which drivers ------------------------------------------------------------------------------


def start_order_drivers(store: RaceStore, cut_lap: int, max_drivers: int) -> list[str]:
    """The first `max_drivers` drivers of the start order, ex_ante, for every variant and cut. The
    clean tables hold no starting grid, so it is the lap-1 order: ascending lap-1 end time among the
    `laps` rows visible at `Cut(race_id, cut_lap)` (the first cut). Nothing but lap-1 rows is used,
    so what happens after the cut cannot change it."""
    laps = store.table("laps", Cut(race_id=store.race_id, lap=cut_lap))
    first = laps[laps["lap"].astype(int) == 1].dropna(subset=["lap_end_s"])
    return wm.top_by_start_order(
        dict(zip(first["driver"], first["lap_end_s"], strict=True)), max_drivers
    )


# ---- the real race, ex_post ---------------------------------------------------------------------


def ex_post_actual_laps(store: RaceStore, cfg: StrategyConfig) -> pd.DataFrame:
    """ex_post, hindsight: the race's laps at the final cut `Cut(race_id, total_laps)` with their
    clean flag (`parc.features.is_clean_lap`, the fit's own definition and gap threshold). Columns:
    driver, lap, lap_time_s, clean. Never call it from ex_ante code."""
    cut = Cut(race_id=store.race_id, lap=store.total_laps)
    laps = store.table("laps", cut)
    race_control = store.table("race_control", cut)
    weather = store.table("weather", cut)
    laps = laps.assign(lap=laps["lap"].astype(int)).sort_values(["driver", "lap"], kind="stable")
    laps = laps.reset_index(drop=True)
    laps["gap_ahead_s"] = gap_ahead_s(laps)
    laps["clean"] = is_clean_lap(laps, race_control, weather, cfg.fit.gap_threshold_s)
    return laps[["driver", "lap", "lap_time_s", "clean"]]


# ---- one race -----------------------------------------------------------------------------------


@dataclass
class RaceResult:
    race_id: str
    total_laps: int
    records: list[wm.DriverCut]
    dropped: dict[str, int]
    weekend_coefficients: dict[str, list[str]]  # per variant: coefficients the weekend sets
    start_subset: list[str] = field(default_factory=list)  # the drivers scored, in start order

    def to_dict(self) -> dict:
        return {
            "race_id": self.race_id,
            "total_laps": self.total_laps,
            "records": [r.to_dict() for r in self.records],
            "dropped": self.dropped,
            "weekend_coefficients": self.weekend_coefficients,
            "start_subset": self.start_subset,
        }

    @staticmethod
    def from_dict(d: Mapping) -> RaceResult:
        return RaceResult(
            race_id=d["race_id"],
            total_laps=int(d["total_laps"]),
            records=[wm.DriverCut.from_dict(r) for r in d["records"]],
            dropped=dict(d["dropped"]),
            weekend_coefficients={k: list(v) for k, v in d["weekend_coefficients"].items()},
            start_subset=list(d.get("start_subset", [])),
        )


def _recommendation(result) -> wm.Recommendation:
    a = result.alt_action
    if a.pit_laps:
        return wm.Recommendation(int(a.pit_laps[0]), str(a.compounds[0]), len(a.pit_laps))
    return wm.Recommendation(None, None, 0)


def _unavailable(res, who: str) -> str:
    """A drop reason for a what-if that is not ok. A run over the enumeration budget is its own
    reason (wall-clock dependent), apart from every other failure. No colon: the caller keeps the
    text before the first one."""
    text = res.reason or str(res.refusal)
    if "_OverBudget" in text:
        return f"what_if_timeout (enumeration budget exceeded, {who})"
    return f"what_if_unavailable ({who}): {text[:80]}"


def _score_regrets(
    backends: Mapping[str, BaselineBackend],
    race_id: str,
    driver: str,
    cut: int,
    n_runs: int,
    seed: int,
) -> tuple[dict[str, wm.Recommendation], dict[str, tuple[float, float]]] | str:
    """The recommendation of each variant and its (regret, mc_se), or a drop reason. Each variant's
    unconstrained what-if gives its recommendation and `best_m`; the other variants' simulators
    score it with a what-if constrained to that first stop and stop count (cached, and skipped
    where the recommendation is the simulator's own)."""
    variants = tuple(backends)
    own: dict[str, object] = {}
    for v in variants:
        res = backends[v].run_what_if(race_id, driver, cut, None, None, None, n_runs, seed)
        if res.status != "ok":
            return _unavailable(res, v)
        own[v] = res
    recs = {v: _recommendation(own[v]) for v in variants}
    best = {v: float(own[v].alt_exp_pts.value) for v in variants}
    cache: dict[tuple[str, wm.Recommendation], tuple[float, float]] = {}
    out: dict[str, tuple[float, float]] = {}
    for v in variants:
        rec = recs[v]
        pts: dict[str, float] = {}
        se: dict[str, float] = {}
        for m in variants:
            if recs[m] == rec:
                pts[m], se[m] = best[m], 0.0
                continue
            key = (m, rec)
            if key not in cache:
                lap, comp = (rec.lap, rec.compound) if rec.stops else (None, None)
                res = backends[m].run_what_if(
                    race_id, driver, cut, lap, comp, rec.stops, n_runs, seed
                )
                if res.status != "ok":
                    return _unavailable(res, f"{m} scoring {v}'s stop")
                cache[key] = (float(res.alt_exp_pts.value), float(res.mc_se.value))
            pts[m], se[m] = cache[key]
        out[v] = (wm.cross_regret(best, pts), wm.regret_mc_se(se))
    return recs, out


def score_race(
    race_id: str,
    cfg: CompareConfig,
    base: StrategyConfig,
    log: Callable[[str], None] = lambda s: None,
) -> RaceResult:
    """Every driver-cut of one race under every variant. Raises `HoldoutRefused` for a 2025 race
    before it reads anything."""
    wm.assert_build_race(race_id)
    root = Path(cfg.clean_root)
    store = RaceStore(root / race_id)
    cfgs = {v: base.model_copy(update={"weekend_prior": v}) for v in cfg.variants}
    backends = {v: BaselineBackend(store, cfgs[v]) for v in cfg.variants}

    real = ex_post_actual_laps(store, base)
    by_driver = {d: g for d, g in real.groupby("driver", sort=True)}
    stops = expost.actual_rival_strategies(store, list(by_driver))

    # the subset is fixed once per race, from the lap-1 order at the first cut: the same drivers
    # for every variant and cut; a driver who then drops is counted, never replaced
    first_cut = min(cfg.cuts)
    subset = (
        start_order_drivers(store, first_cut, cfg.max_drivers)
        if first_cut < store.total_laps
        else []
    )
    # every drop is counted per driver-cut (a failing cut drops the whole subset at it), under all
    # variants at once: a driver-cut is scored under every variant or under none
    n_cut_subset = len([d for d in subset if cfg.drivers is None or d in cfg.drivers])
    dropped: Counter[str] = Counter()
    weekend_coefficients: dict[str, list[str]] = {}
    records: list[wm.DriverCut] = []
    for cut in cfg.cuts:
        if cut >= store.total_laps:
            if n_cut_subset:
                dropped[f"cut {cut} not before the flag"] += n_cut_subset
            continue
        fits: dict = {}
        fit_failure = None
        for v in cfg.variants:
            try:
                fits[v] = fitting.fit_at_cut(store, cfgs[v], cut, history_root=root)
            except Exception as e:  # noqa: BLE001 - one bad cut must not hide the others
                fit_failure = f"fit failed at cut {cut} ({v}) {type(e).__name__}"
                break
        if fit_failure is not None:
            if n_cut_subset:
                dropped[fit_failure] += n_cut_subset
            continue
        if not weekend_coefficients:
            weekend_coefficients = {
                v: sorted(n for n, s in f.prior_sources.items() if s.startswith("weekend"))
                for v, f in fits.items()
            }
        fitted = set(fits[wm.REFERENCE_VARIANT].drivers)
        for driver in subset:
            if cfg.drivers is not None and driver not in cfg.drivers:
                continue
            if driver not in fitted:
                dropped["driver not in the fit at the cut"] += 1
                continue
            if driver not in by_driver:
                dropped["driver has no real lap"] += 1
                continue
            reason = None
            specs: dict[str, sim.SimSpec] = {}
            for v in cfg.variants:
                try:
                    specs[v] = fitting.build_sim_spec(store, cfgs[v], fits[v], driver, cut)
                except (fitting.DriverNotRunning, fitting.TyreUnknownAtCut) as e:
                    reason = f"{type(e).__name__} ({v})"
                    break
                except Exception as e:  # noqa: BLE001
                    reason = f"spec error {type(e).__name__} ({v})"
                    break
            if reason is not None:
                dropped[reason] += 1
                continue
            g = by_driver[driver]
            end = wm.stint_end_lap(stops[driver].pit_laps, cut, int(g["lap"].max()))
            laps, times = wm.select_scored_laps(g["lap"], g["lap_time_s"], g["clean"], cut, end)
            if not wm.included(len(laps)):
                dropped[f"fewer than {wm.MIN_SCORED_LAPS} clean green laps left in the stint"] += 1
                continue
            regrets = _score_regrets(backends, race_id, driver, cut, cfg.n_runs, cfg.seed)
            if isinstance(regrets, str):
                dropped[regrets.split(":")[0]] += 1
                continue
            recs, regret = regrets
            scores: dict[str, wm.VariantScore] = {}
            for v in cfg.variants:
                spec = specs[v]
                lay = sim.theta_layout(spec.n_rivals, spec.n_compounds)
                th, tc = spec.theta_mean, spec.target_compound
                err = wm.score_stint(
                    b=float(th[lay.b.start]),
                    o=float(th[lay.o.start + tc]),
                    k=float(th[lay.k.start + tc]),
                    f=float(th[lay.f]),
                    age_next=float(spec.target_age_next_lap),
                    fuel_next=float(spec.fuel_laps_next),
                    laps=laps,
                    times_s=times,
                    cut=cut,
                )
                rec = recs[v]
                scores[v] = wm.VariantScore(
                    signed_s=err.signed_s,
                    absolute_s=err.absolute_s,
                    n_laps=err.n_laps,
                    regret_pts=regret[v][0],
                    regret_mc_se=regret[v][1],
                    rec_lap=rec.lap,
                    rec_compound=rec.compound,
                    rec_stops=rec.stops,
                )
            records.append(wm.DriverCut(race_id, driver, cut, scores))
        log(f"  {race_id} cut {cut}: {len(records)} driver-cuts so far")
    return RaceResult(
        race_id, store.total_laps, records, dict(dropped), weekend_coefficients, list(subset)
    )


# ---- the report ---------------------------------------------------------------------------------


def _jsonable(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(f"{type(o).__name__} is not JSON serialisable")


def _summary_dict(s: wm.Summary | None) -> dict | None:
    return None if s is None else asdict(s)


def build_report(
    cfg: CompareConfig,
    results: Sequence[RaceResult],
    excluded: Sequence[wm.Excluded],
) -> dict:
    """The full report as a JSON-ready dict. Pure over its inputs."""
    records = [r for res in results for r in res.records]
    variants = cfg.variants
    pooled_all = wm.pooled(records, variants)
    decision = wm.decide(pooled_all, decidable=not cfg.smoke and cfg.n_runs >= wm.MIN_RUNS)
    dropped: Counter[str] = Counter()
    for res in results:
        dropped.update(res.dropped)
    return {
        "smoke": cfg.smoke,
        "start_subsets": {res.race_id: res.start_subset for res in results},
        "config": cfg.fingerprint(),
        "rule_file": "docs/COMPARISON_RULE.md",
        "rule_sha256": rule_sha256(),
        "code_version": harness_code_version(),
        "caveats": {
            "lap_time_error": "The only check against real data in this comparison: the model's "
            "clean green lap times from the cut to the end of the stint, against the real laps.",
            "regret": "Scored by our own simulators and circular: it says whether a variant "
            "changes the recommendation, not whether the change is right. Never validation.",
        },
        "races_run": [res.race_id for res in results],
        "races_excluded": [asdict(e) for e in excluded],
        "n_driver_cuts": len(records),
        "dropped": dict(dropped),
        "dropped_timeouts": sum(n for k, n in dropped.items() if k.startswith("what_if_timeout")),
        "pooled": {v: _summary_dict(s) for v, s in pooled_all.items()},
        "pooled_by_cut": {
            str(c): {v: _summary_dict(s) for v, s in d.items()}
            for c, d in wm.per_cut(records, variants).items()
        },
        "per_race": {
            race: {v: _summary_dict(s) for v, s in d.items()}
            for race, d in wm.per_race(records, variants).items()
        },
        "weekend_coefficients": {res.race_id: res.weekend_coefficients for res in results},
        "dropped_by_race": {res.race_id: res.dropped for res in results},
        "paired_vs_off": {
            v: (lambda p: None if p is None else asdict(p))(wm.paired_difference(records, v))
            for v in variants
            if v != wm.REFERENCE_VARIANT
        },
        "decision": {
            "default": decision.default,
            "reason": decision.reason,
            "verdicts": {v: asdict(x) for v, x in decision.verdicts.items()},
            "tolerance_pts": wm.REGRET_TOLERANCE_PTS,
        },
        "driver_cuts": [r.to_dict() for r in records],
    }


def _f(x: float | None, nd: int = 3) -> str:
    return "-" if x is None else f"{x:.{nd}f}"


def _table(rows: list[list[str]], header: list[str]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def _summary_rows(
    label: str, by_variant: Mapping[str, Mapping | None], variants
) -> list[list[str]]:
    rows = []
    for v in variants:
        s = by_variant.get(v)
        if s is None:
            rows.append([label, v, "0", "-", "-", "-", "-", "-"])
            continue
        rows.append(
            [
                label,
                v,
                str(s["n"]),
                _f(s["mean_signed_s"]),
                f"{_f(s['mean_abs_s'])} (se {_f(s['abs_spread_se'])})",
                f"{_f(s['mean_regret_pts'])}",
                _f(s["regret_mc_se"]),
                _f(s["regret_spread_se"]),
            ]
        )
    return rows


def render_markdown(report: Mapping) -> str:
    """The report as Markdown: real-data accuracy first, then the circular regret, then the
    decision, then what was excluded or dropped."""
    variants = list(report["config"]["variants"])
    L: list[str] = ["# Weekend prior comparison (A2b)", ""]
    if report["smoke"]:
        L += [
            "> **SMOKE RUN.** Not the rule's run (fewer runs, other cuts, a driver filter or other "
            "variants): it tests the harness and cannot change the default.",
            "",
        ]
    c = report["config"]
    L += [
        f"Rule: `{report['rule_file']}` (sha256 `{report['rule_sha256']}`). "
        f"n_runs {c['n_runs']}, seed {c['seed']} (the same for every variant: common random "
        f"numbers), cuts {c['cuts']}, variants {c['variants']}, the first {c['max_drivers']} drivers "
        "of the start order (lap-1 order).",
        f"Races run: {len(report['races_run'])}. Driver-cuts scored: {report['n_driver_cuts']}.",
        "",
        "## Rest-of-stint lap-time error and stop-lap regret",
        "",
        "Accuracy against the real laps comes first (error is model minus real, so positive means "
        "the model is too slow). The regret columns are **scored by our own simulators and are "
        "circular**: they show whether a variant changes the recommendation, not whether the change "
        "is right. `mc_se` is the Monte Carlo part of the regret's standard error, `spread se` the "
        "spread over driver-cuts.",
        "",
        "### Pooled (the unweighted mean of the three per-cut means; this decides)",
        "",
    ]
    header = [
        "scope",
        "variant",
        "driver-cuts",
        "signed error (s)",
        "abs error (s)",
        "regret (pts)",
        "regret mc_se",
        "regret spread se",
    ]
    L += _table(_summary_rows("pooled", report["pooled"], variants), header) + [""]
    L += ["### Paired difference to off (same driver-cuts; context, does not decide)", ""]
    rows = []
    for v, p in report["paired_vs_off"].items():
        if p is None:
            rows.append([v, "0", "-", "-", "-", "-", "-"])
        else:
            rows.append(
                [
                    v,
                    str(p["n"]),
                    f"{_f(p['d_abs_s'])} (se {_f(p['d_abs_se'])})",
                    f"{_f(p['d_regret_pts'])} (se {_f(p['d_regret_se'])})",
                    str(p["n_rec_changed"]),
                ]
            )
    L += _table(
        rows,
        [
            "variant",
            "driver-cuts",
            "abs error minus off (s)",
            "regret minus off (pts)",
            "stop differs from off",
        ],
    ) + [""]
    L += ["### Pooled by cut", ""]
    rows = []
    for cut, d in report["pooled_by_cut"].items():
        rows += _summary_rows(f"cut {cut}", d, variants)
    L += _table(rows, header) + [""]
    L += ["### Per race", ""]
    rows = []
    for race, d in report["per_race"].items():
        rows += _summary_rows(race, d, variants)
    L += _table(rows, header) + [""]
    L += [
        "Coefficients the weekend prior sets, per race and variant (a race with no `o_` entry has "
        "wear rates only and no compound offset):",
        "",
    ]
    rows = []
    for race, d in report["weekend_coefficients"].items():
        for v, names in d.items():
            if v != wm.REFERENCE_VARIANT:
                rows.append([race, v, ", ".join(names) or "none"])
    L += _table(rows, ["race", "variant", "weekend prior sets"]) + [""]
    dec = report["decision"]
    L += [
        "## Decision",
        "",
        f"**Default `weekend_prior`: `{dec['default']}`.** {dec['reason']}.",
        "",
        "The rule (docs/COMPARISON_RULE.md, (d)): a variant meets it if its pooled absolute error is "
        f"strictly lower than off's and its pooled regret exceeds off's by at most "
        f"{dec['tolerance_pts']:g} points. This script writes the outcome; a person changes the "
        "default in `config/strategy.yaml`.",
        "",
    ]
    rows = [
        [
            v,
            _f(x["d_abs_s"]),
            _f(x["d_regret_pts"]),
            str(x["abs_lower"]),
            str(x["regret_within"]),
            str(x["meets"]),
        ]
        for v, x in dec["verdicts"].items()
    ]
    if rows:
        L += _table(
            rows,
            [
                "variant",
                "abs error minus off (s)",
                "regret minus off (pts)",
                "abs lower",
                "regret within",
                "meets",
            ],
        ) + [""]
    L += ["## Excluded races", ""]
    if report["races_excluded"]:
        L += _table(
            [[e["race_id"], e["reason"]] for e in report["races_excluded"]], ["race", "reason"]
        )
    else:
        L += ["None."]
    L += [
        "",
        "## Dropped driver-cuts (counted by reason, all races)",
        "",
        "Every count is per driver-cut (a failed fit or a cut at the flag drops the whole subset at "
        "that cut) and applies to all variants alike. Timeouts (`what_if_timeout`, the enumeration "
        "budget exceeded) depend on wall-clock time, so an exact reproduction of the drops is not "
        f"guaranteed. Timeouts in this run: {report['dropped_timeouts']}. The scored laps assume "
        "every lap after the cut is green.",
        "",
    ]
    if report["dropped"]:
        L += _table(
            [[k, str(v)] for k, v in sorted(report["dropped"].items())], ["reason", "count"]
        )
    else:
        L += ["None."]
    return "\n".join(L) + "\n"


# ---- the run ------------------------------------------------------------------------------------


class AggregateRefused(ValueError):
    """An aggregate that cannot be built: a per-race file is missing or from another configuration."""


def _write_atomic(path: Path, text: str) -> None:
    """Write then rename, so a reader (or a crash) never sees a half-written per-race file."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def shard_indices(n_races: int, shard: tuple[int, int] | None) -> list[int]:
    """The indices (in the configured race order) a shard scores: those congruent to I mod N. No
    shard means all. Over I = 0 .. N-1 the shards cover every index exactly once."""
    if shard is None:
        return list(range(n_races))
    i, n = shard
    return [k for k in range(n_races) if k % n == i]


def parse_shard(text: str) -> tuple[int, int]:
    try:
        i, n = (int(x) for x in text.split("/"))
    except ValueError as e:
        raise ValueError(f"--shard wants I/N (for example 0/14), got {text!r}") from e
    if n < 1 or not 0 <= i < n:
        raise ValueError(f"--shard {text}: need 0 <= I < N")
    return i, n


def score_and_save(
    cfg: CompareConfig,
    base: StrategyConfig,
    log: Callable[[str], None] = lambda s: None,
) -> list[str]:
    """Score every race this config covers (all, or its shard) and write one atomic per-race file
    each under `out_dir/races/`: the result, or the exclusion with its reason. Writes no report and
    no decision. Returns the race ids it handled."""
    run_ids, excluded = discover_races(cfg.clean_root, cfg.race_ids, base)
    why = {e.race_id: e.reason for e in excluded}
    out = Path(cfg.out_dir)
    (out / "races").mkdir(parents=True, exist_ok=True)
    fp = cfg.fingerprint()
    mine = [cfg.race_ids[k] for k in shard_indices(len(cfg.race_ids), cfg.shard)]
    for n, rid in enumerate(mine, 1):
        path = out / "races" / f"{rid}.json"
        if rid in why:
            doc = {"config": fp, "excluded": {"race_id": rid, "reason": why[rid]}}
            _write_atomic(path, json.dumps(doc))
            log(f"[{n}/{len(mine)}] {rid}: excluded ({why[rid]})")
            continue
        if cfg.resume and path.is_file():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                saved = {}
            if saved.get("config") == fp and "result" in saved:
                log(f"[{n}/{len(mine)}] {rid}: resumed")
                continue
        t0 = time.perf_counter()
        log(f"[{n}/{len(mine)}] {rid}")
        res = score_race(rid, cfg, base, log)
        _write_atomic(path, json.dumps({"config": fp, "result": res.to_dict()}, default=_jsonable))
        log(f"  {rid}: {len(res.records)} driver-cuts in {time.perf_counter() - t0:.0f} s")
    return mine


def aggregate(cfg: CompareConfig, log: Callable[[str], None] = lambda s: None) -> dict:
    """Read the per-race files of `out_dir/races/` and write `results.json`, `report.md` and the
    decision, exactly as a normal run does. Refuses (`AggregateRefused`) unless EVERY configured race
    has a file (scored, or excluded with its reason) from this same configuration."""
    cfg.validate()
    out = Path(cfg.out_dir)
    fp = cfg.fingerprint()
    missing: list[str] = []
    stale: list[str] = []
    results: list[RaceResult] = []
    excluded: list[wm.Excluded] = []
    for rid in cfg.race_ids:
        path = out / "races" / f"{rid}.json"
        if not path.is_file():
            missing.append(rid)
            continue
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            missing.append(f"{rid} (unreadable)")
            continue
        if saved.get("config") != fp:
            stale.append(rid)
        elif "result" in saved:
            results.append(RaceResult.from_dict(saved["result"]))
        elif "excluded" in saved:
            excluded.append(wm.Excluded(**saved["excluded"]))
        else:
            missing.append(f"{rid} (neither result nor exclusion)")
    if missing:
        raise AggregateRefused(
            f"{len(missing)} configured race(s) have no per-race file: {', '.join(missing)}"
        )
    if stale:
        raise AggregateRefused(
            f"{len(stale)} per-race file(s) are from another configuration (fingerprint "
            f"mismatch): {', '.join(stale)}"
        )
    log(f"aggregating {len(results)} scored and {len(excluded)} excluded races")
    report = build_report(cfg, results, excluded)
    (out / "results.json").write_text(
        json.dumps(report, indent=2, default=_jsonable), encoding="utf-8"
    )
    (out / "report.md").write_text(render_markdown(report), encoding="utf-8")
    return report


def run_comparison(
    cfg: CompareConfig,
    base: StrategyConfig | None = None,
    log: Callable[[str], None] = lambda s: None,
) -> dict:
    """A normal full run: score every race, then aggregate. Writes `results.json` and `report.md`
    under `cfg.out_dir` and returns the report. Per-race results are kept in `out_dir/races/` so a
    run can resume. A sharded config is refused: a shard never decides (use `score_and_save`)."""
    cfg.validate()
    if cfg.shard is not None:
        raise ValueError("a shard writes per-race files only; run --aggregate for the decision")
    base = base if base is not None else load_strategy_config()
    score_and_save(cfg, base, log)
    return aggregate(cfg, log)


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--clean-root", type=Path, default=ROOT / "data" / "clean")
    p.add_argument("--config-dir", type=Path, default=ROOT / "config" / "races")
    p.add_argument("--out-dir", type=Path, default=ROOT / "outputs" / "weekend_prior")
    p.add_argument(
        "--races", nargs="*", help="race ids (2022 to 2024); default: every configured race"
    )
    p.add_argument("--n-runs", type=int, default=wm.MIN_RUNS)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--smoke", action="store_true", help="a harness test: may use fewer runs; cannot decide"
    )
    p.add_argument("--cuts", nargs="*", type=int, help="smoke only")
    p.add_argument("--drivers", nargs="*", help="smoke only: score these drivers only")
    p.add_argument(
        "--max-drivers", type=int, default=wm.MAX_DRIVERS, help="smoke only (default 10)"
    )
    p.add_argument("--resume", action="store_true", help="reuse per-race files of the same config")
    p.add_argument(
        "--shard",
        type=str,
        help="I/N: score only races whose index is I mod N; writes per-race files, no report",
    )
    p.add_argument(
        "--aggregate",
        action="store_true",
        help="read every per-race file in --out-dir and write results.json, report.md, the decision",
    )
    a = p.parse_args(argv)
    if a.shard and a.aggregate:
        p.error("--shard and --aggregate are exclusive")
    try:
        shard = parse_shard(a.shard) if a.shard else None
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    ids = tuple(a.races) if a.races else tuple(configured_race_ids(a.config_dir))
    cfg = CompareConfig(
        clean_root=a.clean_root,
        out_dir=a.out_dir,
        race_ids=ids,
        n_runs=a.n_runs,
        seed=a.seed,
        cuts=tuple(a.cuts) if a.cuts else wm.CUTS,
        drivers=tuple(a.drivers) if a.drivers else None,
        max_drivers=a.max_drivers,
        smoke=a.smoke,
        resume=a.resume,
        shard=shard,
    )
    try:
        cfg.validate()
    except ValueError as e:  # HoldoutRefused is a ValueError
        print(f"refused: {e}", file=sys.stderr)
        return 2

    def log(msg: str) -> None:
        print(msg, file=sys.stderr, flush=True)

    try:
        if shard is not None:
            done = score_and_save(cfg, load_strategy_config(), log)
            log(f"shard {shard[0]}/{shard[1]}: wrote {len(done)} per-race file(s); no decision")
            return 0
        report = aggregate(cfg, log) if a.aggregate else run_comparison(cfg, log=log)
    except AggregateRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report["decision"], indent=2))
    print(f"wrote {cfg.out_dir / 'results.json'} and {cfg.out_dir / 'report.md'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

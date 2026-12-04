"""The pure metric functions of the weekend-prior comparison (docs/COMPARISON_RULE.md, "Metric
definitions"). A2b.

Nothing here reads data, a store or a backend: numbers in, numbers out, so each definition can be
tested on its own. The data loop is `scripts/compare_weekend_prior.py`. The constants are `ASSUMED`
(chosen inputs with no source) and were fixed, with the definitions, before any variant was run.

Sign convention: an error is model minus real, so a positive value is a model that is too slow.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field

import numpy as np

VARIANTS = ("off", "best_session", "all_sessions")
REFERENCE_VARIANT = "off"
CUTS = (5, 10, 15)
BUILD_YEARS = (2022, 2023, 2024)  # 2025 is the holdout, opened only after docs/FREEZE.md (D48)
MIN_RUNS = 1000  # n_runs of every what-if; below it a run is a smoke run and cannot decide
MIN_SCORED_LAPS = 3  # a driver-cut needs this many clean green laps left in its stint
MAX_DRIVERS = 10  # per race: the top ten of the start order (lap-1 order), fixed before any run
REGRET_TOLERANCE_PTS = 0.1  # a variant may raise pooled regret by at most this
_ROUND_DECIMALS = 9  # a regret difference is rounded to this many places before the tolerance test,
# so that a difference of exactly the tolerance meets it despite float rounding (0.6 - 0.5)


class HoldoutRefused(ValueError):
    """A race id of a year outside 2022 to 2024 (2025 is the holdout, D48): refused before any read."""


# ---- the 2025 refusal ---------------------------------------------------------------------------


def race_year(race_id: str) -> int:
    """The year prefix of a race id (`<year>_<circuit>`). Raises `HoldoutRefused` for an id with no
    year prefix, so a malformed id is never read."""
    head = str(race_id).split("_", 1)[0]
    if not head.isdigit() or len(head) != 4:
        raise HoldoutRefused(f"race id {race_id!r} has no four-digit year prefix: refused")
    return int(head)


_RACE_ID = re.compile(r"20(22|23|24)_[a-z0-9_]+")


def assert_build_race(race_id: str) -> int:
    """The race's year, or `HoldoutRefused` for any year outside 2022 to 2024 (2025 is the holdout,
    D48; later years are out of scope) or an id of any other shape (a slash, a backslash, a dot,
    upper case: a path, never a race). Called before anything about the race is read."""
    year = race_year(race_id)
    if not _RACE_ID.fullmatch(str(race_id)):
        raise HoldoutRefused(
            f"race id {race_id!r} is not of the form 20(22|23|24)_<lower-case name>: refused"
        )
    if year not in BUILD_YEARS:
        raise HoldoutRefused(
            f"race {race_id!r} is of {year}: only {BUILD_YEARS} may be read here; 2025 is the "
            "holdout, opened only after docs/FREEZE.md exists (D48)"
        )
    return year


# ---- the driver subset --------------------------------------------------------------------------


def top_by_start_order(lap1_end_s: Mapping[str, float], n: int) -> list[str]:
    """The first `n` drivers of the start order, as the lap-1 order: ascending lap-1 end time, a tie
    to the driver code. A driver with no timed lap 1 is not ranked. The input is read at a cut, so
    the subset is `ex_ante`; it is the same for every variant and every cut."""
    if n < 1:
        raise ValueError("max_drivers is at least 1")
    ranked = sorted(
        (float(t), str(d)) for d, t in lap1_end_s.items() if t is not None and not math.isnan(t)
    )
    return [d for _, d in ranked[:n]]


# ---- (a) rest-of-stint lap-time error -----------------------------------------------------------


def predicted_stint_times(
    *, b: float, o: float, k: float, f: float, age_next: float, fuel_next: float, n: int
) -> np.ndarray:
    """The model's lap time on each of the next `n` laps, every one green and on the current set:
    `b + o + k * (age_next + j) + f * (fuel_next - j)` for j = 0 .. n - 1 (the simulator's
    convention: age grows and fuel falls by one per green lap)."""
    j = np.arange(n, dtype=float)
    return b + o + k * (age_next + j) + f * (fuel_next - j)


def stint_end_lap(pit_laps: Sequence[int], cut: int, last_lap: int) -> int:
    """The last lap of the driver's current stint: the in-lap of the first real stop after the cut,
    else the driver's last lap."""
    later = [int(p) for p in pit_laps if p > cut]
    return min(later) if later else int(last_lap)


def select_scored_laps(
    laps: Sequence[int],
    lap_times_s: Sequence[float],
    clean: Sequence[bool],
    cut: int,
    stint_end: int,
) -> tuple[np.ndarray, np.ndarray]:
    """(lap numbers, lap times) of the laps after the cut, up to and including `stint_end`, that
    are clean and timed."""
    laps_a = np.asarray(laps, dtype=int)
    t = np.asarray(lap_times_s, dtype=float)
    keep = (laps_a > cut) & (laps_a <= stint_end) & np.asarray(clean, dtype=bool) & ~np.isnan(t)
    order = np.argsort(laps_a[keep], kind="stable")
    return laps_a[keep][order], t[keep][order]


def included(n_scored_laps: int, minimum: int = MIN_SCORED_LAPS) -> bool:
    """A driver-cut is scored only with at least `minimum` clean green laps left in its stint."""
    return n_scored_laps >= minimum


@dataclass(frozen=True)
class LapError:
    signed_s: float  # mean of (model - real); positive: the model is too slow
    absolute_s: float  # mean of |model - real|
    n_laps: int


def lap_error(predicted_s: Sequence[float], real_s: Sequence[float]) -> LapError:
    """The signed and absolute mean error of one driver-cut. Raises `ValueError` for different
    lengths or no lap."""
    p = np.asarray(predicted_s, dtype=float)
    r = np.asarray(real_s, dtype=float)
    if p.shape != r.shape:
        raise ValueError(f"{p.size} predicted laps against {r.size} real laps")
    if p.size == 0:
        raise ValueError("a lap error needs at least one lap")
    e = p - r
    return LapError(float(e.mean()), float(np.abs(e).mean()), int(e.size))


def score_stint(
    *,
    b: float,
    o: float,
    k: float,
    f: float,
    age_next: float,
    fuel_next: float,
    laps: Sequence[int],
    times_s: Sequence[float],
    cut: int,
) -> LapError:
    """One driver-cut's error: the prediction for every lap from the cut to the last scored lap
    (all taken as green), read at the scored laps only. The prediction for lap `L` is index
    `L - cut - 1`, so an unclean lap inside the stint (not scored) does not shift the others."""
    laps_a = np.asarray(laps, dtype=int)
    pred = predicted_stint_times(
        b=b, o=o, k=k, f=f, age_next=age_next, fuel_next=fuel_next, n=int(laps_a.max() - cut)
    )
    return lap_error(pred[laps_a - cut - 1], times_s)


# ---- (b) stop-lap regret ------------------------------------------------------------------------


@dataclass(frozen=True)
class Recommendation:
    """A variant's recommended next stop: its lap and compound (None for no further stop) and the
    number of further stops of the plan it starts."""

    lap: int | None
    compound: str | None
    stops: int


def cross_regret(best_pts: Mapping[str, float], rec_pts: Mapping[str, float]) -> float:
    """The regret of one recommendation: the mean over the scoring simulators `m` of
    `max(best_m - pts_m, 0)`, in points. `best_pts[m]` is simulator `m`'s own best plan and
    `rec_pts[m]` its expected points of the recommendation. A negative gap (a tie or rounding) is 0."""
    if set(best_pts) != set(rec_pts) or not best_pts:
        raise ValueError("best and recommendation points need the same, non-empty simulators")
    return float(np.mean([max(best_pts[m] - rec_pts[m], 0.0) for m in sorted(best_pts)]))


def regret_mc_se(se_by_model: Mapping[str, float]) -> float:
    """The Monte Carlo standard error carried beside a regret: the root of the sum of squares of the
    scoring what-ifs' `mc_se` (0 where the recommendation is the simulator's own), divided by the
    number of simulators."""
    if not se_by_model:
        raise ValueError("a regret standard error needs at least one simulator")
    return float(math.sqrt(sum(v * v for v in se_by_model.values())) / len(se_by_model))


# ---- records and aggregation (c) ----------------------------------------------------------------


@dataclass(frozen=True)
class VariantScore:
    """One variant's score at one driver-cut."""

    signed_s: float
    absolute_s: float
    n_laps: int
    regret_pts: float
    regret_mc_se: float
    rec_lap: int | None
    rec_compound: str | None
    rec_stops: int

    @property
    def recommendation(self) -> Recommendation:
        return Recommendation(self.rec_lap, self.rec_compound, self.rec_stops)


@dataclass(frozen=True)
class DriverCut:
    """One driver-cut scored under every variant (the same laps for each)."""

    race_id: str
    driver: str
    cut: int
    scores: Mapping[str, VariantScore] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "race_id": self.race_id,
            "driver": self.driver,
            "cut": self.cut,
            "scores": {v: asdict(s) for v, s in self.scores.items()},
        }

    @staticmethod
    def from_dict(d: Mapping) -> DriverCut:
        return DriverCut(
            race_id=d["race_id"],
            driver=d["driver"],
            cut=int(d["cut"]),
            scores={v: VariantScore(**s) for v, s in d["scores"].items()},
        )


@dataclass(frozen=True)
class Summary:
    """The mean of one variant's scores. For one cut it is the mean over that cut's driver-cuts
    (each equally weighted). Pooled, it is the unweighted mean of the per-cut means, so no cut
    outweighs another whatever its number of driver-cuts; `n` is then the total of driver-cuts.

    `regret_mc_se` is the root of the sum of squares of the driver-cuts' regret `mc_se`, over their
    number (the Monte Carlo part); pooled, the same combination of the per-cut values: the root of
    their sum of squares over the number of cuts. `regret_spread_se` and `abs_spread_se` are the
    standard deviation over driver-cuts divided by the root of their number (the sampling spread),
    combined across cuts the same way."""

    n: int
    mean_signed_s: float
    mean_abs_s: float
    abs_spread_se: float
    mean_regret_pts: float
    regret_mc_se: float
    regret_spread_se: float


def _spread_se(values: np.ndarray) -> float:
    return float(values.std(ddof=1) / math.sqrt(values.size)) if values.size > 1 else 0.0


def _across_cuts_se(per_cut_se: Sequence[float]) -> float:
    """The standard error of an unweighted mean of independent per-cut means."""
    return float(math.sqrt(sum(v * v for v in per_cut_se)) / len(per_cut_se))


def summarise(records: Sequence[DriverCut], variant: str) -> Summary | None:
    """The `variant`'s summary over `records` taken as one group (every driver-cut equally
    weighted: use it for the records of one cut), or None when there is no record."""
    if not records:
        return None
    s = [r.scores[variant] for r in records]
    abs_ = np.array([x.absolute_s for x in s])
    reg = np.array([x.regret_pts for x in s])
    se = np.array([x.regret_mc_se for x in s])
    return Summary(
        n=len(s),
        mean_signed_s=float(np.mean([x.signed_s for x in s])),
        mean_abs_s=float(abs_.mean()),
        abs_spread_se=_spread_se(abs_),
        mean_regret_pts=float(reg.mean()),
        regret_mc_se=float(math.sqrt(float((se**2).sum())) / len(s)),
        regret_spread_se=_spread_se(reg),
    )


def _by_cut(records: Sequence[DriverCut]) -> dict[int, list[DriverCut]]:
    by: dict[int, list[DriverCut]] = defaultdict(list)
    for r in records:
        by[r.cut].append(r)
    return dict(sorted(by.items()))


def summarise_pooled(records: Sequence[DriverCut], variant: str) -> Summary | None:
    """The unweighted mean of the per-cut means of `variant` ("judged on the average across the
    three cuts, so no single cut can decide"): each cut's mean is over its own driver-cuts, and the
    cuts that have at least one driver-cut are averaged with equal weight."""
    groups = _by_cut(records)
    if not groups:
        return None
    parts = [summarise(rs, variant) for rs in groups.values()]
    parts = [p for p in parts if p is not None]
    return Summary(
        n=sum(p.n for p in parts),
        mean_signed_s=float(np.mean([p.mean_signed_s for p in parts])),
        mean_abs_s=float(np.mean([p.mean_abs_s for p in parts])),
        abs_spread_se=_across_cuts_se([p.abs_spread_se for p in parts]),
        mean_regret_pts=float(np.mean([p.mean_regret_pts for p in parts])),
        regret_mc_se=_across_cuts_se([p.regret_mc_se for p in parts]),
        regret_spread_se=_across_cuts_se([p.regret_spread_se for p in parts]),
    )


def pooled(records: Sequence[DriverCut], variants: Iterable[str]) -> dict[str, Summary | None]:
    """The pooled summary of each variant: the unweighted mean of the per-cut means."""
    return {v: summarise_pooled(records, v) for v in variants}


def per_race(
    records: Sequence[DriverCut], variants: Iterable[str]
) -> dict[str, dict[str, Summary | None]]:
    """Each race's summary, with the same weighting as the pool (the mean of its per-cut means)."""
    variants = tuple(variants)
    by: dict[str, list[DriverCut]] = defaultdict(list)
    for r in records:
        by[r.race_id].append(r)
    return {race: pooled(rs, variants) for race, rs in sorted(by.items())}


def per_cut(
    records: Sequence[DriverCut], variants: Iterable[str]
) -> dict[int, dict[str, Summary | None]]:
    """Each cut's summary: the mean over that cut's driver-cuts, across the races."""
    variants = tuple(variants)
    return {cut: {v: summarise(rs, v) for v in variants} for cut, rs in _by_cut(records).items()}


@dataclass(frozen=True)
class PairedDifference:
    """`variant` minus `reference` over the same driver-cuts. Context only: it does not decide."""

    n: int
    d_abs_s: float
    d_abs_se: float
    d_regret_pts: float
    d_regret_se: float
    n_rec_changed: int  # driver-cuts at which the recommended stop differs from the reference's


def paired_difference(
    records: Sequence[DriverCut], variant: str, reference: str = REFERENCE_VARIANT
) -> PairedDifference | None:
    """The paired difference with the pool's weighting: the mean over cuts of each cut's mean
    difference (its standard error combined across cuts); `n_rec_changed` counts all driver-cuts."""
    if not records:
        return None
    means_abs, ses_abs, means_reg, ses_reg = [], [], [], []
    for rs in _by_cut(records).values():
        d_abs = np.array(
            [r.scores[variant].absolute_s - r.scores[reference].absolute_s for r in rs]
        )
        d_reg = np.array(
            [r.scores[variant].regret_pts - r.scores[reference].regret_pts for r in rs]
        )
        means_abs.append(float(d_abs.mean()))
        ses_abs.append(_spread_se(d_abs))
        means_reg.append(float(d_reg.mean()))
        ses_reg.append(_spread_se(d_reg))
    changed = sum(
        r.scores[variant].recommendation != r.scores[reference].recommendation for r in records
    )
    return PairedDifference(
        n=len(records),
        d_abs_s=float(np.mean(means_abs)),
        d_abs_se=_across_cuts_se(ses_abs),
        d_regret_pts=float(np.mean(means_reg)),
        d_regret_se=_across_cuts_se(ses_reg),
        n_rec_changed=int(changed),
    )


# ---- (d) the decision rule ----------------------------------------------------------------------


@dataclass(frozen=True)
class VariantVerdict:
    variant: str
    d_abs_s: float  # pooled mean absolute error minus the reference's (negative: lower)
    d_regret_pts: float  # pooled regret minus the reference's
    abs_lower: bool
    regret_within: bool
    meets: bool


@dataclass(frozen=True)
class Decision:
    default: str  # the variant that becomes the default, `off` when none does
    verdicts: Mapping[str, VariantVerdict]
    reason: str


def decide(
    pooled_by_variant: Mapping[str, Summary | None],
    *,
    tolerance_pts: float = REGRET_TOLERANCE_PTS,
    decidable: bool = True,
) -> Decision:
    """The pooled decision rule of docs/COMPARISON_RULE.md (d).

    A weekend-prior variant meets it when its pooled absolute error is strictly lower than
    `off`'s and its pooled regret exceeds `off`'s by at most `tolerance_pts` (exactly the tolerance
    meets it). Of the variants that meet it the one with the lower absolute error is the default
    (a tie goes to the earlier in `VARIANTS`); if none does the default stays `off`. With
    `decidable=False` (a smoke run) or no driver-cut the default stays `off`."""
    ref = pooled_by_variant.get(REFERENCE_VARIANT)
    if not decidable:
        return Decision(
            REFERENCE_VARIANT,
            {},
            "smoke run (n_runs below the rule's minimum): it cannot change the default",
        )
    if ref is None or ref.n == 0:
        return Decision(REFERENCE_VARIANT, {}, "no included driver-cut: the default stays off")
    verdicts: dict[str, VariantVerdict] = {}
    for v in VARIANTS:
        if v == REFERENCE_VARIANT:
            continue
        s = pooled_by_variant.get(v)
        if s is None:
            continue
        d_abs = s.mean_abs_s - ref.mean_abs_s
        d_reg = s.mean_regret_pts - ref.mean_regret_pts
        lower = d_abs < 0.0
        within = round(d_reg, _ROUND_DECIMALS) <= tolerance_pts
        verdicts[v] = VariantVerdict(v, d_abs, d_reg, lower, within, lower and within)
    meeting = [v for v in VARIANTS if v in verdicts and verdicts[v].meets]
    if not meeting:
        return Decision(
            REFERENCE_VARIANT,
            verdicts,
            "no weekend-prior variant both lowers the pooled absolute error and keeps the pooled "
            f"regret within {tolerance_pts:g} points of off: the switch stays off",
        )
    best = min(meeting, key=lambda v: (verdicts[v].d_abs_s, VARIANTS.index(v)))
    return Decision(
        best,
        verdicts,
        f"{best} lowers the pooled absolute error and keeps the pooled regret within "
        f"{tolerance_pts:g} points of off"
        + (
            " (the other variant also meets the rule; this one has the lower error)"
            if len(meeting) > 1
            else ""
        ),
    )


# ---- excluded races -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Excluded:
    race_id: str
    reason: str

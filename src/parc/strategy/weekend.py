"""The weekend prior (PLAN_TRACK_A.md A2b): wear rates and compound gaps from practice and sprint
long runs, as `INFERRED` priors for the ridge fit, behind the `weekend_prior` switch of
`config/strategy.yaml` (default `off`).

Before the first stops every car is on its first set, so wear and fuel cannot be separated and the
fit runs on `ASSUMED` defaults. A long run from the weekend's practice or sprint, on the same
circuit, tyres and cars, can replace some of those defaults.

**What it reads.** Only the weekend sessions' laps (`RaceStore.weekend_table("weekend_laps", cut)`),
which end before the race starts and so are visible at every cut. It never reads a race row: a
row whose role is `race` is dropped before anything else, so the prior is the same at every cut
and whatever happens in the race (invariant 3). Nothing here reads a real strategy (invariant 4).

**The estimate.** A long run is a stint with enough representative laps (`parc.features.
long_run_laps`). Each long run gets its own intercept, so its fuel load and engine mode, which are
unknown, do not carry over. Only two things carry over:

- the **wear slope** of a compound: the slope of lap time against tyre age, pooled over the
  compound's runs by weighted least squares with a free intercept per run. A practice run burns
  fuel as a race stint does, so the slope is net of the fuel effect; the era fuel effect (`ASSUMED`,
  `fuel.f_prior_s_per_lap`) is added back to give a wear rate in the model of `docs/
  MATHEMATICAL_MODEL.md` 3.1; its sd (`prior_sd.tau_f_s_per_lap`) is added in quadrature to the
  slope's. A compound whose slope plus fuel effect is below `wear_floor_s_per_lap` (track evolution
  or mode noise) gets no wear prior and keeps the A2 default, and `prior_sources` says so;
- the **compound gap** against the reference compound, only where at least one driver has long runs
  on both: the difference of that driver's two intercepts at tyre age zero, in the same session
  where there is one, else across sessions with extra uncertainty (track evolution). An `ASSUMED`
  sd for the fuel or engine-mode difference between a driver's two runs
  (`offset_run_mismatch_sd_s`) is added in quadrature.

Session roles set the weights. The sprint and the practice session with the most long runs count
most. Other practice sessions get `other_practice_sd_mult` times the uncertainty (and `best_session`
leaves them out). Qualifying and sprint qualifying are used for set usage only, never for pace.
Every estimate's sd is widened by `transfer_sd_mult` for the move from practice to the race, and
never falls below its floor. A compound with fewer than `min_runs_per_compound` long runs gets
`None` and keeps the A2 default; `prior_sources` says which it used.

**Not a prior.** Practice pit-lane drive-throughs (a pit-in to pit-out under `drive_through_max_s`)
are a cross-check on the race's pit-lane time (`WeekendPrior.pit_lane_check`). Sprint pit data is
not used. The data does not record a race's tyre allocation (C1 to C5), so compounds are grouped
by their SOFT, MEDIUM and HARD label.

Every figure is `INFERRED`, mode `ex_ante` (known before the race starts), with the caveat that
practice fuel load and engine mode are unknown. The sds that set the prior's width are plain floats
(`wear_sd_s_per_lap`, `offset_sd_s`): inputs to the ridge, never shown to a user.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from parc.core import Figure
from parc.data.models import RaceConfig
from parc.features import long_run_laps, tyre_age
from parc.strategy.config import WeekendParams

MODES = ("off", "best_session", "all_sessions")
PACE_ROLES = ("practice", "sprint")  # sessions whose laps may set a prior
SET_USAGE_ROLES = ("qualifying", "sprint_qualifying")  # used for set usage only, never for pace
_RUN_KEYS = ["session", "role", "driver", "stint", "compound"]

CAVEAT = (
    "Taken from this weekend's practice and sprint long runs: the practice fuel load and engine "
    "mode are unknown, and track evolution is not removed, so it is a prior and not a measurement "
    "of the race."
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WeekendRun(_Frozen):
    """One long run that was used: where it ran, how many laps it kept, and the sd multiple its
    session role gave it (1 for the sprint and the best practice session)."""

    session: str
    role: str
    driver: str
    stint: int
    compound: str
    n_laps: int
    sd_mult: float


class CompoundPrior(_Frozen):
    """The weekend's prior for one compound. `None` is no prior: not enough long-run evidence (or,
    for the offset, no driver on two compounds), so the A2 default stands. `wear_sd_s_per_lap` and
    `offset_sd_s` are the widths the ridge uses (internal, not shown to a user)."""

    compound: str
    wear_rate: Figure | None = None
    wear_sd_s_per_lap: float | None = None
    offset_vs_medium: Figure | None = None
    offset_sd_s: float | None = None
    n_runs: int = 0
    sessions: tuple[str, ...] = ()


class WeekendPrior(_Frozen):
    """The weekend prior of one race. `mode` is the switch it was built under; `off` gives an empty
    prior (no compounds, no runs). `compounds` has an entry for every dry compound otherwise.
    `qualifying_sets` counts the dry stints of qualifying sessions per compound (set usage only).
    `prior_sources` is keyed as the fit's (`k_<compound>`, `o_<compound>`): `weekend (<sessions>)`
    or `default`."""

    race_id: str
    mode: str
    compounds: dict[str, CompoundPrior]
    runs: tuple[WeekendRun, ...]
    sessions_used: tuple[str, ...]
    qualifying_sets: dict[str, int]
    pit_lane_check: Figure | None
    prior_sources: dict[str, str]


# ---- one run -----------------------------------------------------------------------------------


class _Run:
    """Sums of one long run for the regression: n laps, mean age and time, and the centred sums."""

    def __init__(self, meta: WeekendRun, age: np.ndarray, t: np.ndarray):
        self.meta = meta
        self.n = int(len(age))
        self.age_mean = float(age.mean())
        self.t_mean = float(t.mean())
        da, dt = age - self.age_mean, t - self.t_mean
        self.sxx = float(da @ da)
        self.sxy = float(da @ dt)
        self.syy = float(dt @ dt)
        self.w = 1.0 / meta.sd_mult**2


def _fig(value: float, unit: str, what: str, mode: str, caveat: str = CAVEAT) -> Figure:
    return Figure(
        value=float(value),
        unit=unit,
        evidence="INFERRED",
        source=f"weekend prior ({mode}): {what}",
        caveat=caveat,
        mode="ex_ante",
    )


def _runs_of(
    df: pd.DataFrame, params: WeekendParams
) -> list[tuple[WeekendRun, np.ndarray, np.ndarray]]:
    """Every long run of the pace sessions with its tyre ages and lap times. The age is the data's
    own, a missing one filled from the stint (`parc.features.tyre_age`, per session)."""
    pace = df[df["role"].isin(PACE_ROLES)]
    if pace.empty:
        return []
    age = pd.concat([tyre_age(g) for _, g in pace.groupby("session", sort=False)]).reindex(
        pace.index
    )
    pace = pace.assign(age=age)
    kept = long_run_laps(pace, params.long_runs)
    out = []
    for key, g in kept.groupby(_RUN_KEYS, sort=False, dropna=False):
        g = g.dropna(subset=["age"])
        if len(g) < max(params.long_runs.min_laps, 2) or g["age"].nunique() < 2:
            continue
        session, role, driver, stint, compound = key
        meta = WeekendRun(
            session=str(session),
            role=str(role),
            driver=str(driver),
            stint=0 if pd.isna(stint) else int(stint),
            compound=str(compound),
            n_laps=int(len(g)),
            sd_mult=1.0,
        )
        out.append((meta, g["age"].to_numpy(float), g["lap_time_s"].to_numpy(float)))
    return out


def _weight_sessions(
    runs: list[tuple[WeekendRun, np.ndarray, np.ndarray]], mode: str, params: WeekendParams
) -> list[tuple[WeekendRun, np.ndarray, np.ndarray]]:
    """Give each run its session's sd multiple. The sprint and the practice session with the most
    long runs (then the most laps, then the earlier name) count most; `best_session` drops the other
    practice sessions, `all_sessions` keeps them at `other_practice_sd_mult`."""
    practice: dict[str, tuple[int, int]] = {}
    for meta, _, _ in runs:
        if meta.role == "practice":
            n, laps = practice.get(meta.session, (0, 0))
            practice[meta.session] = (n + 1, laps + meta.n_laps)
    best = min(practice, key=lambda s: (-practice[s][0], -practice[s][1], s)) if practice else None
    out = []
    for meta, age, t in runs:
        top = meta.role == "sprint" or meta.session == best
        if not top and mode == "best_session":
            continue
        mult = 1.0 if top else params.other_practice_sd_mult
        out.append((meta.model_copy(update={"sd_mult": mult}), age, t))
    return out


# ---- the estimates -----------------------------------------------------------------------------


class _Wear:
    """The pooled wear slope of one compound and what the compound gap needs from the fit."""

    def __init__(self, runs: list[_Run], params: WeekendParams):
        s_xx = sum(r.w * r.sxx for r in runs)
        self.ok = len(runs) >= 2 and s_xx > 0.0
        self.slope = float("nan")
        self.se2 = float("nan")
        self.sigma2 = float("nan")
        if not self.ok:
            return
        self.slope = sum(r.w * r.sxy for r in runs) / s_xx
        dof = sum(r.n for r in runs) - len(runs) - 1
        if dof < 1:
            self.ok = False
            return
        sse = sum(r.w * (r.syy - 2 * self.slope * r.sxy + self.slope**2 * r.sxx) for r in runs)
        self.sigma2 = max(sse, 0.0) / dof  # variance of a lap of weight 1
        se2 = self.sigma2 / s_xx
        per_run = np.array([r.sxy / r.sxx for r in runs if r.sxx > 0.0])
        if len(per_run) >= 2:  # runs that disagree with each other widen it
            se2 = max(se2, float(per_run.var(ddof=1)) / len(per_run))
        self.se2 = se2


def _intercepts(runs: list[_Run], wear: _Wear) -> list[tuple[_Run, float, float]]:
    """(run, intercept at tyre age zero, its variance) for each run of one compound."""
    out = []
    for r in runs:
        alpha = r.t_mean - wear.slope * r.age_mean
        var = wear.sigma2 / r.w / r.n + r.age_mean**2 * wear.se2
        out.append((r, alpha, var))
    return out


def _combine(items: list[tuple[float, float]]) -> tuple[float, float]:
    """Inverse-variance mean and its variance of (value, variance) pairs."""
    w = np.array([1.0 / max(v, 1e-12) for _, v in items])
    x = np.array([a for a, _ in items])
    return float((w * x).sum() / w.sum()), float(1.0 / w.sum())


def _gap(
    c_runs: list[tuple[_Run, float, float]],
    ref_runs: list[tuple[_Run, float, float]],
    params: WeekendParams,
) -> tuple[float, float, int] | None:
    """The compound gap (compound minus reference) at age zero, its sd and the number of drivers
    it rests on; None when no driver has long runs on both."""
    gaps: list[tuple[float, float]] = []
    for d in sorted(
        {r.meta.driver for r, _, _ in c_runs} & {r.meta.driver for r, _, _ in ref_runs}
    ):
        c = [x for x in c_runs if x[0].meta.driver == d]
        ref = [x for x in ref_runs if x[0].meta.driver == d]
        shared = {x[0].meta.session for x in c} & {x[0].meta.session for x in ref}
        extra = 0.0
        if shared:  # same session: the same track state, so only those runs are compared
            c = [x for x in c if x[0].meta.session in shared]
            ref = [x for x in ref if x[0].meta.session in shared]
        else:
            extra = params.cross_session_offset_sd_s**2
        a_c, v_c = _combine([(a, v) for _, a, v in c])
        a_r, v_r = _combine([(a, v) for _, a, v in ref])
        gaps.append((a_c - a_r, v_c + v_r + extra))
    if not gaps:
        return None
    value, var = _combine(gaps)
    if len(gaps) >= 2:  # drivers that disagree widen it
        var = max(var, float(np.var([g for g, _ in gaps], ddof=1)) / len(gaps))
    return value, float(np.sqrt(var)), len(gaps)


def _pit_lane_check(df: pd.DataFrame, params: WeekendParams, mode: str) -> Figure | None:
    """The median practice pit-in to pit-out time under `drive_through_max_s`, a cross-check on
    the race's pit-lane time. Practice sessions only: the sprint's pit data is not used."""
    if "pit_lane_s" not in df.columns:
        return None
    lane = df.loc[df["role"] == "practice", "pit_lane_s"].dropna().astype(float)
    lane = lane[(lane > 0.0) & (lane < params.drive_through_max_s)]
    if lane.empty:
        return None
    return _fig(
        float(lane.median()),
        "s",
        f"median practice pit-lane time over {len(lane)} drive-throughs",
        mode,
        f"Median of {len(lane)} practice pit-in to pit-out times under the "
        f"{params.drive_through_max_s:g} s cut-off (ASSUMED). A cross-check on the race's "
        "pit-lane time, never a prior: practice drive-throughs are not race stops.",
    )


def _qualifying_sets(df: pd.DataFrame, compounds: tuple[str, ...]) -> dict[str, int]:
    """Dry stints per compound in the qualifying-type sessions: set usage, never pace."""
    q = df[df["role"].isin(SET_USAGE_ROLES) & df["compound"].isin(compounds)]
    stints = q.drop_duplicates(["session", "driver", "stint", "compound"])
    counts = stints["compound"].value_counts()
    return {c: int(counts[c]) for c in compounds if c in counts.index}


# ---- the prior ---------------------------------------------------------------------------------


def weekend_prior(
    weekend_laps: pd.DataFrame, race: RaceConfig, mode: str, params: WeekendParams
) -> WeekendPrior:
    """The weekend prior of `race` from its weekend sessions' laps (the `weekend_laps` table).

    `mode` is `off` (an empty prior), `best_session` (the sprint and the practice session with the
    most long runs) or `all_sessions` (those plus the other practice sessions at wider uncertainty).
    Rows whose role is `race` are dropped, so the result never depends on a race lap. Raises
    `ValueError` for another mode."""
    if mode not in MODES:
        raise ValueError(f"weekend_prior mode {mode!r} is not one of {MODES}")
    comps = tuple(params.compounds)
    if mode == "off":
        return WeekendPrior(
            race_id=race.race_id,
            mode=mode,
            compounds={},
            runs=(),
            sessions_used=(),
            qualifying_sets={},
            pit_lane_check=None,
            prior_sources={},
        )
    if weekend_laps is None or weekend_laps.empty or "role" not in weekend_laps.columns:
        df = pd.DataFrame(columns=["role"])
    else:
        df = weekend_laps[weekend_laps["role"] != "race"]  # a race row is never read
    runs = _weight_sessions(_runs_of(df, params), mode, params) if len(df) else []

    by_c: dict[str, list[_Run]] = {c: [] for c in comps}
    for meta, age, t in runs:
        if meta.compound in by_c:
            by_c[meta.compound].append(_Run(meta, age, t))
    wear = {
        c: _Wear(rs, params) if len(rs) >= params.min_runs_per_compound else None
        for c, rs in by_c.items()
    }
    ok = {c: w for c, w in wear.items() if w is not None and w.ok}
    ref = params.reference

    compounds: dict[str, CompoundPrior] = {}
    sources: dict[str, str] = {}
    used_runs: list[WeekendRun] = []
    for c in comps:
        rs = by_c[c]
        w = ok.get(c)
        k_fig = k_sd = o_fig = o_sd = None
        sessions: tuple[str, ...] = ()
        if w is not None:
            sessions = tuple(sorted({r.meta.session for r in rs}))
            net = w.slope + params.fuel_effect_s_per_lap
            if net < params.wear_floor_s_per_lap:
                # the slope is below the fuel effect: track evolution or mode noise, not wear. The
                # floor would be an ASSUMED zero dressed as INFERRED, so the A2 default stands.
                sources[f"k_{c}"] = (
                    "default (weekend slope below the fuel effect: track evolution or mode noise)"
                )
            else:
                k_sd = max(
                    float(
                        np.sqrt(
                            (np.sqrt(w.se2) * params.transfer_sd_mult) ** 2
                            + params.fuel_effect_sd_s_per_lap**2
                        )
                    ),
                    params.min_wear_sd_s_per_lap,
                )
                k_fig = _fig(
                    net,
                    "s/lap",
                    f"wear rate of {c} from {len(rs)} long runs",
                    mode,
                    f"{CAVEAT} The in-run slope is net of fuel burn, so the era fuel effect (ASSUMED) "
                    "is added back.",
                )
                sources[f"k_{c}"] = f"weekend ({', '.join(sessions)})"
            if c != ref and ref in ok:
                gap = _gap(_intercepts(rs, w), _intercepts(by_c[ref], ok[ref]), params)
                if gap is not None:
                    value, sd, n_drivers = gap
                    o_sd = max(
                        float(
                            np.sqrt(
                                (sd * params.transfer_sd_mult) ** 2
                                + params.offset_run_mismatch_sd_s**2
                            )
                        ),
                        params.min_offset_sd_s,
                    )
                    o_fig = _fig(
                        value,
                        "s",
                        f"offset of {c} against {ref} from {n_drivers} driver(s) with long runs on both",
                        mode,
                        f"{CAVEAT} The gap is between each driver's own run intercepts, so a "
                        "difference in fuel load or engine mode between the two runs is in it.",
                    )
                    sources[f"o_{c}"] = f"weekend ({', '.join(sessions)})"
            if k_fig is not None or o_fig is not None:
                used_runs.extend(r.meta for r in rs)
        else:
            sources[f"k_{c}"] = "default"
        if c != ref:
            sources.setdefault(f"o_{c}", "default")
        compounds[c] = CompoundPrior(
            compound=c,
            wear_rate=k_fig,
            wear_sd_s_per_lap=k_sd,
            offset_vs_medium=o_fig,
            offset_sd_s=o_sd,
            n_runs=len(rs) if (k_fig is not None or o_fig is not None) else 0,
            sessions=sessions if (k_fig is not None or o_fig is not None) else (),
        )
    return WeekendPrior(
        race_id=race.race_id,
        mode=mode,
        compounds=compounds,
        runs=tuple(used_runs),
        sessions_used=tuple(sorted({r.session for r in used_runs})),
        qualifying_sets=_qualifying_sets(df, comps) if len(df) else {},
        pit_lane_check=_pit_lane_check(df, params, mode) if len(df) else None,
        prior_sources=sources,
    )

"""The cut-safe model fit and the simulator input builder (PLAN_TRACK_A.md A2, D01 to D05).

Everything here reads race rows only through `RaceStore.table(name, Cut(race_id, cut_lap))` (the
cut is a time cut, D56). It reads a weekend table only when the weekend prior (A2b,
`parc.strategy.weekend`) is switched on, through `RaceStore.weekend_table`, and the prior it builds
never depends on a race row, so a fit is as cut-safe with the switch on as off. With the switch
`off` (the default) no weekend table is read and the fit is exactly the version-one fit. Earlier races of the same circuit and layout
(`parc.data.history`) are read whole: they started strictly before this race, so they are in the
past at every cut (D54). Nothing here names a circuit, driver or lap count, and nothing imports
`parc.strategy.baseline` or `parc.strategy.expost`.

**The fit** (docs/MATHEMATICAL_MODEL.md 3.1, D01 to D03). On the clean laps visible at the cut
(`parc.features.is_clean_lap`, D02) it fits

    t = b_d + o_c + k_c * a + f * r + eps,        o_REFERENCE = 0

with `a` the tyre age and `r` the fuel-equivalent laps remaining, both counted in green-lap
equivalents (a green lap 1, a safety-car or VSC lap omega / phi, D03). Neutralised laps are not in
the fit; they still advance the age and fuel of the laps after them, and used sets stay in
(`gamma` times their earlier laps). The estimator is the closed-form ridge of 3.1 on centred and
scaled columns (age and laps remaining in units of `fit.age_scale_laps` laps), toward the priors of
`config/strategy.yaml` in physical units (a compound's wear rate and offset replaced by the weekend
prior's value and sd where it has one, `INFERRED`, else the `ASSUMED` default), with iid Gaussian residuals: the posterior is
`N(theta_hat, sigma^2 (X'X + L)^-1)`, the prior influence is `H = (X'X + L)^-1 L` (D01), and the
noise sd `sigma` is the fixed point of its own residuals. Not in version one (each stated again
in the caveats of the figures): AR(1) residuals with Student-t innovations, the quadratic wear
term, and the hierarchical pooling of wear across compounds.

**Conventions.**

- Age: the data's own `tyre_age` (the first lap on a fresh set is `tyre.first_lap_age`, 1), made
  into green-lap equivalents as above. The sim starts a fresh set at the same `first_lap_age`.
- Where each car is at the cut: every car is treated as having completed lap `cut_lap`. A car
  whose own lap `cut_lap` is not visible (it ends after the leader's, D56; or the car is lapped)
  has its hidden laps added at its recent pace (its last `fit.pace_window_laps` plain laps), times
  the lap factor of the neutralisation the leader's row shows for that lap number, on the tyre it
  was last seen on. `rival_offset_s` is a rival's elapsed time at the end of lap `cut_lap` minus
  the target's, in that sense. A car whose last visible lap is more than `fit.rival_max_laps_down`
  behind the cut is not running (it is no rival).
- Tyre in the pit lane: a car whose last visible lap is an in-lap has changed tyres, but the
  tyre it fitted shows on its out-lap, which the time cut hides. `driver_state` raises
  `TyreUnknownAtCut` for it; as a rival in a sim, it is given a fresh set of the reference
  compound (`ASSUMED`).
- Gap ahead: `parc.features.gap_ahead_s` on the visible rows (the car that crossed the line
  just before on the same lap number); it never changes when later laps arrive.
- Pit loss (D04, D64): a stop's loss is its in-lap plus out-lap time minus twice the driver's
  median clean green lap (`parc.data.history.green_stop_losses`, D04's cross-check used as the
  estimate), over the stops whose in-lap and out-lap are both visible at the cut and green; else
  the same quantity on earlier races at the circuit; else the era default. `t_seg` is not
  estimated (it needs telemetry the version-one fit does not read), so `pit_loss.t_seg_s` is 0.0
  (`ASSUMED`), which switches the safety-car discount of a stop off.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from parc.core import Cut, Figure
from parc.data.history import circuit_history, green_stop_losses
from parc.data.models import RaceConfig
from parc.data.store import RaceStore
from parc.features import gap_ahead_s, is_clean_lap, tyre_age
from parc.strategy import sim
from parc.strategy.alternatives import DriverState, enumerate_alternatives
from parc.strategy.config import RuleConfig, StrategyConfig
from parc.strategy.protocol import RaceModelState
from parc.strategy.weekend import WeekendPrior, weekend_prior

_GREEN, _VSC, _SC = 0, 1, 2
_MAD_TO_SD = 1.4826


class DriverNotRunning(ValueError):
    """The driver has no visible lap, or its last visible lap is too far behind the cut: the car is
    not running at the cut (retired), so there is nothing to decide for it."""


class TyreUnknownAtCut(ValueError):
    """The driver's last visible lap is an in-lap: it has changed tyres, but the tyre it fitted
    shows on its out-lap, which the time cut hides (D56)."""


# ---- results -----------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class HazardPosterior:
    """Beta posteriors of the per-lap probability that a safety car or VSC starts, per race phase
    (`phase_names`, in the order of `config/strategy.yaml`). `n_data_trials` is the number of
    laps from data (this race's visible laps and earlier races at the circuit) that updated each
    phase; `source` is `circuit_history` when earlier races contributed, else `default`."""

    phase_names: tuple[str, ...]
    sc_alpha: np.ndarray
    sc_beta: np.ndarray
    vsc_alpha: np.ndarray
    vsc_beta: np.ndarray
    n_data_trials: np.ndarray
    source: str


@dataclass(frozen=True, eq=False)
class FitResult:
    """A fit at one cut, as plain numbers (`to_state` makes the Figures).

    `theta_mean` and `theta_chol` follow `layout` (`sim.theta_layout`): driver bases for `drivers`
    in order, compound offsets and wear rates in `compounds` order (the reference compound's offset
    is 0 in the mean and in the factor), then the fuel effect. `theta_cov` is the covariance whose
    lower Cholesky factor is `theta_chol`. `prior_influence` is the diagonal of H per fitted
    coefficient (`b_<driver>`, `o_<compound>` except the reference, `k_<compound>`, `f`);
    `cross_influence[c]` is H[k_c, f]; `priors_dominant` lists the coefficients with H above the
    threshold (D01). `n_obs` counts the clean laps behind each coefficient; `offset_identified[c]`
    is True when some driver ran both `c` and the reference compound on clean laps.
    `sensitivity` holds the fuel-prior sweep and the residual-cut check (D02).
    `n_pit_losses` counts the stops behind the pit loss of `pit_loss_source`;
    `n_race_green_stops` counts this race's green stops visible at the cut, which are the source
    only from `pit_loss.min_green_stops` on (D64)."""

    race_id: str
    cut_lap: int
    total_laps: int
    drivers: tuple[str, ...]
    compounds: tuple[str, ...]
    reference: str
    theta_mean: np.ndarray
    theta_chol: np.ndarray
    theta_cov: np.ndarray
    layout: sim.ThetaLayout
    prior_sources: dict[str, str]
    prior_influence: dict[str, float]
    cross_influence: dict[str, float]
    priors_dominant: list[str]
    n_obs: dict[str, int]
    offset_identified: dict[str, bool]
    noise_sd_s: float
    pit_loss_s: float
    pit_loss_range_s: tuple[float, float]
    pit_loss_source: str  # "default" | "circuit_history" | "race"
    n_pit_losses: int
    sc_hazard: HazardPosterior
    n_clean_laps: int
    sensitivity: dict
    n_race_green_stops: int = 0  # this race's green stops visible at the cut, used or not (D64)


# ---- reading the visible race ------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Visible:
    cut_lap: int
    total_laps: int
    laps: pd.DataFrame  # visible race laps with the derived columns below
    leader_kind: dict[int, int]  # lap number -> neutralisation kind of the leader's row


def _kind(status: object) -> int:
    """0 green, 1 VSC, 2 SC from a lap's track status (D57: 4 SC, 6 and 7 VSC)."""
    if not isinstance(status, str):
        return _GREEN
    if "4" in status:
        return _SC
    if "6" in status or "7" in status:
        return _VSC
    return _GREEN


def _weights(kind: np.ndarray, cfg: StrategyConfig) -> tuple[np.ndarray, np.ndarray]:
    n = cfg.neutralisation
    tyre = np.select([kind == _VSC, kind == _SC], [n.omega_vsc, n.omega_sc], 1.0)
    fuel = np.select([kind == _VSC, kind == _SC], [n.phi_vsc, n.phi_sc], 1.0)
    return tyre, fuel


def _visible(store: RaceStore, cfg: StrategyConfig, cut_lap: int) -> _Visible:
    """The race rows visible at the cut, with each lap's clean flag, neutralisation kind, age and
    fuel in green-lap equivalents (D03). Three reads, all `store.table(..., Cut(race, cut_lap))`."""
    if cut_lap < 1:
        raise ValueError("cut_lap is at least 1: no race row is visible at cut 0")
    cut = Cut(race_id=store.race_id, lap=cut_lap)
    laps = store.table("laps", cut)
    race_control = store.table("race_control", cut)
    weather = store.table("weather", cut)
    if laps.empty:
        raise ValueError(f"no lap of {cut.race_id} is visible at cut {cut_lap}")
    laps = laps.assign(lap=laps["lap"].astype(int))
    laps = laps.sort_values(["driver", "lap"], kind="stable").reset_index(drop=True)
    laps["gap_ahead_s"] = gap_ahead_s(laps)
    laps["tyre_age"] = tyre_age(laps)
    laps["clean"] = is_clean_lap(laps, race_control, weather, cfg.fit.gap_threshold_s)
    laps["pit_in"] = laps["pit_in"].fillna(False).astype(bool)
    laps["pit_out"] = laps["pit_out"].fillna(False).astype(bool)

    kind = laps["track_status"].map(_kind).to_numpy()
    w_tyre, w_fuel = _weights(kind, cfg)
    laps["kind"], laps["w_tyre"], laps["w_fuel"] = kind, w_tyre, w_fuel

    drv = laps["driver"]
    # a stint is the laps between pit entries; the in-lap belongs to the stint it ends
    laps["stint_id"] = laps["pit_in"].astype(int).groupby(drv).cumsum() - laps["pit_in"].astype(int)
    key = [drv, laps["stint_id"]]
    first_age = laps["tyre_age"].groupby(key).transform("first").fillna(cfg.tyre_age.first_lap_age)
    before = laps["w_tyre"].groupby(key).cumsum() - laps["w_tyre"]
    start_extra = (first_age - cfg.tyre_age.first_lap_age).clip(lower=0.0)
    laps["age_gl"] = cfg.tyre_age.first_lap_age + cfg.tyre_age.gamma * start_extra + before
    burnt = laps["w_fuel"].groupby(drv).cumsum() - laps["w_fuel"]
    laps["fuel_before"] = burnt
    laps["r"] = (store.total_laps - 1) - burnt

    timed = laps.dropna(subset=["lap_end_s"])
    lead = timed.loc[timed.groupby("lap")["lap_end_s"].idxmin()]
    leader_kind = {int(lp): int(k) for lp, k in zip(lead["lap"], lead["kind"], strict=True)}
    return _Visible(cut_lap, store.total_laps, laps, leader_kind)


def _fit_rows(vis: _Visible, cfg: StrategyConfig) -> pd.DataFrame:
    laps = vis.laps
    ok = (
        laps["clean"]
        & laps["compound"].isin(cfg.compounds.dry)
        & laps["lap_time_s"].notna()
        & laps["age_gl"].notna()
    )
    return laps[ok]


# ---- the ridge fit -----------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Solution:
    theta: np.ndarray  # physical units, reduced layout
    cov: np.ndarray
    h_diag: np.ndarray
    h: np.ndarray
    sigma: float
    resid: np.ndarray
    n: int


class _Layout:
    """The reduced coefficient vector the fit solves for: `b` per driver, `o` per non-reference
    compound, `k` per compound, `f`."""

    def __init__(self, drivers: tuple[str, ...], compounds: tuple[str, ...], reference: str):
        self.drivers, self.compounds = drivers, compounds
        self.ref = compounds.index(reference)
        self.nonref = [c for c in range(len(compounds)) if c != self.ref]
        d, k = len(drivers), len(compounds)
        self.b = list(range(d))
        self.o = list(range(d, d + k - 1))
        self.k = list(range(d + k - 1, d + 2 * k - 1))
        self.f = d + 2 * k - 1
        self.size = d + 2 * k
        self.names = (
            [f"b_{x}" for x in drivers]
            + [f"o_{compounds[c]}" for c in self.nonref]
            + [f"k_{c}" for c in compounds]
            + ["f"]
        )
        self.slopes = [*self.k, self.f]


def _solve(
    rows: pd.DataFrame,
    lay: _Layout,
    cfg: StrategyConfig,
    f_prior: float,
    b0: float,
    prior: WeekendPrior | None = None,
) -> _Solution:
    """Ridge toward the priors on centred, scaled columns, then back to physical units. `prior` is
    the weekend prior (None: the era defaults of `cfg`); where it has a compound's wear rate or
    offset, that value and its sd replace the default's, in the same ridge."""
    n, p = len(rows), lay.size
    s = cfg.fit.age_scale_laps
    drv = pd.Categorical(rows["driver"], categories=list(lay.drivers)).codes
    comp = pd.Categorical(rows["compound"], categories=list(lay.compounds)).codes
    age = rows["age_gl"].to_numpy(dtype=float)
    rem = rows["r"].to_numpy(dtype=float)
    y = rows["lap_time_s"].to_numpy(dtype=float)

    x = np.zeros((n, p))
    x[np.arange(n), drv] = 1.0
    for j, c in zip(lay.o, lay.nonref, strict=True):
        x[:, j] = comp == c
    for j, c in zip(lay.k, range(len(lay.compounds)), strict=True):
        x[:, j] = age * (comp == c)
    x[:, lay.f] = rem
    mean = x[:, lay.slopes].mean(axis=0) if n else np.zeros(len(lay.slopes))
    xz = x.copy()
    xz[:, lay.slopes] = (x[:, lay.slopes] - mean) / s

    pri = cfg.prior_sd
    z0 = np.zeros(p)
    tau = np.zeros(p)
    z0[lay.b], tau[lay.b] = b0, cfg.fit.tau_b_s
    for j, c in zip(lay.o, lay.nonref, strict=True):
        z0[j] = cfg.era_priors.offset_vs_reference_s[lay.compounds[c]]
        tau[j] = pri.tau_delta_o_s
        cp = prior.compounds.get(lay.compounds[c]) if prior is not None else None
        if cp is not None and cp.offset_vs_medium is not None:
            z0[j], tau[j] = float(cp.offset_vs_medium.value), cp.offset_sd_s
    for j, name in zip(lay.k, lay.compounds, strict=True):
        z0[j] = s * cfg.era_priors.wear_s_per_lap[name]
        tau[j] = s * pri.tau_k_s_per_lap
        cp = prior.compounds.get(name) if prior is not None else None
        if cp is not None and cp.wear_rate is not None:
            z0[j], tau[j] = s * float(cp.wear_rate.value), s * cp.wear_sd_s_per_lap
    z0[lay.f], tau[lay.f] = s * f_prior, s * pri.tau_f_s_per_lap

    xtx, xty = xz.T @ xz, xz.T @ y
    sigma = cfg.fit.default_noise_sd_s
    for _ in range(cfg.fit.sigma_iterations):
        lam = sigma**2 / tau**2
        a = xtx + np.diag(lam)
        z = np.linalg.solve(a, xty + lam * z0)
        if n == 0:
            break
        rss = float(np.sum((y - xz @ z) ** 2))
        dof = float(np.trace(np.linalg.solve(a, xtx)))
        if n - dof < 1.0:
            break  # too few laps to read the noise from: keep the last value
        new = max(float(np.sqrt(rss / (n - dof))), cfg.fit.min_noise_sd_s)
        if abs(new - sigma) < 1e-10:
            sigma = new
            break
        sigma = new
    lam = sigma**2 / tau**2
    a = xtx + np.diag(lam)
    ainv = np.linalg.inv(a)
    z = ainv @ (xty + lam * z0)
    h = ainv * lam[None, :]  # (X'X + L)^-1 L
    cov_z = sigma**2 * ainv

    # back to physical units: slopes theta = z / s; b = b' - sum(mean_j * theta_j)
    t = np.eye(p)
    for pos, j in enumerate(lay.slopes):
        t[j, j] = 1.0 / s
        t[lay.b, j] = -mean[pos] / s
    theta = t @ z
    cov = t @ cov_z @ t.T
    resid = y - xz @ z
    return _Solution(theta, (cov + cov.T) / 2.0, np.diag(h).copy(), h, sigma, resid, n)


def chol_psd(cov: np.ndarray) -> np.ndarray:
    """Lower Cholesky factor of a covariance that may have zero rows (a fixed parameter): the
    factor of the positive block, embedded. A tiny jitter guards rounding."""
    out = np.zeros_like(cov)
    live = np.flatnonzero(np.diag(cov) > 0.0)
    if live.size == 0:
        return out
    block = cov[np.ix_(live, live)]
    block = block + np.eye(live.size) * 1e-12 * max(float(np.trace(block)) / live.size, 1e-30)
    out[np.ix_(live, live)] = np.linalg.cholesky(block)
    return out


def _full_theta(
    sol: _Solution, lay: _Layout, n_drivers: int, n_comp: int
) -> tuple[np.ndarray, np.ndarray, sim.ThetaLayout]:
    """Embed the reduced solution in the sim's layout (reference offset 0, no variance)."""
    sl = sim.theta_layout(n_drivers - 1, n_comp)
    idx = np.empty(lay.size, dtype=int)
    idx[lay.b] = np.arange(n_drivers)
    for j, c in zip(lay.o, lay.nonref, strict=True):
        idx[j] = sl.o.start + c
    idx[lay.k] = np.arange(sl.k.start, sl.k.stop)
    idx[lay.f] = sl.f
    mean = np.zeros(sl.size)
    mean[idx] = sol.theta
    cov = np.zeros((sl.size, sl.size))
    cov[np.ix_(idx, idx)] = sol.cov
    return mean, cov, sl


# ---- pit loss ----------------------------------------------------------------------------------


def _race_meta(store: RaceStore) -> dict | None:
    path = store.root / "meta.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _race_config(store: RaceStore, meta: dict) -> RaceConfig:
    """A RaceConfig for `circuit_history` from the race's own meta.json (race id, circuit, date).
    The season is the year prefix of the race id, as `parc.data.history` reads it."""
    return RaceConfig(
        race_id=store.race_id,
        year=int(store.race_id.split("_", 1)[0]),
        round=0,
        event_name=store.race_id,
        circuit_key=meta["circuit_key"],
        event_format="conventional",
        sessions=[],
        race_date=date.fromisoformat(meta["race_date"]),
    )


def _weekend_prior(
    store: RaceStore, cfg: StrategyConfig, cut_lap: int, meta: dict | None
) -> Callable[[float], WeekendPrior] | None:
    """The weekend prior of this race as a function of the fuel effect it adds back, or None when
    the switch is `off` (then no weekend table is read). The weekend sessions end before the race
    starts, so the table is the same at every cut; it is read once with the fit's own cut, and the
    function rebuilds the prior for another fuel effect (the fuel sensitivity solves)."""
    if cfg.weekend_prior == "off":
        return None
    race = (
        _race_config(store, meta)
        if meta is not None
        else RaceConfig(
            race_id=store.race_id,
            year=int(store.race_id.split("_", 1)[0]),
            round=0,
            event_name=store.race_id,
            circuit_key="",
            event_format="conventional",
            sessions=[],
        )
    )
    laps = store.weekend_table("weekend_laps", Cut(race_id=store.race_id, lap=cut_lap))

    def build(fuel_effect: float) -> WeekendPrior:
        params = cfg.weekend_params.model_copy(update={"fuel_effect_s_per_lap": fuel_effect})
        return weekend_prior(laps, race, cfg.weekend_prior, params)

    return build


def _loss_range(values: np.ndarray, cfg: StrategyConfig) -> tuple[float, tuple[float, float]]:
    """Median and a uniform range around it. From three or more observed losses the half-width is
    sqrt(3) robust sds (the sd of a uniform of that width matches the spread), at least
    `min_half_width_s`; from fewer the wide default half-width is kept."""
    med = float(np.median(values))
    pl = cfg.pit_loss
    if len(values) >= 3:
        mad = float(np.median(np.abs(values - med)))
        half = max(float(np.sqrt(3.0)) * _MAD_TO_SD * mad, pl.min_half_width_s)
    else:
        half = pl.default_half_width_s
    return med, (max(med - half, 0.0), med + half)


def _pit_loss(
    vis: _Visible, history_losses: list[float], cfg: StrategyConfig
) -> tuple[float, tuple[float, float], str, int, int]:
    """This race's green stops visible at the cut when there are at least
    `pit_loss.min_green_stops` of them, else earlier races' (same definition), else the era
    default. The last element is the number of this race's visible green stops. `vis.laps`
    holds only rows visible at the cut, so a stop counts once its out-lap row is visible (D59),
    and its reference laps are visible laps too."""
    laps = vis.laps
    own = np.asarray(
        green_stop_losses(laps, laps["clean"], cfg.pit_loss.reference_window_laps), dtype=float
    )
    n_own = int(own.size)
    if n_own >= cfg.pit_loss.min_green_stops:
        med, rng = _loss_range(own, cfg)
        return med, rng, "race", n_own, n_own
    if history_losses:
        vals = np.asarray(history_losses, dtype=float)
        med, rng = _loss_range(vals, cfg)
        return med, rng, "circuit_history", int(vals.size), n_own
    d, half = cfg.pit_loss.era_default_s, cfg.pit_loss.default_half_width_s
    return d, (max(d - half, 0.0), d + half), "default", 0, n_own


# ---- neutralisation hazard ---------------------------------------------------------------------


def _phase_of(lap: int, total: int, cfg: StrategyConfig) -> int:
    phases = cfg.sc_hazard.phases
    if lap == 1 and phases[0].until_fraction is None:
        return 0
    frac = lap / total
    for i, ph in enumerate(phases):
        if ph.until_fraction is not None and frac <= ph.until_fraction + 1e-12:
            return i
    return len(phases) - 1


def hazard_phases(cfg: StrategyConfig, cut_lap: int, total_laps: int) -> np.ndarray:
    """The hazard phase index of each lap cut_lap + 1 .. total_laps, as `SimSpec.hazard_phase`."""
    return np.array(
        [_phase_of(lap, total_laps, cfg) for lap in range(cut_lap + 1, total_laps + 1)],
        dtype=np.int64,
    )


def _event_counts(
    kinds: dict[int, int], total: int, cfg: StrategyConfig
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(sc starts, vsc starts, trials) per phase from the neutralisation kind of each lap. A trial
    is a lap whose previous lap was green (exposure counts green laps only, D04); a start is a
    trial lap that is itself neutralised."""
    n_ph = len(cfg.sc_hazard.phases)
    sc, vsc, trials = np.zeros(n_ph), np.zeros(n_ph), np.zeros(n_ph)
    for lap in sorted(kinds):
        prev = 0 if lap == 1 else kinds.get(lap - 1)
        if prev != _GREEN:
            continue
        ph = _phase_of(lap, total, cfg)
        trials[ph] += 1
        if kinds[lap] == _SC:
            sc[ph] += 1
        elif kinds[lap] == _VSC:
            vsc[ph] += 1
    return sc, vsc, trials


def _history_leader_kinds(folder: Path) -> tuple[dict[int, int], int]:
    """The neutralisation kind of each lap of an earlier race: the first car over the line's row
    (the leader's) when the table has lap-end times, else the highest kind among the lap's rows."""
    laps = pd.read_parquet(folder / "laps.parquet")
    if "role" in laps.columns:
        laps = laps[laps["role"] == "race"]
    laps = laps.assign(kind=laps["track_status"].map(_kind))
    if "lap_end_s" in laps.columns:
        timed = laps.dropna(subset=["lap_end_s"])
        lead = timed.loc[timed.groupby("lap")["lap_end_s"].idxmin()]
        kinds = {int(lp): int(k) for lp, k in zip(lead["lap"], lead["kind"], strict=True)}
    else:
        kinds = {int(lp): int(k) for lp, k in laps.groupby("lap")["kind"].max().items()}
    manifest = folder / "manifest.json"
    total = int(laps["lap"].max())
    if manifest.is_file():
        total = int(json.loads(manifest.read_text(encoding="utf-8")).get("total_laps", total))
    return kinds, total


def _hazard(
    vis: _Visible, history_root: Path | None, history_ids: list[str], cfg: StrategyConfig
) -> HazardPosterior:
    phases = cfg.sc_hazard.phases
    sc_a = np.array([p.sc_alpha for p in phases])
    sc_b = np.array([p.sc_beta for p in phases])
    vsc_a = np.array([p.vsc_alpha for p in phases])
    vsc_b = np.array([p.vsc_beta for p in phases])
    data = np.zeros(len(phases))

    def add(kinds: dict[int, int], total: int) -> None:
        nonlocal sc_a, sc_b, vsc_a, vsc_b, data
        sc, vsc, trials = _event_counts(kinds, total, cfg)
        sc_a, sc_b = sc_a + sc, sc_b + (trials - sc)
        vsc_a, vsc_b = vsc_a + vsc, vsc_b + (trials - vsc)
        data = data + trials

    if history_root is not None:
        for rid in history_ids:
            add(*_history_leader_kinds(history_root / rid))
    add(vis.leader_kind, vis.total_laps)
    return HazardPosterior(
        tuple(p.name for p in phases),
        sc_a,
        sc_b,
        vsc_a,
        vsc_b,
        data,
        "circuit_history" if history_ids else "default",
    )


# ---- the public fit ----------------------------------------------------------------------------


def fit_at_cut(
    store: RaceStore, cfg: StrategyConfig, cut_lap: int, history_root: Path | None = None
) -> FitResult:
    """Fit the race model on what is visible at `cut_lap` (see the module docstring).

    `history_root` is the folder of clean races holding this race's earlier races at the circuit;
    it defaults to the store's parent folder. Raises `parc.data.models.RaceNotEligible` for an
    ineligible race, and `ValueError` for cut 0 or a race outside the era. With
    `cfg.weekend_prior` other than "off" the weekend prior (`parc.strategy.weekend`) sets the wear
    and offset priors of the compounds it has long-run evidence for."""
    vis = _visible(store, cfg, cut_lap)  # raises RaceNotEligible first for an ineligible race
    season = int(store.race_id.split("_", 1)[0])
    if season not in cfg.era.seasons:
        raise ValueError(f"{store.race_id} is outside the era {cfg.era.name} (D45)")

    drivers = tuple(sorted(set(vis.laps["driver"])))
    compounds = tuple(cfg.compounds.dry)
    lay = _Layout(drivers, compounds, cfg.compounds.reference)
    rows = _fit_rows(vis, cfg)

    timed = vis.laps[vis.laps["compound"].isin(compounds) & vis.laps["lap_time_s"].notna()]
    pace_rows = rows if len(rows) else timed
    if pace_rows.empty:
        raise ValueError(f"no timed lap is visible at cut {cut_lap}: nothing to centre the fit on")
    b0 = float(pace_rows["lap_time_s"].median())

    f_prior = cfg.fuel.f_prior_s_per_lap
    meta = _race_meta(store)
    wk_of = _weekend_prior(store, cfg, cut_lap, meta)

    def wk_at(f: float) -> WeekendPrior | None:
        return wk_of(f) if wk_of is not None else None

    wk = wk_at(cfg.weekend_params.fuel_effect_s_per_lap)
    sol = _solve(rows, lay, cfg, f_prior, b0, wk)

    # sensitivity: the fuel prior over its range, and the D02 residual cut (a check, not the fit)
    lo, hi = cfg.fuel.sensitivity_range_s_per_lap
    # the weekend k prior adds the fuel effect back, so it moves with f; off: wk_at is None
    s_lo = _solve(rows, lay, cfg, lo, b0, wk_at(lo))
    s_hi = _solve(rows, lay, cfg, hi, b0, wk_at(hi))
    shifts = {
        name: float(s_hi.theta[i] - s_lo.theta[i])
        for i, name in enumerate(lay.names)
        if name.startswith(("k_", "o_")) or name == "f"
    }
    k_shifts = [abs(v) for kk, v in shifts.items() if kk.startswith("k_")]
    med = float(np.median(sol.resid)) if sol.n else 0.0
    mad = float(np.median(np.abs(sol.resid - med))) if sol.n else 0.0
    cut_mad = cfg.fit.residual_cut_mads * _MAD_TO_SD * mad
    keep = np.abs(sol.resid - med) <= cut_mad if sol.n and mad > 0 else np.ones(sol.n, bool)
    s_cut = _solve(rows[keep], lay, cfg, f_prior, b0, wk) if not keep.all() else sol
    cut_shifts = {
        name: float(s_cut.theta[i] - sol.theta[i])
        for i, name in enumerate(lay.names)
        if name.startswith(("k_", "o_")) or name == "f"
    }
    sensitivity = {
        "fuel_prior": {
            "range_s_per_lap": (float(lo), float(hi)),
            "shift_by_coefficient": shifts,
            "max_abs_k_shift_s_per_lap": max(k_shifts, default=0.0),
        },
        "residual_cut": {
            "mads": cfg.fit.residual_cut_mads,
            "n_clean_laps": int(sol.n),
            "n_dropped": int((~keep).sum()),
            "shift_by_coefficient": cut_shifts,
        },
    }

    # priors, influence, identification
    thr = cfg.fit.prior_dominant_threshold
    inf = {name: float(sol.h_diag[i]) for i, name in enumerate(lay.names)}
    cross = {name: float(sol.h[lay.k[c], lay.f]) for c, name in enumerate(compounds)}
    dominant = [
        name
        for name in lay.names
        if inf[name] > thr or (name.startswith("k_") and cross[name[2:]] > thr)
    ]
    n_obs: dict[str, int] = {f"b_{d}": int((rows["driver"] == d).sum()) for d in drivers}
    for c in compounds:
        on_c = int((rows["compound"] == c).sum())
        n_obs[f"k_{c}"] = on_c
        if c != cfg.compounds.reference:
            n_obs[f"o_{c}"] = on_c
    n_obs["f"] = int(len(rows))
    ref = cfg.compounds.reference
    ran = rows.groupby("driver")["compound"].agg(set)
    identified = {c: bool(any({c, ref} <= used for used in ran)) for c in compounds if c != ref}

    # circuit history (earlier races only, same layout and era) and the pit loss
    root = Path(history_root) if history_root is not None else store.root.parent
    hist_ids: list[str] = []
    hist_losses: list[float] = []
    if meta is not None:
        hist = circuit_history(
            root,
            _race_config(store, meta),
            window_laps=cfg.pit_loss.reference_window_laps,
            gap_threshold_s=cfg.fit.gap_threshold_s,
        )
        hist_ids, hist_losses = list(hist.race_ids), list(hist.pit_stop_losses)
    pit_med, pit_rng, pit_src, n_pit, n_own = _pit_loss(vis, hist_losses, cfg)
    hazard = _hazard(vis, root if hist_ids else None, hist_ids, cfg)

    sources = {f"k_{c}": "default" for c in compounds}
    sources.update({f"o_{c}": "default" for c in compounds if c != ref})
    sources["f"] = "default"
    if wk is not None:
        sources.update(wk.prior_sources)  # "weekend (<sessions>)" or "default", per k_ and o_
    sources["pit_loss"] = pit_src
    sources["sc_hazard"] = hazard.source

    mean, cov, sl = _full_theta(sol, lay, len(drivers), len(compounds))
    return FitResult(
        race_id=store.race_id,
        cut_lap=cut_lap,
        total_laps=store.total_laps,
        drivers=drivers,
        compounds=compounds,
        reference=ref,
        theta_mean=mean,
        theta_chol=chol_psd(cov),
        theta_cov=cov,
        layout=sl,
        prior_sources=sources,
        prior_influence=inf,
        cross_influence=cross,
        priors_dominant=dominant,
        n_obs=n_obs,
        offset_identified=identified,
        noise_sd_s=sol.sigma,
        pit_loss_s=pit_med,
        pit_loss_range_s=pit_rng,
        pit_loss_source=pit_src,
        n_pit_losses=n_pit,
        n_race_green_stops=n_own,
        sc_hazard=hazard,
        n_clean_laps=int(sol.n),
        sensitivity=sensitivity,
    )


# ---- Figures -----------------------------------------------------------------------------------


def _remaining_sc_probability(fit: FitResult, cfg: StrategyConfig) -> float:
    """P(at least one safety car starts in laps cut + 1 .. total) at the posterior mean per-lap
    probabilities."""
    ph = hazard_phases(cfg, fit.cut_lap, fit.total_laps)
    h = fit.sc_hazard
    p = (h.sc_alpha / (h.sc_alpha + h.sc_beta))[ph]
    return float(1.0 - np.prod(1.0 - p))


def to_state(
    fit: FitResult, cfg: StrategyConfig, backend_name: str = "baseline_v1"
) -> RaceModelState:
    """The fit as a `RaceModelState`: every number a Figure of mode `ex_ante` with its true
    label. A coefficient with no clean lap behind it, an offset no driver identifies, or a
    coefficient listed in `priors_dominant` (the prior sets it) is `ASSUMED`; the rest are
    `INFERRED`; prior influences are `MODELLED`. The safety-car hazard is `ASSUMED` (a placeholder
    prior) unless earlier races at this circuit contributed, then `INFERRED`."""
    src = f"{backend_name}: ridge fit of the clean laps visible at lap {fit.cut_lap}"
    sim_cav = cfg.caveats.simulator
    base = (
        "ridge fit with iid Gaussian residuals (no AR(1) or Student-t, no quadratic wear, no "
        "pooling of wear across compounds in version one)"
    )
    ref = fit.reference
    lay = fit.layout
    params: dict[str, Figure] = {}
    dominant = set(fit.priors_dominant)

    def from_weekend(name: str) -> bool:
        return fit.prior_sources.get(name, "").startswith("weekend")

    def label(name: str, has_data: bool) -> str:
        # a coefficient the weekend prior sets is INFERRED from the weekend's long runs even where
        # the prior dominates it (it is no longer the ASSUMED default); the caveat says it is
        if from_weekend(name):
            return "INFERRED"
        return "INFERRED" if has_data and name not in dominant else "ASSUMED"

    def weekend_note(name: str) -> str:
        return (
            f"; its prior is the weekend's practice long runs ({fit.prior_sources[name]}), "
            "with the practice fuel load and engine mode unknown"
            + (
                " (the wear rate includes an ASSUMED fuel-effect add-back)"
                if name.startswith("k_")
                else ""
            )
            if from_weekend(name)
            else ""
        )

    def fig(value: float, unit: str, evidence: str, caveat: str) -> Figure:
        return Figure(
            value=float(value),
            unit=unit,
            evidence=evidence,  # type: ignore[arg-type]
            source=src,
            caveat=f"{caveat} {sim_cav}",
            mode="ex_ante",
        )

    for i, d in enumerate(fit.drivers):
        n = fit.n_obs[f"b_{d}"]
        params[f"b_{d}"] = fig(
            fit.theta_mean[lay.b.start + i],
            "s",
            label(f"b_{d}", bool(n)),
            f"Pace on {ref} at zero tyre age and no fuel; {n} clean laps behind it"
            + ("" if n else " (none: the field's median lap, a weak prior)")
            + ("; mostly set by the prior (see priors_dominant)" if f"b_{d}" in dominant else "")
            + f"; {base}.",
        )
    for c, name in enumerate(fit.compounds):
        j = lay.o.start + c
        if name != ref:
            ok = fit.offset_identified[name]
            params[f"o_{name}"] = fig(
                fit.theta_mean[j],
                "s",
                label(f"o_{name}", ok),
                f"Offset of {name} against {ref}; "
                + (
                    "identified: some driver ran both on clean laps"
                    if ok
                    else "not identified: no driver has run both on clean laps, so this is the "
                    + ("weekend prior" if from_weekend(f"o_{name}") else "prior default")
                )
                + weekend_note(f"o_{name}")
                + (
                    "; mostly set by the prior (see priors_dominant)"
                    if f"o_{name}" in dominant
                    else ""
                )
                + f"; {base}.",
            )
    for c, name in enumerate(fit.compounds):
        n = fit.n_obs[f"k_{name}"]
        dom = f"k_{name}" in fit.priors_dominant
        params[f"k_{name}"] = fig(
            fit.theta_mean[lay.k.start + c],
            "s/lap",
            label(f"k_{name}", bool(n)),
            f"Wear rate of {name}; {n} clean laps behind it"
            + weekend_note(f"k_{name}")
            + ("; mostly set by the prior (see priors_dominant)" if dom else "")
            + f"; {base}.",
        )
    n = fit.n_obs["f"]
    params["f"] = fig(
        fit.theta_mean[lay.f],
        "s/lap",
        label("f", bool(n)),
        "Fuel effect per lap of race remaining (fuel minus track evolution); "
        + ("mostly set by the prior (see priors_dominant); " if "f" in fit.priors_dominant else "")
        + f"{base}.",
    )

    influence = {
        name: Figure(
            value=float(v),
            unit="share",
            evidence="MODELLED",
            source=src,
            caveat="Share of the coefficient set by its prior, the diagonal of "
            f"H = (X'X + L)^-1 L of the ridge fit. {sim_cav}",
            mode="ex_ante",
        )
        for name, v in fit.prior_influence.items()
    }

    lo, hi = fit.pit_loss_range_s
    default = fit.pit_loss_source == "default"
    defn = (
        "Pit loss is the in-lap plus out-lap time minus twice the driver's median green lap, for "
    )
    n_own, need = fit.n_race_green_stops, cfg.pit_loss.min_green_stops
    few = (
        f"only {n_own} green stop{'' if n_own == 1 else 's'} visible, fewer than {need}, so "
        if n_own
        else "no green stop of this race visible yet, so "
    )
    where = {
        "race": f"{defn}the {fit.n_pit_losses} green stops visible at the cut",
        "circuit_history": f"{defn}the {fit.n_pit_losses} green stops in earlier races at this "
        f"circuit and layout ({few}earlier races at this circuit were used)",
        "default": f"Pit loss is the era default ({few}the era default was used; no earlier race "
        "at this circuit gives a stop)",
    }[fit.pit_loss_source]
    pit_loss = Figure(
        value=fit.pit_loss_s,
        unit="s",
        evidence="ASSUMED" if default else "INFERRED",
        source=f"{backend_name}: pit loss from {fit.pit_loss_source}",
        caveat=f"{where} (the in-lap and out-lap cross-check, used as the estimate in version "
        "one); the time over "
        "the bypassed stretch is not separated, so the safety-car discount is off. The range "
        f"drawn is {lo:.1f} to {hi:.1f} s. {sim_cav}",
        mode="ex_ante",
    )
    p_sc = _remaining_sc_probability(fit, cfg)
    h = fit.sc_hazard
    sc_hazard = Figure(
        value=p_sc,
        unit="probability",
        evidence="INFERRED" if h.source == "circuit_history" else "ASSUMED",
        source=f"{backend_name}: beta-binomial safety-car hazard per race phase ({h.source})",
        caveat="Probability that at least one safety car starts in the remaining laps, from a "
        "beta prior per race phase (ASSUMED placeholder values) updated by "
        + ("this circuit's earlier races and " if h.source == "circuit_history" else "")
        + f"the laps visible at the cut. {cfg.caveats.sc_per_lap}",
        mode="ex_ante",
    )
    return RaceModelState(
        race_id=fit.race_id,
        cut_lap=fit.cut_lap,
        backend_name=backend_name,
        params=params,
        prior_sources=dict(fit.prior_sources),
        prior_influence=influence,
        priors_dominant=list(fit.priors_dominant),
        pit_loss_s=pit_loss,
        sc_hazard=sc_hazard,
    )


# ---- cars at the cut ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Car:
    driver: str
    state: DriverState | None  # None when the tyre fitted is unseen (in-lap is the last lap)
    last_lap: int
    elapsed_s: float  # elapsed race time at the end of lap cut_lap (hidden laps estimated)
    age_next: float  # tyre age of the next lap, green-lap equivalents
    fuel_used: float  # fuel-equivalent laps burnt by the end of lap cut_lap


def _field_pace(vis: _Visible, cfg: StrategyConfig) -> float | None:
    laps = vis.laps
    ok = laps["lap_time_s"].notna() & laps["compound"].isin(cfg.compounds.dry)
    clean = laps[ok & laps["clean"]]
    pool = clean if len(clean) else laps[ok]
    return float(pool["lap_time_s"].median()) if len(pool) else None


def _pace(rows: pd.DataFrame, cfg: StrategyConfig, field_pace: float | None) -> float:
    w = cfg.fit.pace_window_laps
    plain = rows[
        rows["lap_time_s"].notna() & ~rows["pit_in"] & ~rows["pit_out"] & (rows["kind"] == 0)
    ]
    if len(plain):
        return float(plain["lap_time_s"].iloc[-w:].median())
    timed = rows[rows["lap_time_s"].notna()]
    if len(timed):
        return float(timed["lap_time_s"].iloc[-w:].median())
    if field_pace is None:
        raise ValueError("no timed lap is visible to estimate a pace from")
    return field_pace


def _car(vis: _Visible, cfg: StrategyConfig, driver: str, field_pace: float | None) -> _Car:
    rows = vis.laps[vis.laps["driver"] == driver]
    if rows.empty:
        raise DriverNotRunning(f"driver {driver!r} has no lap visible at cut {vis.cut_lap}")
    last = rows.iloc[-1]
    last_lap = int(last["lap"])
    if vis.cut_lap - last_lap > cfg.fit.rival_max_laps_down:
        raise DriverNotRunning(
            f"driver {driver!r} last finished lap {last_lap}, more than "
            f"{cfg.fit.rival_max_laps_down} laps before the cut at lap {vis.cut_lap}: not running"
        )
    if pd.isna(last["lap_end_s"]):
        raise ValueError(f"driver {driver!r} has no lap-end time on lap {last_lap}")
    n = cfg.neutralisation
    factor = {_GREEN: 1.0, _VSC: n.vsc_lap_factor, _SC: n.sc_lap_factor}
    pace = _pace(rows, cfg, field_pace)
    hidden = [vis.leader_kind.get(lap, _GREEN) for lap in range(last_lap + 1, vis.cut_lap + 1)]
    h_tyre, h_fuel = _weights(np.array(hidden, dtype=int), cfg)
    elapsed = float(last["lap_end_s"]) + sum(pace * factor[k] for k in hidden)
    fuel_used = float(last["fuel_before"] + last["w_fuel"] + h_fuel.sum())

    pits = rows[rows["pit_in"]]["lap"].astype(int).tolist()
    unknown = bool(last["pit_in"])
    if unknown:
        age_next = cfg.tyre_age.first_lap_age + float(h_tyre.sum())
        state = None
    else:
        age_next = float(last["age_gl"] + last["w_tyre"] + h_tyre.sum())
        current = rows[rows["stint_id"] == last["stint_id"]]["compound"].dropna()
        used = [c for c in dict.fromkeys(rows["compound"].dropna()) if c in cfg.compounds.dry]
        state = (
            DriverState(
                compounds_used=tuple(used),
                current_compound=str(current.iloc[-1]),
                stint_start_lap=(pits[-1] + 1) if pits else 1,
                stops_made=len(pits),
                stint_lengths_done=tuple(
                    int(b - a) for a, b in zip([0, *pits][:-1], pits, strict=True)
                ),
            )
            if len(current)
            else None
        )
    return _Car(driver, state, last_lap, elapsed, age_next, fuel_used)


def _rival_fallback_state(vis: _Visible, cfg: StrategyConfig, driver: str) -> DriverState:
    """The state of a rival whose fitted tyre is unseen: the reference compound is assumed."""
    rows = vis.laps[vis.laps["driver"] == driver]
    pits = rows[rows["pit_in"]]["lap"].astype(int).tolist()
    ref = cfg.compounds.reference
    used = [c for c in dict.fromkeys(rows["compound"].dropna()) if c in cfg.compounds.dry]
    return DriverState(
        compounds_used=tuple(dict.fromkeys([*used, ref])),
        current_compound=ref,
        stint_start_lap=(pits[-1] + 1) if pits else 1,
        stops_made=len(pits),
        stint_lengths_done=tuple(int(b - a) for a, b in zip([0, *pits][:-1], pits, strict=True)),
    )


def driver_state(store: RaceStore, cfg: StrategyConfig, driver: str, cut_lap: int) -> DriverState:
    """What `driver` has done by the cut, from the laps visible at it: the distinct dry compounds
    used (the current one included), the current compound, the first lap of the current stint
    (1 with no stop yet), the stops made and the lengths of the completed stints. Raises
    `DriverNotRunning` for a car with no visible lap or one that stopped running, and
    `TyreUnknownAtCut` when its last visible lap is an in-lap (the new tyre shows on the hidden
    out-lap)."""
    vis = _visible(store, cfg, cut_lap)
    car = _car(vis, cfg, driver, _field_pace(vis, cfg))
    if car.state is None:
        raise TyreUnknownAtCut(
            f"driver {driver!r} has just pitted: the tyre fitted shows on its out-lap, which the "
            f"time cut hides at cut {cut_lap}"
        )
    return car.state


def rival_drivers(
    store: RaceStore, cfg: StrategyConfig, fit: FitResult, driver: str, cut_lap: int
) -> tuple[str, ...]:
    """The rivals `build_sim_spec` puts in the sim for `driver`, in its order: every other driver
    of the fit still running at the cut, sorted by code."""
    vis = _visible(store, cfg, cut_lap)
    return _running_rivals(vis, cfg, fit, driver)


def rivals_with_assumed_tyre(
    store: RaceStore, cfg: StrategyConfig, fit: FitResult, driver: str, cut_lap: int
) -> tuple[str, ...]:
    """The rivals of `rival_drivers(...)` whose fitted tyre is hidden at the cut (their last
    visible lap is an in-lap) and so run on the reference compound in the sim, `ASSUMED`. Sorted
    by code, as the rivals are."""
    vis = _visible(store, cfg, cut_lap)
    field_pace = _field_pace(vis, cfg)
    return tuple(
        r
        for r in _running_rivals(vis, cfg, fit, driver)
        if _car(vis, cfg, r, field_pace).state is None
    )


def _running_rivals(
    vis: _Visible, cfg: StrategyConfig, fit: FitResult, driver: str
) -> tuple[str, ...]:
    out = []
    for d in fit.drivers:
        if d == driver:
            continue
        rows = vis.laps[vis.laps["driver"] == d]
        if rows.empty or vis.cut_lap - int(rows["lap"].iloc[-1]) > cfg.fit.rival_max_laps_down:
            continue
        out.append(d)
    return tuple(out)


# ---- the simulator input -----------------------------------------------------------------------


def _check_fit(fit: FitResult, store: RaceStore, cut_lap: int) -> None:
    if fit.race_id != store.race_id or fit.cut_lap != cut_lap:
        raise ValueError(
            f"the fit is for {fit.race_id!r} at cut {fit.cut_lap}, not {store.race_id!r} at "
            f"cut {cut_lap}"
        )


def _make_spec(
    vis: _Visible,
    cfg: StrategyConfig,
    fit: FitResult,
    target: str,
    rivals: tuple[str, ...],
    rival_strategies: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] | None,
    *,
    unseen_ok: bool = False,
) -> sim.SimSpec:
    """`unseen_ok` lets a target whose tyre is hidden run on the reference compound (a rival being
    shortlisted by `isolated_best_strategy`); otherwise it raises `TyreUnknownAtCut`."""
    if target not in fit.drivers:
        raise DriverNotRunning(f"driver {target!r} is not in the fit of {fit.race_id!r}")
    field_pace = _field_pace(vis, cfg)
    tgt = _car(vis, cfg, target, field_pace)
    if tgt.state is None and not unseen_ok:
        raise TyreUnknownAtCut(
            f"driver {target!r} has just pitted: the tyre fitted shows on its out-lap, which the "
            f"time cut hides at cut {vis.cut_lap}"
        )
    comp_idx = {c: i for i, c in enumerate(fit.compounds)}
    ref_idx = comp_idx[fit.reference]
    tgt_comp = comp_idx[tgt.state.current_compound] if tgt.state is not None else ref_idx
    lay = fit.layout

    # the parameter posterior of [target, rivals...] in the sim's layout
    sel = [lay.b.start + fit.drivers.index(d) for d in (target, *rivals)]
    sel += list(range(lay.o.start, lay.o.stop)) + list(range(lay.k.start, lay.k.stop)) + [lay.f]
    mean = fit.theta_mean[sel].copy()
    chol = chol_psd(fit.theta_cov[np.ix_(sel, sel)])

    cars = [_car(vis, cfg, r, field_pace) for r in rivals]
    offsets = np.array([c.elapsed_s - tgt.elapsed_s for c in cars], dtype=float)
    r_comp = np.empty(len(cars), dtype=np.int64)
    for i, c in enumerate(cars):
        r_comp[i] = comp_idx[c.state.current_compound] if c.state is not None else ref_idx
    r_age = np.array([c.age_next for c in cars], dtype=float)

    strategies = rival_strategies or {}
    width = max([len(strategies.get(r, ((), ()))[0]) for r in rivals] + [1])
    pit_laps = np.full((len(rivals), width), sim.NO_STOP, dtype=np.int64)
    pit_comps = np.zeros((len(rivals), width), dtype=np.int64)
    for i, r in enumerate(rivals):
        laps_, comps_ = strategies.get(r, ((), ()))
        pit_laps[i, : len(laps_)] = laps_
        pit_comps[i, : len(comps_)] = [comp_idx[c] for c in comps_]

    h = fit.sc_hazard
    neu, dirty, pl = cfg.neutralisation, cfg.dirty_air, cfg.pit_loss
    return sim.SimSpec(
        cut_lap=vis.cut_lap,
        total_laps=vis.total_laps,
        compounds=fit.compounds,
        theta_mean=mean,
        theta_chol=chol,
        target_compound=tgt_comp,
        target_age_next_lap=tgt.age_next,
        rival_offset_s=offsets,
        rival_compound=r_comp,
        rival_age_next_lap=r_age,
        rival_pit_laps=pit_laps,
        rival_pit_compounds=pit_comps,
        noise_sd_s=np.full(1 + len(rivals), fit.noise_sd_s),
        first_lap_age=cfg.tyre_age.first_lap_age,
        pit_loss_range_s=fit.pit_loss_range_s,
        t_seg_s=pl.t_seg_s,
        sc_lap_factor=neu.sc_lap_factor,
        vsc_lap_factor=neu.vsc_lap_factor,
        sc_duration_laps=neu.sc_default_duration_laps,
        vsc_duration_laps=neu.vsc_default_duration_laps,
        hazard_phase=hazard_phases(cfg, vis.cut_lap, vis.total_laps),
        sc_alpha=h.sc_alpha.copy(),
        sc_beta=h.sc_beta.copy(),
        vsc_alpha=h.vsc_alpha.copy(),
        vsc_beta=h.vsc_beta.copy(),
        dirty_gap_s=dirty.gap_s,
        dirty_penalty_s=dirty.penalty_s_per_lap,
        omega_sc=neu.omega_sc,
        omega_vsc=neu.omega_vsc,
        phi_sc=neu.phi_sc,
        phi_vsc=neu.phi_vsc,
        fuel_laps_next=float((vis.total_laps - 1) - tgt.fuel_used),
    )


def build_sim_spec(
    store: RaceStore,
    cfg: StrategyConfig,
    fit: FitResult,
    driver: str,
    cut_lap: int,
    rival_strategies: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] | None = None,
) -> sim.SimSpec:
    """The `SimSpec` for `driver` as the target at the cut, from the fit and the laps visible at it
    (see the module docstring for how each car's state at the cut is read).

    Rivals are `rival_drivers(...)`, in that order. `rival_strategies` maps a rival's code to its
    further stops, `(pit_laps, compound_names)`; a rival not in it makes no further stop. Raises
    `ValueError` when `fit` is for another race or cut, `DriverNotRunning` for a target that is not
    running and `TyreUnknownAtCut` when the target's fitted tyre is hidden by the time cut."""
    _check_fit(fit, store, cut_lap)
    vis = _visible(store, cfg, cut_lap)
    rivals = _running_rivals(vis, cfg, fit, driver)
    return _make_spec(vis, cfg, fit, driver, rivals, rival_strategies)


def isolated_best_strategy(
    store: RaceStore,
    cfg: StrategyConfig,
    fit: FitResult,
    driver: str,
    cut_lap: int,
    rule_config: RuleConfig,
) -> tuple[tuple[int, ...], tuple[str, ...]]:
    """A rival's best nominal strategy at the cut, ignoring every other car: among all legal
    alternatives (`enumerate_alternatives`, so the rule file applies), the one with the least
    total remaining time at the mean parameters, the mean pit loss, a green race and no noise. Ties
    break by the enumeration order (fewest stops, earliest laps, compound name). Returns
    `(pit_laps, compound_names)`; `((), ())` (stay out) when no alternative is legal. Shortlisting
    rivals this way is allowed (`ex_ante`); the target is never shortlisted. A rival that has just
    pitted is given the reference compound (see the module docstring)."""
    _check_fit(fit, store, cut_lap)
    vis = _visible(store, cfg, cut_lap)
    car = _car(vis, cfg, driver, _field_pace(vis, cfg))
    state = car.state if car.state is not None else _rival_fallback_state(vis, cfg, driver)
    spec = _make_spec(vis, cfg, fit, driver, (), None, unseen_ok=True)
    alts = enumerate_alternatives(
        state,
        cut_lap,
        vis.total_laps,
        fit.compounds,
        rule_config,
        cfg.enumeration.max_further_stops,
    )
    if len(alts) == 0:
        return (), ()
    totals, _ = sim.simulate_alternatives(
        sim.nominal_common(spec), spec, alts.pit_laps, alts.compounds
    )
    best = int(np.argmin(totals[:, 0]))
    act = alts.action(best)
    return tuple(act.pit_laps), tuple(act.compounds)

"""The race-simulation kernel: pure NumPy, vectorised, common random numbers made explicit.

Both the baseline backend and the brute-force reference in the tests import this module and
nothing else for the physics, so the two cannot differ in the model; the reference owns only the
enumeration and the tie-break (D52). The kernel is strategy-agnostic: it scores any array of
alternative stop sequences for the target driver against rivals on fixed strategies.

**Shape of a run.** Everything random and independent of the strategy is drawn once by
`draw_common(seed, n_runs, spec)` from one `numpy.random.default_rng(seed)`, in this fixed order:

1. parameters: `z ~ N(0, I)` of shape (n_runs, P), then `theta = mean + z @ chol.T` (one joint
   draw for the target, every rival, the compound offsets, the wear rates and the fuel effect);
2. the pit loss, uniform on `spec.pit_loss_range_s`, one value per run (shared by every car);
3. per-run, per-phase safety-car and VSC start probabilities, `Beta(alpha, beta)` (an alpha of 0
   switches that hazard off), then per-lap start uniforms for the SC and for the VSC;
4. lap-time noise, standard normal of shape (laps, cars, n_runs), scaled by `noise_sd_s`.

The same seed and spec give identical draws, and the draws never depend on the alternative being
scored: scoring one alternative, a subset or all of them, in any order or chunking, gives the same
rows. `score_alternatives` is then a deterministic function of the draws.

**Lap model** (docs/MATHEMATICAL_MODEL.md 3.1), for a car on compound c at tyre age a:

    t = b_d + o_c + k_c * a + f * r + eps

with `a` and `r` counted in green-lap equivalents (D03): a green lap adds 1, a VSC lap `omega_vsc`
(`phi_vsc` for fuel) and an SC lap `omega_sc` (`phi_sc`). On a neutralised lap the time is
`lap_factor * t` (D05: 1.4 for a VSC, 1.6 for an SC; applied to the car's own modelled green lap).
A stop at the end of lap p (the in-lap) adds the pit loss to lap p and fits a set of the chosen
compound at age `first_lap_age` from lap p + 1. Under a neutralisation the loss is reduced by the
D04 form `max(L - (F - 1) * t_seg, 0)` with that state's lap factor F. When the target starts a
lap within `dirty_gap_s` behind a rival (the nearest car ahead, from the rivals' fixed
trajectories), a green lap takes `dirty_penalty_s` longer.

**Simplifications** (each is stated again in the caveats of any result built on this kernel):

- Rivals run on their fixed ex_ante strategies and are unaffected by the target's strategy, beyond
  the target's dirty-air term. They do not delay each other.
- All cars complete the same number of laps from the cut; a lapped car is not given a lap fewer.
- A safety car or VSC is a per-lap state shared by the whole field: a start on lap j covers laps
  j .. j + duration - 1 (an SC wins over a VSC on a shared lap). A neutralisation already in
  progress at the cut is not represented.
- Cars keep their relative gaps scaled by the lap factor under a neutralisation; there is no
  bunching and no free pit stop beyond the D04 reduction.
- A tie in the finishing order goes to the rival when it was level with or ahead of the target on
  the road at the cut (`rival_offset_s <= 0`), else to the target.
- Position is 1 + the number of rivals with a smaller elapsed time; only the target is ranked.

Elapsed times are measured from the cut, with the target's elapsed time at the cut as zero:
`rival_offset_s` is each rival's elapsed race time at the cut minus the target's (negative when
the rival is ahead).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

NO_STOP = 0
"""Padding value of a pit-lap array: an unused stop slot. Used slots come first, strictly
increasing, and every real pit lap is at least 1."""

DEFAULT_CHUNK = 128
"""Alternatives scored per block: bounds memory at about chunk * n_runs floats per array."""

_STATE_GREEN, _STATE_VSC, _STATE_SC = 0, 1, 2


@dataclass(frozen=True)
class ThetaLayout:
    """Where each parameter sits in the parameter vector `theta` of length `size`: driver bases
    `b` (the target first, then the rivals in order), compound offsets `o` and wear rates `k` (one
    per compound, in `spec.compounds` order; the reference compound's offset is simply 0 in the
    mean and 0 in the Cholesky factor) and the fuel effect `f`."""

    b: slice
    o: slice
    k: slice
    f: int
    size: int


def theta_layout(n_rivals: int, n_compounds: int) -> ThetaLayout:
    nb = 1 + n_rivals
    return ThetaLayout(
        b=slice(0, nb),
        o=slice(nb, nb + n_compounds),
        k=slice(nb + n_compounds, nb + 2 * n_compounds),
        f=nb + 2 * n_compounds,
        size=nb + 2 * n_compounds + 1,
    )


@dataclass(frozen=True, eq=False)
class SimSpec:
    """Everything the kernel needs, as arrays and numbers (no DataFrames, no config objects).

    Race and compounds
        `cut_lap`: last lap read (laps cut_lap + 1 .. total_laps are simulated);
        `compounds`: names, which index every compound array; the reference compound is whichever
        has offset 0 in the mean.
    Parameter posterior
        `theta_mean` (P,), `theta_chol` (P, P): lower Cholesky factor of the covariance, laid out
        by `theta_layout(n_rivals, n_compounds)`. A zero factor gives fixed parameters.
    Target
        `target_compound` (index), `target_age_next_lap`: the age the next lap runs at, in the
        baseline's convention (green-lap equivalents).
    Rivals (R of them), on fixed strategies
        `rival_offset_s` (R,), `rival_compound` (R,), `rival_age_next_lap` (R,),
        `rival_pit_laps` (R, Sr) with `NO_STOP` padding and `rival_pit_compounds` (R, Sr).
    Noise
        `noise_sd_s` (1 + R,): lap-time noise per car, target first (independent each lap).
    Stops
        `first_lap_age`: age at which the first lap on a fresh set runs (the age convention, 0 or
        1); `pit_loss_range_s` (lo, hi): pit loss is uniform on it; `t_seg_s`: time over the
        stretch the pit lane bypasses, for the D04 reduction under a neutralisation.
    Neutralisations
        `sc_lap_factor`, `vsc_lap_factor`; `sc_duration_laps`, `vsc_duration_laps`;
        `hazard_phase` (laps,) maps each simulated lap to a phase index; `sc_alpha`, `sc_beta`,
        `vsc_alpha`, `vsc_beta` (phases,) are the beta posteriors of the per-lap start
        probability. `omega_*` and `phi_*` are the D03 tyre and fuel weights of a neutralised lap
        (default 1.0: count every lap as a green lap).
    Traffic
        `dirty_gap_s`, `dirty_penalty_s`.
    Fuel
        `fuel_laps_next`: fuel-equivalent laps remaining for the next lap; `None` means a green
        race so far, `total_laps - cut_lap - 1`.
    """

    cut_lap: int
    total_laps: int
    compounds: tuple[str, ...]
    theta_mean: np.ndarray
    theta_chol: np.ndarray
    target_compound: int
    target_age_next_lap: float
    rival_offset_s: np.ndarray
    rival_compound: np.ndarray
    rival_age_next_lap: np.ndarray
    rival_pit_laps: np.ndarray
    rival_pit_compounds: np.ndarray
    noise_sd_s: np.ndarray
    first_lap_age: float
    pit_loss_range_s: tuple[float, float]
    t_seg_s: float
    sc_lap_factor: float
    vsc_lap_factor: float
    sc_duration_laps: int
    vsc_duration_laps: int
    hazard_phase: np.ndarray
    sc_alpha: np.ndarray
    sc_beta: np.ndarray
    vsc_alpha: np.ndarray
    vsc_beta: np.ndarray
    dirty_gap_s: float
    dirty_penalty_s: float
    omega_sc: float = 1.0
    omega_vsc: float = 1.0
    phi_sc: float = 1.0
    phi_vsc: float = 1.0
    fuel_laps_next: float | None = None

    @property
    def n_laps(self) -> int:
        return self.total_laps - self.cut_lap

    @property
    def n_rivals(self) -> int:
        return len(self.rival_offset_s)

    @property
    def n_compounds(self) -> int:
        return len(self.compounds)

    def __post_init__(self) -> None:
        def need(ok: bool, msg: str) -> None:
            if not ok:
                raise ValueError(msg)

        r, k = self.n_rivals, self.n_compounds
        p = theta_layout(r, k).size
        need(0 <= self.cut_lap < self.total_laps, "cut_lap is in [0, total_laps)")
        need(k >= 1, "at least one compound")
        need(self.theta_mean.shape == (p,), f"theta_mean has shape ({p},)")
        need(self.theta_chol.shape == (p, p), f"theta_chol has shape ({p}, {p})")
        need(0 <= self.target_compound < k, "target_compound is a compound index")
        need(self.rival_compound.shape == (r,), "rival_compound has one entry per rival")
        need(self.rival_age_next_lap.shape == (r,), "rival_age_next_lap has one entry per rival")
        need(
            self.rival_pit_laps.ndim == 2 and self.rival_pit_laps.shape[0] == r,
            "rival_pit_laps has shape (n_rivals, n_stops)",
        )
        need(
            self.rival_pit_compounds.shape == self.rival_pit_laps.shape,
            "rival_pit_compounds matches rival_pit_laps",
        )
        need(self.noise_sd_s.shape == (1 + r,), "noise_sd_s has one entry per car")
        lo, hi = self.pit_loss_range_s
        need(0 <= lo <= hi, "pit_loss_range_s is (lo, hi) with 0 <= lo <= hi")
        need(self.hazard_phase.shape == (self.n_laps,), "hazard_phase has one entry per lap")
        ph = len(self.sc_alpha)
        need(
            all(len(a) == ph for a in (self.sc_beta, self.vsc_alpha, self.vsc_beta)),
            "hazard alpha and beta arrays share one length",
        )
        need(
            self.hazard_phase.min(initial=0) >= 0 and self.hazard_phase.max(initial=0) < ph,
            "hazard_phase indexes the hazard arrays",
        )
        need(
            min(self.sc_alpha.min(initial=0), self.vsc_alpha.min(initial=0)) >= 0
            and min(self.sc_beta.min(initial=1), self.vsc_beta.min(initial=1)) > 0,
            "alpha is at least 0 (0 means no hazard) and beta is above 0",
        )
        need(self.sc_lap_factor > 1 and self.vsc_lap_factor > 1, "lap factors are above 1")
        need(self.sc_duration_laps >= 1 and self.vsc_duration_laps >= 1, "durations are >= 1 lap")
        _check_stops(
            self.rival_pit_laps,
            self.rival_pit_compounds,
            self.cut_lap,
            self.total_laps,
            k,
            "rival",
        )


@dataclass(frozen=True, eq=False)
class CommonDraws:
    """The strategy-independent random draws of one seed (see the module docstring).

    `theta` (n_runs, P); `pit_loss_s` (n_runs,); `neutral_state` (laps, n_runs) int8, 0 green,
    1 VSC, 2 SC, the same for every car; `noise_s` (laps, cars, n_runs), already scaled, car 0 is
    the target. Arrays are read-only.
    """

    seed: int | None
    n_runs: int
    theta: np.ndarray
    pit_loss_s: np.ndarray
    neutral_state: np.ndarray
    noise_s: np.ndarray


@dataclass(frozen=True, eq=False)
class LapTrace:
    """One scenario at its mean parameters, one entry per simulated lap (end of lap):
    `laps` (the lap numbers), `gap_to_leader_s` (target's elapsed time minus the leader's) and
    `position` (1 is the lead)."""

    laps: np.ndarray
    gap_to_leader_s: np.ndarray
    position: np.ndarray


# ---- validation ------------------------------------------------------------------------------


def _check_stops(
    pit_laps: np.ndarray,
    compounds: np.ndarray,
    cut_lap: int,
    total_laps: int,
    n_compounds: int,
    who: str,
) -> None:
    if pit_laps.ndim != 2 or compounds.shape != pit_laps.shape:
        raise ValueError(f"{who} pit laps and compounds are 2-D arrays of one shape")
    if pit_laps.size == 0:
        return
    if compounds.min() < 0 or compounds.max() >= n_compounds:
        raise ValueError(f"{who} compound index out of range (0 to {n_compounds - 1})")
    used = pit_laps != NO_STOP
    if (used & (pit_laps <= cut_lap)).any():
        raise ValueError(f"a {who} stop must come after the cut (lap {cut_lap})")
    if (pit_laps >= total_laps).any():
        raise ValueError(f"a {who} stop must come before the last lap ({total_laps})")
    if (pit_laps < 0).any():
        raise ValueError(f"a {who} pit lap is not negative")
    if pit_laps.shape[1] > 1:
        a, b = pit_laps[:, :-1], pit_laps[:, 1:]
        if (used[:, 1:] & ~used[:, :-1]).any() or (used[:, 1:] & (b <= a)).any():
            raise ValueError(
                f"{who} pit laps must be strictly increasing with unused slots (0) last"
            )


# ---- draws -----------------------------------------------------------------------------------


def _neutral_state(
    starts_sc: np.ndarray, starts_vsc: np.ndarray, d_sc: int, d_vsc: int
) -> np.ndarray:
    """(laps, runs) int8 state from the per-lap start flags of shape (runs, laps)."""

    def active(starts: np.ndarray, d: int) -> np.ndarray:
        n, n_laps = starts.shape
        cs = np.concatenate([np.zeros((n, 1), dtype=np.int32), np.cumsum(starts, axis=1)], axis=1)
        j = np.arange(n_laps)
        return (cs[:, j + 1] - cs[:, np.maximum(j + 1 - d, 0)]) > 0

    sc, vsc = active(starts_sc, d_sc), active(starts_vsc, d_vsc)
    state = np.where(sc, _STATE_SC, np.where(vsc, _STATE_VSC, _STATE_GREEN)).astype(np.int8)
    return np.ascontiguousarray(state.T)


def draw_common(
    seed: int, n_runs: int, spec: SimSpec, forced_neutral: np.ndarray | None = None
) -> CommonDraws:
    """Draw everything random and independent of the strategy, once, from `default_rng(seed)`,
    in the order the module docstring fixes. Same seed and spec give identical arrays.

    `forced_neutral` (laps,) imposes a known neutralisation state on every run (0 green, 1 VSC,
    2 SC, one entry per simulated lap): the hindsight half of an audit replays the realised safety
    cars this way. Every random number is still drawn in the same order, so the parameters, pit
    losses and noise are identical to the draws without it; only `neutral_state` is replaced."""
    if n_runs < 1:
        raise ValueError("n_runs is at least 1")
    if forced_neutral is not None:
        forced_neutral = np.asarray(forced_neutral)
        if forced_neutral.shape != (spec.n_laps,):
            raise ValueError(f"forced_neutral has one entry per simulated lap ({spec.n_laps})")
        if not np.isin(forced_neutral, (_STATE_GREEN, _STATE_VSC, _STATE_SC)).all():
            raise ValueError("forced_neutral holds states 0 (green), 1 (VSC) or 2 (SC)")
    rng = np.random.default_rng(seed)
    n, n_laps = n_runs, spec.n_laps
    n_cars = 1 + spec.n_rivals
    p = spec.theta_mean.shape[0]

    z = rng.standard_normal((n, p))
    theta = spec.theta_mean[None, :] + z @ spec.theta_chol.T

    lo, hi = spec.pit_loss_range_s
    pit_loss = rng.uniform(lo, hi, size=n)

    n_ph = len(spec.sc_alpha)

    def beta_draw(alpha: np.ndarray, beta: np.ndarray) -> np.ndarray:
        on = alpha > 0
        p_run = rng.beta(np.where(on, alpha, 1.0), np.where(on, beta, 1.0), size=(n, n_ph))
        return p_run * on[None, :]

    p_sc = beta_draw(spec.sc_alpha, spec.sc_beta)
    p_vsc = beta_draw(spec.vsc_alpha, spec.vsc_beta)
    u_sc = rng.random((n, n_laps))
    u_vsc = rng.random((n, n_laps))
    state = _neutral_state(
        u_sc < p_sc[:, spec.hazard_phase],
        u_vsc < p_vsc[:, spec.hazard_phase],
        spec.sc_duration_laps,
        spec.vsc_duration_laps,
    )
    if forced_neutral is not None:
        state = np.ascontiguousarray(np.repeat(forced_neutral.astype(np.int8)[:, None], n, axis=1))

    noise = rng.standard_normal((n_laps, n_cars, n)) * spec.noise_sd_s[None, :, None]

    for a in (theta, pit_loss, state, noise):
        a.setflags(write=False)
    return CommonDraws(seed, n, theta, pit_loss, state, noise)


def nominal_common(spec: SimSpec) -> CommonDraws:
    """One 'draw' at the mean: mean parameters, the mean pit loss, a green race and no noise.
    Used for the projected trace; it consumes no random numbers."""
    lo, hi = spec.pit_loss_range_s
    n_laps, n_cars = spec.n_laps, 1 + spec.n_rivals
    return CommonDraws(
        seed=None,
        n_runs=1,
        theta=spec.theta_mean[None, :].copy(),
        pit_loss_s=np.array([(lo + hi) / 2.0]),
        neutral_state=np.zeros((n_laps, 1), dtype=np.int8),
        noise_s=np.zeros((n_laps, n_cars, 1)),
    )


# ---- the lap loop ----------------------------------------------------------------------------


class _Dirty:
    """The rivals' fixed trajectories, prepared for the dirty-air lookup. The target is in dirty
    air at the start of a lap when the nearest rival ahead (strictly smaller elapsed time) is closer
    than `gap_s`; that is when some rival lies strictly behind the target's elapsed time by less
    than `gap_s` (subtraction is monotone, so the nearest rival is the closest one). It is tested
    rival by rival on whole (car, run) arrays, which beats a per-query binary search."""

    def __init__(self, rival_elapsed: np.ndarray, gap_s: float, penalty_s: float) -> None:
        # rival_elapsed: (laps + 1, R, runs), elapsed at the start of each lap and at the flag
        n_laps = rival_elapsed.shape[0] - 1
        self.starts = np.ascontiguousarray(rival_elapsed[:n_laps])  # (laps, R, runs)
        self.gap_s, self.penalty_s = gap_s, penalty_s

    def penalty(self, lap_idx: int, elapsed: np.ndarray) -> np.ndarray:
        """Boolean (car, run): True where the nearest car ahead (a rival with a strictly smaller
        elapsed time) is closer than `gap_s`."""
        dd = np.empty(elapsed.shape)
        above = np.empty(elapsed.shape, dtype=bool)
        close = np.empty(elapsed.shape, dtype=bool)
        out = np.zeros(elapsed.shape, dtype=bool)
        for rival in self.starts[lap_idx]:
            np.subtract(elapsed, rival, out=dd)
            np.greater(dd, 0.0, out=above)
            np.less(dd, self.gap_s, out=close)
            np.logical_and(above, close, out=above)
            np.logical_or(out, above, out=out)
        return out


def _factors(common: CommonDraws, spec: SimSpec) -> tuple[np.ndarray, ...]:
    """Per-lap, per-run arrays (laps, runs) from the neutralisation state: lap factor, tyre-age
    weight, and fuel-equivalent laps remaining at the start of the lap."""
    st = common.neutral_state
    fac = np.select(
        [st == _STATE_VSC, st == _STATE_SC], [spec.vsc_lap_factor, spec.sc_lap_factor], 1.0
    )
    w_tyre = np.select([st == _STATE_VSC, st == _STATE_SC], [spec.omega_vsc, spec.omega_sc], 1.0)
    w_fuel = np.select([st == _STATE_VSC, st == _STATE_SC], [spec.phi_vsc, spec.phi_sc], 1.0)
    r0 = spec.total_laps - spec.cut_lap - 1 if spec.fuel_laps_next is None else spec.fuel_laps_next
    r = r0 - (np.cumsum(w_fuel, axis=0) - w_fuel)  # fuel burnt before each lap
    return fac, w_tyre, r


def _run(
    common: CommonDraws,
    spec: SimSpec,
    *,
    b: np.ndarray,
    noise: np.ndarray,
    comp0: np.ndarray,
    age0: np.ndarray,
    pit_laps: np.ndarray,
    pit_comps: np.ndarray,
    dirty: _Dirty | None = None,
    record: bool = False,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Simulate C cars (rows) over every run from the cut to the flag.

    `b` is (C, runs) or (1, runs); `noise` (laps, C or 1, runs); `comp0`, `age0` (C,); pit arrays
    (C, S). Returns the elapsed time at the flag (C, runs) and, with `record`, the elapsed time at
    the start of every lap and at the flag (laps + 1, C, runs)."""
    lay = theta_layout(spec.n_rivals, spec.n_compounds)
    n_cars = pit_laps.shape[0]
    n_runs = common.n_runs
    o_t = np.ascontiguousarray(common.theta[:, lay.o].T)  # (K, runs)
    k_t = np.ascontiguousarray(common.theta[:, lay.k].T)
    f = common.theta[:, lay.f]
    fac, w_tyre, r = _factors(common, spec)
    green = common.neutral_state == _STATE_GREEN

    rows = np.arange(n_cars)
    comp_tab = np.concatenate([comp0[:, None], pit_comps], axis=1)  # (C, S + 1)
    big = np.iinfo(np.int64).max
    next_tab = np.concatenate(
        [np.where(pit_laps != NO_STOP, pit_laps, big), np.full((n_cars, 1), big)], axis=1
    )
    stint = np.zeros(n_cars, dtype=np.intp)
    age = np.repeat(age0.astype(float)[:, None], n_runs, axis=1)
    cum = np.zeros((n_cars, n_runs))
    trace = np.zeros((spec.n_laps + 1, n_cars, n_runs)) if record else None
    neutral = (fac != 1.0).any(axis=1)  # laps where some run is neutralised
    for j in range(spec.n_laps):
        if trace is not None:
            trace[j] = cum
        lap = spec.cut_lap + 1 + j
        comp = comp_tab[rows, stint]
        t = k_t[comp]
        t *= age
        t += o_t[comp]
        t += b + (f * r[j])[None, :] + noise[j]
        if dirty is not None:
            t += (dirty.penalty(j, cum) & green[j][None, :]) * dirty.penalty_s
        if neutral[j]:
            t *= fac[j][None, :]
        pits = np.flatnonzero(next_tab[rows, stint] == lap)
        if pits.size:
            t[pits] += np.maximum(common.pit_loss_s - (fac[j] - 1.0) * spec.t_seg_s, 0.0)[None, :]
        cum = cum + t
        age += w_tyre[j][None, :]
        if pits.size:
            age[pits] = spec.first_lap_age
            stint[pits] += 1
    if trace is not None:
        trace[spec.n_laps] = cum
    return cum, trace


def _rivals(
    common: CommonDraws, spec: SimSpec, record: bool
) -> tuple[np.ndarray, np.ndarray | None]:
    """Rival trajectories: elapsed time at the flag (R, runs), offsets included, and with
    `record` at the start of every lap (laps + 1, R, runs)."""
    lay = theta_layout(spec.n_rivals, spec.n_compounds)
    off = spec.rival_offset_s
    if spec.n_rivals == 0:
        return np.zeros((0, common.n_runs)), (
            np.zeros((spec.n_laps + 1, 0, common.n_runs)) if record else None
        )
    cum, trace = _run(
        common,
        spec,
        b=common.theta[:, lay.b][:, 1:].T,
        noise=common.noise_s[:, 1:, :],
        comp0=spec.rival_compound,
        age0=spec.rival_age_next_lap,
        pit_laps=spec.rival_pit_laps,
        pit_comps=spec.rival_pit_compounds,
        record=record,
    )
    return cum + off[:, None], None if trace is None else trace + off[None, :, None]


def rival_totals(common: CommonDraws, spec: SimSpec) -> np.ndarray:
    """Each rival's elapsed race time at the flag, on its fixed strategy: (n_runs, n_rivals).
    Measured on the target's clock, so it already includes `rival_offset_s` and is directly
    comparable with the target's total from `simulate_alternatives`."""
    return np.ascontiguousarray(_rivals(common, spec, record=False)[0].T)


@dataclass(frozen=True, eq=False)
class PreparedRivals:
    """The rivals' trajectories and dirty-air lookup of one (draws, spec) pair, built once by
    `prepare_rivals` and shared by every `simulate_alternatives` call on that pair."""

    riv: np.ndarray  # (runs, R) elapsed at the flag
    dirty: _Dirty | None


def prepare_rivals(common: CommonDraws, spec: SimSpec) -> PreparedRivals:
    riv_end, riv_trace = _rivals(common, spec, record=spec.dirty_penalty_s > 0)
    dirty = (
        _Dirty(riv_trace, spec.dirty_gap_s, spec.dirty_penalty_s)
        if riv_trace is not None and spec.n_rivals > 0
        else None
    )
    return PreparedRivals(riv_end.T, dirty)


def simulate_alternatives(
    common: CommonDraws,
    spec: SimSpec,
    alt_pit_laps: np.ndarray,
    alt_compounds: np.ndarray,
    chunk: int = DEFAULT_CHUNK,
    prepared: PreparedRivals | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """The target's total remaining time and finishing position under each alternative.

    `alt_pit_laps` (A, S) holds the in-laps of up to S further stops, `NO_STOP` (0) padding the
    unused slots at the end of each row; `alt_compounds` (A, S) holds the compound index fitted at
    each. A row of all `NO_STOP` is "stay out to the flag". Returns `(totals, positions)`, shapes
    (A, n_runs): totals in seconds from the cut, positions 1-based ints. Alternatives are scored
    in blocks of `chunk` (bounding memory); the result does not depend on `chunk` or on which
    other alternatives are scored.
    """
    alt_pit_laps = np.asarray(alt_pit_laps)
    alt_compounds = np.asarray(alt_compounds)
    _check_stops(
        alt_pit_laps, alt_compounds, spec.cut_lap, spec.total_laps, spec.n_compounds, "alternative"
    )
    if chunk < 1:
        raise ValueError("chunk is at least 1")
    n_alt = alt_pit_laps.shape[0]
    n_runs = common.n_runs
    lay = theta_layout(spec.n_rivals, spec.n_compounds)
    totals = np.empty((n_alt, n_runs))
    positions = np.empty((n_alt, n_runs), dtype=np.int32)
    if n_alt == 0:
        return totals, positions

    if prepared is None:
        prepared = prepare_rivals(common, spec)
    dirty, riv = prepared.dirty, prepared.riv  # riv (runs, R)
    rival_wins_tie = spec.rival_offset_s <= 0  # (R,)
    b = common.theta[:, lay.b.start][None, :]
    noise = common.noise_s[:, :1, :]

    for s in range(0, n_alt, chunk):
        e = min(s + chunk, n_alt)
        pl, pc = alt_pit_laps[s:e], alt_compounds[s:e]
        cum, _ = _run(
            common,
            spec,
            b=b,
            noise=noise,
            comp0=np.full(e - s, spec.target_compound),
            age0=np.full(e - s, spec.target_age_next_lap),
            pit_laps=pl,
            pit_comps=pc,
            dirty=dirty,
        )
        totals[s:e] = cum
        t = cum[:, :, None]
        ahead = (riv[None, :, :] < t) | ((riv[None, :, :] == t) & rival_wins_tie[None, None, :])
        positions[s:e] = 1 + ahead.sum(axis=2, dtype=np.int32)
    return totals, positions


def score_alternatives(
    common: CommonDraws,
    spec: SimSpec,
    alt_pit_laps: np.ndarray,
    alt_compounds: np.ndarray,
    chunk: int = DEFAULT_CHUNK,
) -> np.ndarray:
    """The target's finishing position (int, 1 is the win) under each alternative and each run:
    shape (A, n_runs). See `simulate_alternatives` for the arguments."""
    return simulate_alternatives(common, spec, alt_pit_laps, alt_compounds, chunk)[1]


def lap_trace(spec: SimSpec, pit_laps: np.ndarray, compounds: np.ndarray) -> LapTrace:
    """The projected trace of one scenario at the mean parameters: a green race, the mean pit loss
    and no noise (so it consumes no random numbers). `pit_laps` and `compounds` are 1-D, one
    scenario's stops, `NO_STOP` padding the end. The gap and position are at the end of each
    simulated lap, with the dirty-air term applied as in the scoring."""
    pit_laps = np.asarray(pit_laps).reshape(1, -1)
    compounds = np.asarray(compounds).reshape(1, -1)
    _check_stops(pit_laps, compounds, spec.cut_lap, spec.total_laps, spec.n_compounds, "scenario")
    common = nominal_common(spec)
    lay = theta_layout(spec.n_rivals, spec.n_compounds)
    riv_end, riv_trace = _rivals(common, spec, record=True)
    dirty = (
        _Dirty(riv_trace, spec.dirty_gap_s, spec.dirty_penalty_s)
        if spec.dirty_penalty_s > 0 and spec.n_rivals > 0
        else None
    )
    _, tgt = _run(
        common,
        spec,
        b=common.theta[:, lay.b.start][None, :],
        noise=common.noise_s[:, :1, :],
        comp0=np.array([spec.target_compound]),
        age0=np.array([spec.target_age_next_lap]),
        pit_laps=pit_laps,
        pit_comps=compounds,
        dirty=dirty,
        record=True,
    )
    assert tgt is not None and riv_trace is not None
    t_end = tgt[1:, 0, 0]  # (laps,)
    r_end = riv_trace[1:, :, 0]  # (laps, R)
    leader = np.minimum(t_end, r_end.min(axis=1)) if spec.n_rivals else t_end
    wins_tie = spec.rival_offset_s <= 0
    ahead = (r_end < t_end[:, None]) | ((r_end == t_end[:, None]) & wins_tie[None, :])
    laps = np.arange(spec.cut_lap + 1, spec.total_laps + 1)
    return LapTrace(laps, t_end - leader, (1 + ahead.sum(axis=1)).astype(np.int32))

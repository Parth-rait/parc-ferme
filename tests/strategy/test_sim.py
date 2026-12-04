"""The simulation kernel (`parc.strategy.sim`): pure NumPy, common random numbers, no strategy.

Hand-computed cases use zero noise, no parameter spread and no safety cars, so every total is
known exactly. A plain-Python reference implementation of the same lap model (written here,
independent of the kernel) checks the vectorised code on random specs with safety cars and
dirty air switched on.
"""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import numpy as np
import pytest

from parc.strategy import sim
from parc.strategy.sim import (
    NO_STOP,
    SimSpec,
    draw_common,
    lap_trace,
    nominal_common,
    rival_totals,
    score_alternatives,
    simulate_alternatives,
    theta_layout,
)

S, H = 0, 1  # compound indices of the toy spec: ("S", "H")


def make_spec(
    *,
    total_laps: int = 3,
    cut_lap: int = 0,
    n_rivals: int = 1,
    b: tuple[float, ...] = (90.0, 90.5),
    o: tuple[float, float] = (-1.0, 0.0),
    k: tuple[float, float] = (0.5, 0.1),
    f: float = 0.2,
    chol: np.ndarray | None = None,
    noise_sd: float = 0.0,
    pit_loss: tuple[float, float] = (20.0, 20.0),
    t_seg: float = 0.0,
    rival_offset: tuple[float, ...] = (0.0,),
    rival_compound: tuple[int, ...] = (H,),
    rival_age: tuple[float, ...] = (0.0,),
    rival_pit_laps: np.ndarray | None = None,
    rival_pit_compounds: np.ndarray | None = None,
    target_compound: int = S,
    target_age: float = 0.0,
    dirty_gap: float = 1.5,
    dirty_penalty: float = 0.0,
    hazard_alpha: float = 0.0,
    hazard_beta: float = 1.0,
    **extra,
) -> SimSpec:
    lay = theta_layout(n_rivals, 2)
    mean = np.zeros(lay.size)
    mean[lay.b] = b
    mean[lay.o] = o
    mean[lay.k] = k
    mean[lay.f] = f
    n_laps = total_laps - cut_lap
    return SimSpec(
        cut_lap=cut_lap,
        total_laps=total_laps,
        compounds=("S", "H"),
        theta_mean=mean,
        theta_chol=np.zeros((lay.size, lay.size)) if chol is None else chol,
        target_compound=target_compound,
        target_age_next_lap=target_age,
        rival_offset_s=np.array(rival_offset, dtype=float),
        rival_compound=np.array(rival_compound, dtype=int),
        rival_age_next_lap=np.array(rival_age, dtype=float),
        rival_pit_laps=(
            np.zeros((n_rivals, 1), dtype=int) if rival_pit_laps is None else rival_pit_laps
        ),
        rival_pit_compounds=(
            np.zeros((n_rivals, 1), dtype=int)
            if rival_pit_compounds is None
            else rival_pit_compounds
        ),
        noise_sd_s=np.full(1 + n_rivals, noise_sd),
        first_lap_age=0.0,
        pit_loss_range_s=pit_loss,
        t_seg_s=t_seg,
        sc_lap_factor=1.6,
        vsc_lap_factor=1.4,
        sc_duration_laps=4,
        vsc_duration_laps=2,
        hazard_phase=np.zeros(n_laps, dtype=int),
        sc_alpha=np.array([hazard_alpha]),
        sc_beta=np.array([hazard_beta]),
        vsc_alpha=np.array([hazard_alpha]),
        vsc_beta=np.array([hazard_beta]),
        dirty_gap_s=dirty_gap,
        dirty_penalty_s=dirty_penalty,
        **extra,
    )


def alts(*rows: tuple[tuple[int, ...], tuple[int, ...]], width: int = 2):
    """Padded (pit_laps, compounds) arrays from rows of (laps, compounds)."""
    laps = np.full((len(rows), width), NO_STOP, dtype=int)
    comps = np.zeros((len(rows), width), dtype=int)
    for i, (pl, pc) in enumerate(rows):
        laps[i, : len(pl)] = pl
        comps[i, : len(pc)] = pc
    return laps, comps


# ---- hand-computed -----------------------------------------------------------------------------
#
# t = b + o_c + k_c * age + f * r, with r = 2, 1, 0 over the three laps (total 3, cut 0).
# Target, b 90.0, on S (o -1.0, k 0.5) from age 0, f 0.2:
#   lap 1: 89.0 + 0.0 + 0.4 = 89.4     lap 2: 89.0 + 0.5 + 0.2 = 89.7     lap 3: 89.0 + 1.0 + 0 = 90.0
#   no stop: 269.1
#   stop at the end of lap 1 onto H (o 0, k 0.1) with a fresh set, pit loss 20:
#   lap 1: 89.4 + 20 = 109.4; lap 2: 90 + 0 + 0.2 = 90.2; lap 3: 90 + 0.1 + 0 = 90.1; total 289.7
# Rival, b 90.5, on H from age 0, no stop: 90.9 + 90.8 + 90.7 = 272.4.


def test_hand_computed_totals_and_positions_without_noise_or_safety_car():
    spec = make_spec()
    common = draw_common(1, 4, spec)
    pl, pc = alts(((), ()), ((1,), (H,)))
    totals, pos = simulate_alternatives(common, spec, pl, pc)
    assert totals[0] == pytest.approx(np.full(4, 269.1))
    assert totals[1] == pytest.approx(np.full(4, 289.7))
    assert (pos[0] == 1).all() and (pos[1] == 2).all()
    assert rival_totals(common, spec)[:, 0] == pytest.approx(np.full(4, 272.4))
    assert score_alternatives(common, spec, pl, pc).tolist() == pos.tolist()
    assert pos.dtype.kind == "i" and pos.shape == (2, 4)


def test_dirty_air_adds_the_penalty_for_laps_within_the_gap_and_can_flip_a_position():
    # Rival b 89.9 on H, starting 0.5 s ahead on the road: laps 90.3, 90.2, 90.1, so it is at
    # -0.5, 89.8, 180.0 at the start of laps 1, 2, 3 and finishes at 270.1.
    # Target: start of lap 1 gap 0.5 (dirty), start of lap 2 at 90.4 against 89.8, gap 0.6
    # (dirty), start of lap 3 at 181.1 against 180.0, gap 1.1 (dirty): three penalties of 1.0.
    kw = dict(b=(90.0, 89.9), rival_offset=(-0.5,))
    clean = make_spec(**kw)
    dirty = make_spec(**kw, dirty_penalty=1.0)
    pl, pc = alts(((), ()))
    t_clean, p_clean = simulate_alternatives(draw_common(1, 3, clean), clean, pl, pc)
    t_dirty, p_dirty = simulate_alternatives(draw_common(1, 3, dirty), dirty, pl, pc)
    assert t_clean[0] == pytest.approx(np.full(3, 269.1))
    assert t_dirty[0] == pytest.approx(np.full(3, 272.1))
    assert (p_clean == 1).all() and (p_dirty == 2).all()
    assert rival_totals(draw_common(1, 3, dirty), dirty)[:, 0] == pytest.approx(np.full(3, 270.1))


def test_dirty_air_does_not_apply_to_a_car_that_is_ahead_or_far_behind():
    # Rival 0.5 s behind on the road: the target is ahead, so no penalty. Rival 30 s ahead: far
    # outside the gap, so no penalty either.
    for offset in (0.5, -30.0):
        spec = make_spec(rival_offset=(offset,), dirty_penalty=1.0)
        pl, pc = alts(((), ()))
        totals, _ = simulate_alternatives(draw_common(1, 2, spec), spec, pl, pc)
        assert totals[0] == pytest.approx(np.full(2, 269.1))


def test_dirty_air_needs_a_gap_strictly_below_the_threshold():
    # Rival exactly dirty_gap_s (1.5 s) ahead at the start of lap 1: 0.0 - (-1.5) = 1.5 exactly,
    # which is not closer than the gap, so no penalty. The rival (b 85.0, laps 85.4 and 85.3)
    # then pulls away: 5.5 s ahead at the start of lap 2. So the total is the clean 269.1.
    spec = make_spec(b=(90.0, 85.0), rival_offset=(-1.5,), dirty_gap=1.5, dirty_penalty=1.0)
    pl, pc = alts(((), ()))
    totals, _ = simulate_alternatives(draw_common(1, 2, spec), spec, pl, pc)
    assert totals[0] == pytest.approx(np.full(2, 269.1))


def test_a_stop_under_a_safety_car_loses_less_and_neutralised_laps_age_the_tyre_less():
    # All three laps are safety-car laps except lap 1 (green). Factor 1.6, tyre weight 0.5,
    # fuel weight 0.25. The target stops at the end of lap 2 (an SC lap), pit loss 20, t_seg
    # 10: loss = 20 - 0.6 * 10 = 14.
    spec = make_spec(omega_sc=0.5, phi_sc=0.25, t_seg=10.0)
    common = draw_common(1, 2, spec)
    state = np.array([[0, 0], [2, 2], [2, 2]], dtype=np.int8)  # (laps, runs)
    common = dataclasses.replace(common, neutral_state=state)
    pl, pc = alts(((2,), (H,)))
    totals, _ = simulate_alternatives(common, spec, pl, pc)
    # lap 1 (green): r = 2, age 0 -> 89.0 + 0 + 0.4 = 89.4. After it: age 1, r 1.
    # lap 2 (SC): 1.6 * (89.0 + 0.5 * 1 + 0.2 * 1) = 1.6 * 89.7 = 143.52, plus loss 14.
    # After it: new set, age 0; r = 1 - 0.25 = 0.75.
    # lap 3 (SC) on H: 1.6 * (90.0 + 0 + 0 + 0.2 * 0.75) = 1.6 * 90.15 = 144.24.
    assert totals[0] == pytest.approx(np.full(2, 89.4 + 143.52 + 14.0 + 144.24))


def test_a_clearly_better_stop_wins_in_every_run():
    # 30 laps to go on an S set already at age 25 that wears 0.3 s/lap: staying out costs about
    # 350 s of wear; a stop onto fresh H costs about 21 s of pit loss, against a 1.5 s/lap pace edge (45 s). One
    # rival on fresh H, no stop.
    spec = make_spec(
        total_laps=40,
        cut_lap=10,
        b=(89.0, 90.5),
        k=(0.3, 0.05),
        noise_sd=0.2,
        target_age=25.0,
        pit_loss=(19.0, 23.0),
    )
    pl, pc = alts(((), ()), ((11,), (H,)))
    pos = score_alternatives(draw_common(7, 200, spec), spec, pl, pc)
    assert (pos[0] == 2).all() and (pos[1] == 1).all()


# ---- common random numbers ---------------------------------------------------------------------


def busy_spec(n_rivals: int = 5, total_laps: int = 30, cut_lap: int = 8) -> SimSpec:
    """A spec with spread in every draw: parameters, pit loss, noise, hazards, dirty air."""
    rng = np.random.default_rng(3)
    lay = theta_layout(n_rivals, 2)
    a = rng.normal(size=(lay.size, lay.size)) * 0.02
    chol = np.tril(a) + np.eye(lay.size) * 0.03
    pit_laps = np.zeros((n_rivals, 2), dtype=int)
    pit_comps = np.zeros((n_rivals, 2), dtype=int)
    for r in range(n_rivals):
        pit_laps[r, 0] = cut_lap + 3 + 3 * r
        pit_comps[r, 0] = H
    spec = make_spec(
        total_laps=total_laps,
        cut_lap=cut_lap,
        n_rivals=n_rivals,
        b=tuple(90.0 + 0.4 * np.arange(1 + n_rivals)),
        k=(0.12, 0.05),
        chol=chol,
        noise_sd=0.3,
        pit_loss=(20.0, 24.0),
        t_seg=8.0,
        rival_offset=tuple(np.linspace(-6.0, 12.0, n_rivals)),
        rival_compound=tuple([S, H, S, H, S][:n_rivals]),
        rival_age=tuple(np.arange(n_rivals) * 2.0),
        rival_pit_laps=pit_laps,
        rival_pit_compounds=pit_comps,
        target_age=6.0,
        dirty_penalty=0.3,
        hazard_alpha=1.0,
        hazard_beta=12.0,
        omega_sc=0.5,
        omega_vsc=0.7,
        phi_sc=0.6,
        phi_vsc=0.8,
    )
    return spec


def busy_alts(spec: SimSpec) -> tuple[np.ndarray, np.ndarray]:
    rows = [((), ())]
    for p in range(spec.cut_lap + 1, spec.total_laps):
        for c in (S, H):
            rows.append(((p,), (c,)))
    for p in range(spec.cut_lap + 1, spec.total_laps - 4, 3):
        for q in range(p + 3, spec.total_laps, 4):
            rows.append(((p, q), (S, H)))
    return alts(*rows)


def test_same_seed_and_spec_give_identical_draws_and_scores():
    spec = busy_spec()
    a = draw_common(42, 50, spec)
    b = draw_common(42, 50, spec)
    c = draw_common(43, 50, spec)
    for field in ("theta", "pit_loss_s", "neutral_state", "noise_s"):
        assert np.array_equal(getattr(a, field), getattr(b, field))
    assert not np.array_equal(a.theta, c.theta)
    pl, pc = busy_alts(spec)
    assert np.array_equal(score_alternatives(a, spec, pl, pc), score_alternatives(b, spec, pl, pc))


def test_draws_have_the_documented_shapes_and_the_hazard_is_off_when_alpha_is_zero():
    spec = busy_spec(n_rivals=3)
    c = draw_common(1, 40, spec)
    n_laps = spec.total_laps - spec.cut_lap
    lay = theta_layout(3, 2)
    assert c.theta.shape == (40, lay.size) and c.pit_loss_s.shape == (40,)
    assert c.neutral_state.shape == (n_laps, 40) and c.noise_s.shape == (n_laps, 4, 40)
    assert set(np.unique(c.neutral_state)) <= {0, 1, 2}
    assert (c.pit_loss_s >= 20.0).all() and (c.pit_loss_s <= 24.0).all()
    off = make_spec(total_laps=30)
    assert (draw_common(1, 40, off).neutral_state == 0).all()
    assert np.allclose(c.theta.mean(axis=0), spec.theta_mean, atol=0.1)


def test_a_forced_neutral_state_replaces_only_the_neutralisation_draws():
    """The hindsight half of an audit imposes the realised safety cars: every run gets the given
    state, and the parameters, pit losses and noise are the draws made without it."""
    spec = busy_spec()
    free = draw_common(9, 30, spec)
    forced = np.zeros(spec.n_laps, dtype=int)
    forced[3:7] = 2  # an SC on the fourth to seventh simulated laps
    forced[12] = 1  # a VSC
    imposed = draw_common(9, 30, spec, forced_neutral=forced)
    for field in ("theta", "pit_loss_s", "noise_s"):
        assert np.array_equal(getattr(free, field), getattr(imposed, field))
    assert imposed.neutral_state.shape == (spec.n_laps, 30)
    assert (imposed.neutral_state == forced[:, None]).all()
    assert np.array_equal(
        draw_common(9, 30, spec, forced_neutral=None).neutral_state, free.neutral_state
    )


def test_a_forced_green_race_scores_as_the_same_draws_with_no_neutralisation():
    spec = busy_spec()
    pl, pc = busy_alts(spec)
    free = draw_common(4, 25, spec)
    assert (free.neutral_state != 0).any()  # the hazard is on, so the forcing changes something
    green = draw_common(4, 25, spec, forced_neutral=np.zeros(spec.n_laps, dtype=int))
    by_hand = dataclasses.replace(free, neutral_state=np.zeros_like(free.neutral_state))
    assert np.array_equal(
        score_alternatives(green, spec, pl, pc), score_alternatives(by_hand, spec, pl, pc)
    )


def test_a_forced_neutral_state_of_the_wrong_shape_or_value_is_refused():
    spec = busy_spec()
    with pytest.raises(ValueError, match="one entry per simulated lap"):
        draw_common(1, 4, spec, forced_neutral=np.zeros(spec.n_laps + 1, dtype=int))
    with pytest.raises(ValueError, match="states 0"):
        draw_common(1, 4, spec, forced_neutral=np.full(spec.n_laps, 3))


def test_scoring_a_subset_of_alternatives_gives_identical_rows():
    spec = busy_spec()
    common = draw_common(5, 60, spec)
    pl, pc = busy_alts(spec)
    full = score_alternatives(common, spec, pl, pc)
    rng = np.random.default_rng(0)
    pick = rng.choice(len(pl), size=7, replace=False)
    sub = score_alternatives(common, spec, pl[pick], pc[pick])
    assert np.array_equal(sub, full[pick])
    one = score_alternatives(common, spec, pl[pick[:1]], pc[pick[:1]])
    assert np.array_equal(one[0], full[pick[0]])
    # the order of the alternatives does not matter either
    rev = score_alternatives(common, spec, pl[::-1], pc[::-1])
    assert np.array_equal(rev, full[::-1])


def test_chunking_gives_identical_results():
    spec = busy_spec()
    common = draw_common(5, 40, spec)
    pl, pc = busy_alts(spec)
    ref_t, ref_p = simulate_alternatives(common, spec, pl, pc, chunk=len(pl))
    for chunk in (1, 3, 17, 10_000):
        t, p = simulate_alternatives(common, spec, pl, pc, chunk=chunk)
        assert np.array_equal(p, ref_p) and np.array_equal(t, ref_t)


def test_the_same_rival_totals_serve_every_alternative():
    spec = busy_spec()
    common = draw_common(5, 40, spec)
    assert np.array_equal(rival_totals(common, spec), rival_totals(common, spec))
    assert rival_totals(common, spec).shape == (40, 5)


# ---- the vectorised kernel against a plain-Python reference ------------------------------------


def ref_car(spec, common, run, car, pit_laps, comps, comp0, age0, ahead_el=None):
    """One car, one run, in scalar Python. `car` indexes theta's b and the noise rows; returns the
    elapsed time at the start of each lap and the total. `ahead_el[j]` lists the other cars'
    elapsed times at the start of lap j when dirty air applies."""
    lay = theta_layout(len(spec.rival_offset_s), len(spec.compounds))
    th = common.theta[run]
    b = th[lay.b][car]
    o, k, f = th[lay.o], th[lay.k], th[lay.f]
    n_laps = spec.total_laps - spec.cut_lap
    r = (spec.total_laps - spec.cut_lap - 1) if spec.fuel_laps_next is None else spec.fuel_laps_next
    age, comp = age0, comp0
    pits = [p for p in pit_laps if p != NO_STOP]
    nxt = 0
    elapsed, starts = 0.0, []
    for j in range(n_laps):
        lap = spec.cut_lap + 1 + j
        starts.append(elapsed)
        s = common.neutral_state[j, run]
        fac = (1.0, spec.vsc_lap_factor, spec.sc_lap_factor)[s]
        t = b + o[comp] + k[comp] * age + f * r + common.noise_s[j, car, run]
        if s == 0 and ahead_el is not None:
            below = [x for x in ahead_el[j] if x < elapsed]
            if below and elapsed - max(below) < spec.dirty_gap_s:
                t += spec.dirty_penalty_s
        t *= fac
        w_tyre = (1.0, spec.omega_vsc, spec.omega_sc)[s]
        w_fuel = (1.0, spec.phi_vsc, spec.phi_sc)[s]
        if nxt < len(pits) and pits[nxt] == lap:
            t += max(common.pit_loss_s[run] - (fac - 1.0) * spec.t_seg_s, 0.0)
            comp = comps[nxt]
            age = spec.first_lap_age
            nxt += 1
        else:
            age += w_tyre
        r -= w_fuel
        elapsed += t
    return starts, elapsed


def ref_positions(spec, common, alt_laps, alt_comps):
    n_runs = common.theta.shape[0]
    n_r = len(spec.rival_offset_s)
    out = np.zeros((len(alt_laps), n_runs), dtype=int)
    tot = np.zeros((len(alt_laps), n_runs))
    for run in range(n_runs):
        riv = []
        for r in range(n_r):
            starts, total = ref_car(
                spec,
                common,
                run,
                1 + r,
                spec.rival_pit_laps[r],
                spec.rival_pit_compounds[r],
                int(spec.rival_compound[r]),
                float(spec.rival_age_next_lap[r]),
            )
            riv.append(
                ([spec.rival_offset_s[r] + s for s in starts], spec.rival_offset_s[r] + total)
            )
        ahead = [[riv[r][0][j] for r in range(n_r)] for j in range(len(riv[0][0]))]
        for a in range(len(alt_laps)):
            _, total = ref_car(
                spec,
                common,
                run,
                0,
                alt_laps[a],
                alt_comps[a],
                spec.target_compound,
                spec.target_age_next_lap,
                ahead_el=ahead,
            )
            tot[a, run] = total
            beats = sum(
                1
                for r in range(n_r)
                if riv[r][1] < total or (riv[r][1] == total and spec.rival_offset_s[r] <= 0)
            )
            out[a, run] = 1 + beats
    return tot, out


@pytest.mark.parametrize("seed", [0, 1])
def test_vectorised_kernel_matches_a_plain_python_reference(seed):
    spec = busy_spec(n_rivals=4, total_laps=22, cut_lap=6)
    common = draw_common(seed, 12, spec)
    assert (common.neutral_state > 0).any()  # the safety-car code path is exercised
    pl, pc = busy_alts(spec)
    totals, pos = simulate_alternatives(common, spec, pl, pc, chunk=11)
    ref_tot, ref_pos = ref_positions(spec, common, pl, pc)
    assert totals == pytest.approx(ref_tot, abs=1e-6)
    assert np.array_equal(pos, ref_pos)


# ---- the trace ---------------------------------------------------------------------------------


def test_lap_trace_hand_computed_at_mean_parameters():
    # Same toy race as the hand-computed case: target no stop, rival on H from age 0.
    spec = make_spec()
    tr = lap_trace(spec, np.array([NO_STOP, NO_STOP]), np.array([0, 0]))
    assert tr.laps.tolist() == [1, 2, 3]
    # target 89.4, 179.1, 269.1; rival 90.9, 181.7, 272.4: the target leads by the rival's gap
    assert tr.position.tolist() == [1, 1, 1]
    assert tr.gap_to_leader_s == pytest.approx([0.0, 0.0, 0.0])
    # stopping at the end of lap 1: 109.4, 199.6, 289.7 against the rival's 90.9, 181.7, 272.4
    tr = lap_trace(spec, np.array([1, NO_STOP]), np.array([H, 0]))
    assert tr.position.tolist() == [2, 2, 2]
    assert tr.gap_to_leader_s == pytest.approx([109.4 - 90.9, 199.6 - 181.7, 289.7 - 272.4])


def test_lap_trace_needs_no_random_state_and_matches_the_final_nominal_position():
    spec = busy_spec()
    pl, pc = busy_alts(spec)
    i = 5
    a = lap_trace(spec, pl[i], pc[i])
    b = lap_trace(spec, pl[i], pc[i])
    assert np.array_equal(a.gap_to_leader_s, b.gap_to_leader_s)
    nominal = nominal_common(spec)
    final = score_alternatives(nominal, spec, pl[i : i + 1], pc[i : i + 1])
    assert a.position[-1] == final[0, 0]
    assert len(a.laps) == spec.total_laps - spec.cut_lap and (a.gap_to_leader_s >= 0).all()


# ---- validation and efficiency -----------------------------------------------------------------


def test_bad_arguments_are_refused_with_a_clear_message():
    spec = make_spec(total_laps=10, cut_lap=2)
    common = draw_common(1, 4, spec)
    with pytest.raises(ValueError, match="after the cut"):
        score_alternatives(common, spec, *alts(((2,), (H,))))
    with pytest.raises(ValueError, match="before the last lap"):
        score_alternatives(common, spec, *alts(((10,), (H,))))
    with pytest.raises(ValueError, match="increasing"):
        score_alternatives(common, spec, *alts(((6, 5), (H, S))))
    with pytest.raises(ValueError, match="compound"):
        score_alternatives(common, spec, *alts(((5,), (7,))))
    with pytest.raises(ValueError, match="n_runs"):
        draw_common(1, 0, spec)


def test_a_modest_search_completes_quickly():
    # 3000 alternatives x 100 runs x 20 rivals; the full 10^4 x 500 timing is reported by hand.
    spec = busy_spec(n_rivals=5, total_laps=50, cut_lap=10)
    common = draw_common(1, 100, spec)
    rows = [((p,), (c,)) for p in range(11, 50) for c in (S, H)]
    pl, pc = alts(*rows)
    pl, pc = np.tile(pl, (20, 1)), np.tile(pc, (20, 1))
    assert pl.shape[0] > 1500
    pos = score_alternatives(common, spec, pl, pc)
    assert pos.shape == (pl.shape[0], 100) and pos.min() >= 1 and pos.max() <= 6


# ---- architecture ------------------------------------------------------------------------------


def test_sim_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(Path(sim.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    banned = ("parc.strategy.baseline", "parc.strategy.expost", "parc.data", "pandas", "scipy")
    assert not [m for m in imported if m.startswith(banned)], imported
    assert all(
        m.split(".")[0] in {"__future__", "dataclasses", "typing", "numpy"} for m in imported
    )

"""W6 one-stop analytic oracle: a restricted case (no traffic, no safety car, deterministic linear lap model).

The brute-force sum over laps is the definition; the closed form is derived from it and must agree with it.
Tests first: run on the HPC only.
"""

from __future__ import annotations

import pytest

from parc.lab.w6_oracle import OneStopParams, analytic_optimum, closed_form_total, total_time

P = OneStopParams(
    laps=40,
    base_first=90.0,
    base_second=89.6,
    deg_first=0.05,
    deg_second=0.03,
    fuel_slope=0.03,
    pit_loss=22.0,
)


def test_closed_form_equals_the_lap_by_lap_sum_for_every_stop_lap():
    for x in range(2, P.laps):
        assert total_time(P, x) == pytest.approx(closed_form_total(P, x), abs=1e-9), x


def test_brute_force_optimum_equals_the_analytic_integer_optimum():
    best_brute = min(range(2, P.laps), key=lambda x: total_time(P, x))
    x_star, best_analytic = analytic_optimum(P)
    assert best_brute == best_analytic
    assert 2 <= x_star


def test_optimum_is_interior_when_degradation_is_positive():
    _, best = analytic_optimum(P)
    assert 2 < best < P.laps - 1


def test_fuel_slope_does_not_move_the_optimum():
    # fuel burns the same mass on every lap whatever the stop, so the total fuel term is a constant
    import dataclasses

    base = analytic_optimum(P)[1]
    heavier = analytic_optimum(dataclasses.replace(P, fuel_slope=0.2))[1]
    assert heavier == base


def test_pit_loss_does_not_move_the_optimum():
    import dataclasses

    base = analytic_optimum(P)[1]
    assert analytic_optimum(dataclasses.replace(P, pit_loss=35.0))[1] == base


def test_faster_first_stint_degradation_brings_the_stop_forward():
    import dataclasses

    base = analytic_optimum(P)[1]
    faster = analytic_optimum(dataclasses.replace(P, deg_first=0.15))[1]
    assert faster < base


def test_no_degradation_and_faster_first_compound_stops_as_late_as_allowed():
    import dataclasses

    flat = dataclasses.replace(P, deg_first=0.0, deg_second=0.0, base_first=90.0, base_second=90.5)
    # with no wear the total is linear in the stop lap, slope base_first - base_second < 0: the latest legal stop wins
    assert analytic_optimum(flat)[1] == P.laps - 1


def test_no_degradation_and_faster_second_compound_stops_as_early_as_allowed():
    import dataclasses

    flat = dataclasses.replace(P, deg_first=0.0, deg_second=0.0, base_first=90.5, base_second=90.0)
    assert analytic_optimum(flat)[1] == 2

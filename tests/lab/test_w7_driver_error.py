"""W7 stochastic driver-error interface: bounded, monotone where declared, reproducible, calibrated to its own rate."""

from __future__ import annotations

import pytest

from parc.lab.driver_error import DriverErrorModel
from parc.lab.styles import make_style

STYLES = ("qualifying", "race_pace", "tyre_saving", "energy_saving", "attack", "defend")
SITUATIONS = ("clear", "traffic", "defending", "safety_car_restart")


@pytest.fixture(scope="module")
def model() -> DriverErrorModel:
    return DriverErrorModel.from_yaml()


def test_probabilities_are_bounded(model):
    for s in STYLES:
        for q in SITUATIONS:
            p = model.probability(s, q)
            assert 0.0 <= p <= model.max_prob


def test_declared_monotone_orders(model):
    # Aggressive styles are at least as error-prone as conservative ones; more pressure, more errors
    for q in SITUATIONS:
        assert (
            model.probability("attack", q)
            >= model.probability("race_pace", q)
            >= model.probability("tyre_saving", q)
        )
    for s in STYLES:
        assert (
            model.probability(s, "clear")
            <= model.probability(s, "traffic")
            <= model.probability(s, "safety_car_restart")
        )


def test_style_multipliers_follow_the_grip_caps_of_styles_py(model):
    # A style with a lower grip cap (more constrained) must not carry a higher error multiplier
    for a in STYLES:
        for b in STYLES:
            if make_style(a).grip_cap < make_style(b).grip_cap:
                assert model.style_multiplier[a] <= model.style_multiplier[b], (a, b)


def test_draws_are_reproducible_for_a_seed_and_differ_across_seeds(model):
    styles = ["race_pace"] * 500
    situations = ["traffic"] * 500
    f1, l1 = model.draw_laps(styles, situations, seed=7)
    f2, l2 = model.draw_laps(styles, situations, seed=7)
    f3, _ = model.draw_laps(styles, situations, seed=8)
    assert (f1 == f2).all() and (l1 == l2).all()
    assert not (f1 == f3).all()


def test_empirical_error_rate_is_within_binomial_bounds(model):
    n = 200_000
    flags, losses = model.draw_laps(["race_pace"] * n, ["clear"] * n, seed=20260604)
    p = model.probability("race_pace", "clear")
    sigma = (p * (1 - p) / n) ** 0.5
    assert abs(flags.mean() - p) <= 5 * sigma
    assert (losses[~flags] == 0).all()
    assert (losses[flags] > 0).all()


def test_unknown_style_or_situation_is_refused(model):
    with pytest.raises(KeyError):
        model.probability("driver_name_not_allowed", "clear")
    with pytest.raises(KeyError):
        model.probability("race_pace", "monaco_rain")


def test_unlabelled_parameters_are_refused(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "status: 'fitted to real drivers'\nbase_error_prob_per_lap: 0.01\nmax_error_prob_per_lap: 0.25\n"
        "mean_time_loss_s: 0.4\nstyle_multiplier: {qualifying: 1, race_pace: 1, tyre_saving: 1, "
        "energy_saving: 1, attack: 1, defend: 1}\nsituation_multiplier: {clear: 1}\n"
    )
    with pytest.raises(ValueError, match="ASSUMED"):
        DriverErrorModel.from_yaml(bad)

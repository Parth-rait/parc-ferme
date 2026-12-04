"""The comparison harness of the weekend prior (PLAN_TRACK_A.md A2b, docs/COMPARISON_RULE.md).

Two layers, both on synthetic data (no cache, no network, nothing from 2025):

- the pure metric functions of `scripts/weekend_prior_metrics.py`, on hand-made numbers whose
  answers are worked out here;
- the data loop of `scripts/compare_weekend_prior.py`, on the strategy fixture races of
  tests/synth.py, with a handful of runs (`smoke=True`: a harness test that cannot decide).

The script and its metrics module are not a package, so they are loaded from their file paths with
importlib (scripts/ is not put on `sys.path`, where it would shadow tests/rules).
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys

import numpy as np
import pandas as pd
import pytest

from .helpers import ROOT

SCRIPTS = ROOT / "scripts"


def _load_script(name: str):
    """Load scripts/<name>.py by file path, without putting scripts/ on sys.path."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_BARE_NAMES = ("weekend_prior_metrics", "compare_weekend_prior")
_had = {n: sys.modules.get(n) for n in _BARE_NAMES}
try:
    # the compare script imports the metrics module by bare name, so register it first
    wm = _load_script("weekend_prior_metrics")
    cw = _load_script("compare_weekend_prior")
finally:
    # leave sys.modules as found, so nothing leaks into other tests
    for _n, _old in _had.items():
        if _old is None:
            sys.modules.pop(_n, None)
        else:
            sys.modules[_n] = _old

TOY = "2024_toy_rules"  # 36 laps, AAA stops on 10 and 24: laps 6 to 9 are left after cut 5


# ---- (a) rest-of-stint lap-time error ---------------------------------------------------------


def test_lap_error_signed_and_absolute():
    # model minus real: +1, -1, 0 -> signed 0 (the biases cancel), absolute 2/3
    e = wm.lap_error([10.0, 11.0, 12.0], [9.0, 12.0, 12.0])
    assert e.signed_s == pytest.approx(0.0)
    assert e.absolute_s == pytest.approx(2.0 / 3.0)
    assert e.n_laps == 3


def test_lap_error_positive_means_model_too_slow():
    e = wm.lap_error([91.0, 91.5], [90.0, 90.0])
    assert e.signed_s == pytest.approx(1.25)
    assert e.absolute_s == pytest.approx(1.25)
    assert wm.lap_error([89.0], [90.0]).signed_s == pytest.approx(-1.0)


def test_lap_error_refuses_empty_and_mismatched():
    with pytest.raises(ValueError):
        wm.lap_error([], [])
    with pytest.raises(ValueError):
        wm.lap_error([1.0, 2.0], [1.0])


def test_predicted_stint_times_follow_the_simulators_convention():
    # b + o + k * (a0 + j) + f * (r0 - j): age grows and fuel falls one per green lap
    p = wm.predicted_stint_times(b=90.0, o=0.5, k=0.04, f=0.06, age_next=8.0, fuel_next=30.0, n=3)
    expected = [90.0 + 0.5 + 0.04 * (8 + j) + 0.06 * (30 - j) for j in range(3)]
    assert p == pytest.approx(expected)
    # the net in-stint slope is k - f
    assert p[1] - p[0] == pytest.approx(0.04 - 0.06)


def test_stint_end_is_the_next_real_in_lap_after_the_cut():
    assert wm.stint_end_lap([19, 40], cut=10, last_lap=53) == 19
    assert wm.stint_end_lap([19, 40], cut=19, last_lap=53) == 40  # an in-lap at the cut is behind
    assert wm.stint_end_lap([19, 40], cut=40, last_lap=53) == 53  # no stop left: the last lap
    assert wm.stint_end_lap([], cut=5, last_lap=44) == 44  # retired or one-stopper: its last lap


def test_scored_laps_are_clean_timed_after_the_cut_and_to_the_stint_end():
    laps = [4, 5, 6, 7, 8, 9, 10, 11]
    times = [90.0, 90.0, 91.0, np.nan, 92.0, 93.0, 99.0, 90.0]
    clean = [True, True, True, True, False, True, True, True]
    got_laps, got_t = wm.select_scored_laps(laps, times, clean, cut=5, stint_end=10)
    # lap 7 has no time, lap 8 is not clean, lap 11 is after the stint, lap 5 is not after the cut
    assert got_laps.tolist() == [6, 9, 10]
    assert got_t.tolist() == [91.0, 93.0, 99.0]


def test_an_unclean_lap_inside_the_stint_does_not_shift_the_prediction():
    # model: 90 + 0.1 * j for j = 0 .. (the lap after the cut is j = 0). Cut 5, stint to lap 10,
    # lap 8 unclean: scored laps 6, 7, 9, 10 read the predictions at j = 0, 1, 3, 4
    laps = [4, 5, 6, 7, 8, 9, 10, 11]
    real = [90.0, 90.0, 90.0, 90.3, 99.0, 90.5, 90.9, 91.0]
    clean = [True, True, True, True, False, True, True, True]
    got_laps, got_t = wm.select_scored_laps(laps, real, clean, cut=5, stint_end=10)
    assert got_laps.tolist() == [6, 7, 9, 10]
    e = wm.score_stint(
        b=90.0, o=0.0, k=0.1, f=0.0, age_next=0.0, fuel_next=0.0,
        laps=got_laps, times_s=got_t, cut=5,
    )  # fmt: skip
    # model minus real: 90.0-90.0, 90.1-90.3, 90.3-90.5, 90.4-90.9
    errors = [0.0, -0.2, -0.2, -0.5]
    assert e.n_laps == 4
    assert e.signed_s == pytest.approx(sum(errors) / 4)
    assert e.absolute_s == pytest.approx(0.225)


def test_a_driver_cut_needs_three_scored_laps():
    assert not wm.included(2)
    assert wm.included(3)


# ---- (b) stop-lap regret ---------------------------------------------------------------------


def test_cross_regret_is_the_mean_loss_over_the_scoring_simulators():
    best = {"off": 10.0, "best_session": 10.2, "all_sessions": 9.9}
    rec = {"off": 9.5, "best_session": 10.2, "all_sessions": 9.6}
    # losses 0.5, 0, 0.3 -> mean 0.2666...
    assert wm.cross_regret(best, rec) == pytest.approx((0.5 + 0.0 + 0.3) / 3)


def test_cross_regret_is_zero_when_the_recommendation_is_everyones_best():
    best = {"off": 10.0, "best_session": 10.2}
    assert wm.cross_regret(best, dict(best)) == 0.0


def test_cross_regret_clips_a_negative_gap_to_zero():
    # a tie or rounding can put the recommendation a hair above the simulator's best: not a gain
    assert wm.cross_regret({"off": 10.0}, {"off": 10.0 + 1e-12}) == 0.0


def test_cross_regret_needs_the_same_simulators():
    with pytest.raises(ValueError):
        wm.cross_regret({"off": 1.0}, {"best_session": 1.0})
    with pytest.raises(ValueError):
        wm.cross_regret({}, {})


def test_regret_mc_se_is_the_root_sum_of_squares_over_the_number_of_simulators():
    se = {"off": 0.0, "best_session": 0.3, "all_sessions": 0.4}
    assert wm.regret_mc_se(se) == pytest.approx(np.sqrt(0.09 + 0.16) / 3)
    assert wm.regret_mc_se({"off": 0.0, "best_session": 0.0}) == 0.0


# ---- (c) aggregation -------------------------------------------------------------------------


def _score(abs_s, regret, *, signed=None, n_laps=5, se=0.0, rec=(20, "HARD", 1)):
    return wm.VariantScore(
        signed_s=abs_s if signed is None else signed,
        absolute_s=abs_s,
        n_laps=n_laps,
        regret_pts=regret,
        regret_mc_se=se,
        rec_lap=rec[0],
        rec_compound=rec[1],
        rec_stops=rec[2],
    )


def _dc(race, driver, cut, off, bs, al=None, **kw):
    scores = {"off": _score(*off, **kw), "best_session": _score(*bs, **kw)}
    if al is not None:
        scores["all_sessions"] = _score(*al, **kw)
    return wm.DriverCut(race, driver, cut, scores)


def test_pooled_is_the_mean_over_driver_cuts_not_over_race_means():
    # race A has one driver-cut (abs 1.0), race B has three (abs 2.0): the pooled mean is
    # (1 + 3 * 2) / 4 = 1.75, not the mean of the race means (1.5)
    records = [_dc("A", "X", 5, (1.0, 0.0), (1.0, 0.0))] + [
        _dc("B", d, 5, (2.0, 0.0), (2.0, 0.0)) for d in "XYZ"
    ]
    pooled = wm.pooled(records, ("off", "best_session"))
    assert pooled["off"].n == 4
    assert pooled["off"].mean_abs_s == pytest.approx(1.75)
    by_race = wm.per_race(records, ("off", "best_session"))
    assert by_race["A"]["off"].mean_abs_s == pytest.approx(1.0)
    assert by_race["B"]["off"].mean_abs_s == pytest.approx(2.0)
    assert by_race["B"]["off"].n == 3


def test_each_driver_cut_counts_once_whatever_its_stint_length():
    # the per-driver-cut abs error is already a mean over its laps, so a long stint weighs the same
    records = [
        _dc("A", "X", 5, (1.0, 0.0), (1.0, 0.0), n_laps=40),
        _dc("A", "Y", 5, (3.0, 0.0), (3.0, 0.0), n_laps=3),
    ]
    assert wm.summarise(records, "off").mean_abs_s == pytest.approx(2.0)


def test_pooled_signed_error_keeps_its_sign_and_per_cut_splits_the_pool():
    records = [
        _dc("A", "X", 5, (1.0, 0.0), (1.0, 0.0), signed=-1.0),
        _dc("A", "X", 10, (3.0, 0.0), (3.0, 0.0), signed=3.0),
    ]
    assert wm.summarise(records, "off").mean_signed_s == pytest.approx(1.0)
    cuts = wm.per_cut(records, ("off",))
    assert cuts[5]["off"].mean_signed_s == pytest.approx(-1.0)
    assert cuts[10]["off"].mean_signed_s == pytest.approx(3.0)


def test_regret_mc_se_pools_as_root_sum_of_squares_over_n_and_the_spread_is_separate():
    records = [
        _dc("A", "X", 5, (1.0, 1.0), (1.0, 1.0), se=0.3),
        _dc("A", "Y", 5, (1.0, 3.0), (1.0, 3.0), se=0.4),
    ]
    s = wm.summarise(records, "off")
    assert s.mean_regret_pts == pytest.approx(2.0)
    assert s.regret_mc_se == pytest.approx(np.sqrt(0.09 + 0.16) / 2)
    assert s.regret_spread_se == pytest.approx(np.std([1.0, 3.0], ddof=1) / np.sqrt(2))


def test_pooled_is_the_unweighted_mean_of_the_per_cut_means():
    # cut 5 has four driver-cuts (abs 1.0), cut 10 has one (abs 4.0): a mean over driver-cuts would
    # be 1.6, the mean of the cut means is 2.5, so a crowded cut cannot outweigh a thin one
    records = [_dc("A", d, 5, (1.0, 1.0), (1.0, 1.0), signed=1.0) for d in "WXYZ"] + [
        _dc("A", "W", 10, (4.0, 3.0), (4.0, 3.0), signed=-3.0)
    ]
    p = wm.pooled(records, ("off", "best_session"))["off"]
    assert p.n == 5
    assert p.mean_abs_s == pytest.approx(2.5)
    assert p.mean_regret_pts == pytest.approx(2.0)
    assert p.mean_signed_s == pytest.approx(-1.0)
    cuts = wm.per_cut(records, ("off",))
    assert cuts[5]["off"].mean_abs_s == pytest.approx(1.0) and cuts[5]["off"].n == 4
    assert cuts[10]["off"].mean_abs_s == pytest.approx(4.0) and cuts[10]["off"].n == 1


def test_pooled_mc_se_and_spread_follow_the_same_weighting():
    records = [
        _dc("A", "X", 5, (1.0, 1.0), (1.0, 1.0), se=0.3),
        _dc("A", "Y", 5, (3.0, 3.0), (3.0, 3.0), se=0.4),
        _dc("A", "X", 10, (2.0, 2.0), (2.0, 2.0), se=0.6),
    ]
    s = wm.pooled(records, ("off",))["off"]
    mc5 = np.sqrt(0.09 + 0.16) / 2  # cut 5
    mc10 = 0.6  # cut 10
    assert s.regret_mc_se == pytest.approx(np.sqrt(mc5**2 + mc10**2) / 2)
    sp5 = np.std([1.0, 3.0], ddof=1) / np.sqrt(2)  # cut 10 has one driver-cut: spread 0
    assert s.regret_spread_se == pytest.approx(sp5 / 2)
    assert s.abs_spread_se == pytest.approx(sp5 / 2)


def test_paired_difference_uses_the_same_cut_weighting():
    records = [_dc("A", d, 5, (2.0, 0.0), (1.0, 0.0)) for d in "WXYZ"] + [
        _dc("A", "W", 10, (2.0, 0.0), (0.0, 0.0))
    ]
    p = wm.paired_difference(records, "best_session")
    assert p.n == 5
    assert p.d_abs_s == pytest.approx((-1.0 + -2.0) / 2)


def test_an_empty_pool_has_no_summary():
    assert wm.summarise([], "off") is None
    assert wm.paired_difference([], "best_session") is None


def test_paired_difference_counts_changed_recommendations():
    same = _dc("A", "X", 5, (2.0, 0.5), (1.5, 0.7), rec=(20, "HARD", 1))
    # the second record's best_session stop (lap 22) differs from off's (lap 20)
    changed = wm.DriverCut(
        "A",
        "Y",
        5,
        {
            "off": _score(2.0, 0.5, rec=(20, "HARD", 1)),
            "best_session": _score(1.0, 0.7, rec=(22, "HARD", 1)),
        },
    )
    p = wm.paired_difference([same, changed], "best_session")
    assert p.n == 2
    assert p.d_abs_s == pytest.approx(-0.75)  # (-0.5 and -1.0)
    assert p.d_regret_pts == pytest.approx(0.2)
    assert p.n_rec_changed == 1


def test_driver_cut_round_trips_through_json():
    dc = _dc("A", "X", 5, (1.0, 0.5), (0.9, 0.6), (0.95, 0.4), se=0.1)
    again = wm.DriverCut.from_dict(json.loads(json.dumps(dc.to_dict())))
    assert again == dc


# ---- (d) the decision rule -------------------------------------------------------------------


def _summary(abs_s, regret, n=10):
    return wm.Summary(n, 0.0, abs_s, 0.0, regret, 0.0, 0.0)


def _pool(off, bs, al=None):
    out = {"off": _summary(*off), "best_session": _summary(*bs)}
    if al is not None:
        out["all_sessions"] = _summary(*al)
    return out


def test_decision_default_on_when_error_lower_and_regret_within_tolerance():
    d = wm.decide(_pool((1.0, 0.5), (0.9, 0.55)))
    assert d.default == "best_session"
    assert d.verdicts["best_session"].meets


def test_decision_tolerance_boundary_exactly_point_one_meets_it():
    d = wm.decide(_pool((1.0, 0.0), (0.9, 0.1)))  # 0.1 - 0.0 = 0.1 exactly
    assert d.verdicts["best_session"].d_regret_pts == 0.1
    assert d.verdicts["best_session"].regret_within
    assert d.default == "best_session"


def test_decision_boundary_survives_float_rounding():
    assert 0.6 - 0.5 != 0.1  # 0.09999999999999998
    assert wm.decide(_pool((1.0, 0.5), (0.9, 0.6))).default == "best_session"


def test_decision_just_above_the_tolerance_fails():
    d = wm.decide(_pool((1.0, 0.0), (0.9, 0.1 + 1e-6)))
    assert not d.verdicts["best_session"].regret_within
    assert d.default == "off"


def test_decision_a_lower_regret_than_off_is_fine():
    assert wm.decide(_pool((1.0, 0.5), (0.9, 0.1))).default == "best_session"


def test_decision_equal_error_is_not_lower():
    d = wm.decide(_pool((1.0, 0.5), (1.0, 0.4)))
    assert not d.verdicts["best_session"].abs_lower
    assert d.default == "off"


def test_decision_higher_error_stays_off_and_says_so():
    d = wm.decide(_pool((1.0, 0.5), (1.2, 0.4), (1.1, 0.5)))
    assert d.default == "off"
    assert "stays off" in d.reason


def test_decision_both_meet_the_lower_error_wins():
    d = wm.decide(_pool((1.0, 0.5), (0.9, 0.5), (0.8, 0.55)))
    assert d.default == "all_sessions"
    assert d.verdicts["best_session"].meets and d.verdicts["all_sessions"].meets


def test_decision_only_the_variant_that_meets_it_can_win():
    # all_sessions has the lower error but raises regret by 0.3: best_session is the default
    d = wm.decide(_pool((1.0, 0.5), (0.9, 0.5), (0.7, 0.8)))
    assert d.default == "best_session"
    assert not d.verdicts["all_sessions"].regret_within


def test_decision_tie_in_error_goes_to_best_session():
    d = wm.decide(_pool((1.0, 0.5), (0.9, 0.5), (0.9, 0.5)))
    assert d.default == "best_session"


def test_decision_with_no_driver_cut_stays_off():
    d = wm.decide({"off": None, "best_session": None})
    assert d.default == "off"
    assert "no included driver-cut" in d.reason


def test_a_smoke_run_cannot_change_the_default():
    d = wm.decide(_pool((1.0, 0.5), (0.1, 0.0)), decidable=False)
    assert d.default == "off"
    assert "smoke" in d.reason


def test_decision_ignores_per_race_rows():
    # one race where the variant is far worse, pooled it is better: the pool decides
    records = [_dc("A", d, 5, (1.0, 0.0), (0.2, 0.0)) for d in "XYZ"] + [
        _dc("B", "X", 5, (1.0, 0.0), (3.0, 0.0))
    ]
    pooled = wm.pooled(records, ("off", "best_session"))
    assert wm.per_race(records, ("off", "best_session"))["B"]["best_session"].mean_abs_s > 1.0
    assert pooled["best_session"].mean_abs_s == pytest.approx((3 * 0.2 + 3.0) / 4)  # 0.9 < 1.0
    assert wm.decide(pooled).default == "best_session"


# ---- the 2025 refusal ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "race_id", ["2025_monza", "2025_bahrain", "2026_monza", "2099_x", "2021_x", "monza", "25_x", ""]
)
def test_race_ids_outside_2022_to_2024_are_refused(race_id):
    with pytest.raises(wm.HoldoutRefused):
        wm.assert_build_race(race_id)


@pytest.mark.parametrize(
    "race_id",
    [
        "2024_x/../2025_monza",
        "2024_x\\..\\2025_monza",
        "2024_a/b",
        "2024_a\\b",
        "2024_",
        "2024_a.b",
        "2024_A",
        "2024_a\n",
        "../2024_a",
    ],
)
def test_race_ids_with_path_parts_are_refused(race_id):
    with pytest.raises(wm.HoldoutRefused):
        wm.assert_build_race(race_id)


@pytest.mark.parametrize("race_id", ["2022_a", "2023_b", "2024_c_d"])
def test_build_year_race_ids_pass(race_id):
    assert wm.assert_build_race(race_id) == int(race_id[:4])


def test_discovery_refuses_a_2025_race_before_looking_at_any_folder(tmp_path, strategy_cfg):
    # no folder exists at all: the refusal must come from the id alone
    with pytest.raises(wm.HoldoutRefused):
        cw.discover_races(tmp_path, ["2024_a", "2025_a"], strategy_cfg)


def test_a_run_config_refuses_a_2025_race(tmp_path):
    cfg = cw.CompareConfig(tmp_path, tmp_path / "out", ("2025_a",))
    with pytest.raises(wm.HoldoutRefused):
        cfg.validate()


def test_scoring_a_2025_race_never_opens_a_store(tmp_path, strategy_cfg, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a store was opened for a 2025 race")

    monkeypatch.setattr(cw, "RaceStore", boom)
    cfg = cw.CompareConfig(tmp_path, tmp_path / "out", ("2025_a",), smoke=True)
    with pytest.raises(wm.HoldoutRefused):
        cw.score_race("2025_a", cfg, strategy_cfg)


def test_configured_races_read_only_the_build_years_files(tmp_path):
    for year in (2022, 2024, 2025):
        (tmp_path / f"{year}.yaml").write_text(
            "races:\n"
            f"  - {{race_id: '{year}_x', year: {year}, round: 1, event_name: X, "
            "circuit_key: x, event_format: conventional, sessions: []}\n",
            encoding="utf-8",
        )
    (tmp_path / "2025.yaml").write_text("this is not yaml: [", encoding="utf-8")  # never read
    assert cw.configured_race_ids(tmp_path) == ["2022_x", "2024_x"]


def test_the_cli_refuses_a_2025_race(tmp_path, capsys):
    code = cw.main(
        ["--races", "2025_x", "--clean-root", str(tmp_path), "--out-dir", str(tmp_path / "o")]
    )
    assert code == 2
    assert "refused" in capsys.readouterr().err


# ---- the run config ---------------------------------------------------------------------------


def test_a_real_run_needs_the_rules_runs_cuts_variants_and_every_driver(tmp_path):
    ids = tuple(cw.configured_race_ids(cw.CONFIG_DIR))
    assert ids  # the real configuration lists the 2022 to 2024 races

    def cfg(**kw):
        return cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, tmp_path / "o", ids, **kw)

    cfg().validate()
    with pytest.raises(ValueError, match="1000"):
        cfg(n_runs=999).validate()
    with pytest.raises(ValueError, match="cuts"):
        cfg(cuts=(10,)).validate()
    with pytest.raises(ValueError):
        cfg(drivers=("AAA",)).validate()
    with pytest.raises(ValueError, match="max_drivers"):
        cfg(max_drivers=5).validate()
    assert cfg().max_drivers == 10
    cfg(n_runs=10, cuts=(10,), drivers=("AAA",), max_drivers=2, smoke=True).validate()  # smoke


def test_a_real_run_is_the_full_configured_list_seed_and_clean_root(tmp_path):
    ids = tuple(cw.configured_race_ids(cw.CONFIG_DIR))
    out = tmp_path / "o"
    cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, out, ids).validate()
    with pytest.raises(ValueError, match="every configured race"):
        cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, out, ids[:-1]).validate()
    with pytest.raises(ValueError, match="every configured race"):
        cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, out, ids[::-1]).validate()
    with pytest.raises(ValueError, match="every configured race"):
        cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, out, (*ids, ids[0])).validate()
    with pytest.raises(ValueError, match="seed"):
        cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, out, ids, seed=7).validate()
    with pytest.raises(ValueError, match="data"):
        cw.CompareConfig(tmp_path, out, ids).validate()
    # a smoke run may do anything
    cw.CompareConfig(tmp_path, out, ids[:1], seed=7, smoke=True, n_runs=5).validate()


def test_the_fingerprint_names_the_rule_the_code_and_the_clean_root(tmp_path):
    fp = cw.CompareConfig(tmp_path, tmp_path, ("2024_a",), smoke=True).fingerprint()
    assert fp["rule_sha256"] == cw.rule_sha256() and len(fp["rule_sha256"]) == 64
    assert fp["code_version"] == cw.harness_code_version()
    assert fp["clean_root"] == str(tmp_path.resolve())
    other = cw.CompareConfig(tmp_path / "x", tmp_path, ("2024_a",), smoke=True).fingerprint()
    assert other != fp


def test_a_non_smoke_report_below_the_minimum_runs_cannot_decide(tmp_path):
    cfg = cw.CompareConfig(tmp_path, tmp_path, (), n_runs=wm.MIN_RUNS - 1, smoke=False)
    assert "smoke" in cw.build_report(cfg, [], [])["decision"]["reason"]


def test_a_what_if_over_its_budget_is_its_own_drop_reason(tmp_path):
    from types import SimpleNamespace

    over = SimpleNamespace(reason="_OverBudget: the run went over its time budget", refusal=None)
    other = SimpleNamespace(reason="ValueError: boom", refusal=None)
    assert cw._unavailable(over, "off").startswith("what_if_timeout")
    assert cw._unavailable(other, "off").startswith("what_if_unavailable (off)")
    cfg = cw.CompareConfig(tmp_path, tmp_path, (), smoke=True)
    res = cw.RaceResult("2024_a", 36, [], {"what_if_timeout (enumeration budget exceeded, off)": 3,
                                          "what_if_unavailable (off)": 2}, {})  # fmt: skip
    report = cw.build_report(cfg, [res], [])
    assert report["dropped_timeouts"] == 3
    assert "Timeouts in this run: 3" in cw.render_markdown(report)


def test_the_same_seed_is_used_for_every_variant(tmp_path):
    # one config, one seed: the harness passes cfg.seed to every backend call (checked in the loop
    # test below through the recorded what-if calls)
    assert cw.CompareConfig(tmp_path, tmp_path, ()).seed == 42


# ---- the driver subset -----------------------------------------------------------------------


def test_top_by_start_order_ranks_lap_one_end_times_and_skips_untimed():
    t = {"AAA": 95.0, "BBB": 93.0, "CCC": float("nan"), "DDD": 93.0, "EEE": 99.0}
    assert wm.top_by_start_order(t, 3) == ["BBB", "DDD", "AAA"]  # a tie goes to the code
    assert wm.top_by_start_order(t, 10) == ["BBB", "DDD", "AAA", "EEE"]
    with pytest.raises(ValueError):
        wm.top_by_start_order(t, 0)
    assert wm.MAX_DRIVERS == 10


def test_the_subset_is_the_lap_one_order_and_ignores_the_future(
    strategy_clean_root, scrambled_monza_root
):
    from parc.data.store import RaceStore

    laps = pd.read_parquet(strategy_clean_root / "2024_monza" / "laps.parquet")
    if "role" in laps.columns:
        laps = laps[laps["role"] == "race"]
    one = laps[laps["lap"] == 1].sort_values(["lap_end_s", "driver"])
    expected = list(one["driver"])
    store = RaceStore(strategy_clean_root / "2024_monza")
    assert cw.start_order_drivers(store, 5, 10) == expected
    assert cw.start_order_drivers(store, 5, 2) == expected[:2]
    assert cw.start_order_drivers(store, 10, 10) == expected  # the same at a later cut
    scrambled = RaceStore(scrambled_monza_root(10) / "2024_monza")
    assert cw.start_order_drivers(scrambled, 10, 10) == expected  # and with the future scrambled


def test_only_the_subset_is_scored_and_nothing_replaces_a_drop(strategy_clean_root, strategy_cfg):
    cfg = cw.CompareConfig(
        strategy_clean_root, strategy_clean_root, (), n_runs=20, cuts=(5, 10), max_drivers=2,
        smoke=True,
    )  # fmt: skip
    res = cw.score_race("2024_monza", cfg, strategy_cfg)
    assert len(res.start_subset) == 2
    assert {r.driver for r in res.records} <= set(res.start_subset)
    assert {r.cut for r in res.records} <= {5, 10}


def _toy_cfg(root, **kw):
    kw = {"n_runs": 20, "cuts": (5,), "max_drivers": 3, "smoke": True} | kw
    return cw.CompareConfig(root, root, (), **kw)


def test_a_spec_that_fails_for_one_variant_drops_the_driver_cut_for_all(
    strategy_clean_root, strategy_cfg, monkeypatch
):
    base = cw.score_race(TOY, _toy_cfg(strategy_clean_root), strategy_cfg)
    assert base.records  # the fixture scores driver-cuts when nothing fails
    n_subset = len(base.start_subset)
    original = cw.fitting.build_sim_spec

    def fails_for_best_session(store, cfg, fit, driver, cut, *a, **k):
        if cfg.weekend_prior == "best_session":
            raise RuntimeError("no spec")
        return original(store, cfg, fit, driver, cut, *a, **k)

    monkeypatch.setattr(cw.fitting, "build_sim_spec", fails_for_best_session)
    res = cw.score_race(TOY, _toy_cfg(strategy_clean_root), strategy_cfg)
    assert res.records == []  # dropped for every variant, not scored under off and all_sessions
    reasons = [k for k in res.dropped if "best_session" in k]
    assert len(reasons) == 1 and "RuntimeError" in reasons[0]
    assert res.dropped[reasons[0]] == n_subset  # a drop per driver-cut, none replaced
    assert sum(res.dropped.values()) == n_subset


def test_a_failed_fit_drops_the_whole_subset_at_the_cut_and_names_the_variant(
    strategy_clean_root, strategy_cfg, monkeypatch
):
    n_subset = len(cw.score_race(TOY, _toy_cfg(strategy_clean_root), strategy_cfg).start_subset)
    original = cw.fitting.fit_at_cut

    def fails(store, cfg, cut, **k):
        if cfg.weekend_prior == "all_sessions":
            raise RuntimeError("no fit")
        return original(store, cfg, cut, **k)

    monkeypatch.setattr(cw.fitting, "fit_at_cut", fails)
    res = cw.score_race(TOY, _toy_cfg(strategy_clean_root), strategy_cfg)
    assert res.records == []
    assert res.dropped == {"fit failed at cut 5 (all_sessions) RuntimeError": n_subset}


def test_a_cut_at_or_after_the_flag_drops_the_whole_subset(strategy_clean_root, strategy_cfg):
    res = cw.score_race(TOY, _toy_cfg(strategy_clean_root, cuts=(5, 36)), strategy_cfg)
    assert res.dropped["cut 36 not before the flag"] == len(res.start_subset)


# ---- excluded races --------------------------------------------------------------------------


@pytest.fixture
def clean_root(strategy_clean_root, tmp_path):
    """A copy of the strategy fixture races, with one race stripped of its practice and sprint
    long runs."""
    root = tmp_path / "clean"
    shutil.copytree(strategy_clean_root, root)
    stripped = root / "2024_small_fixture" / "weekend_laps.parquet"
    wl = pd.read_parquet(stripped)
    wl[wl["role"].isin(["qualifying", "sprint_qualifying"])].to_parquet(stripped, index=False)
    return root


def test_discovery_reports_every_excluded_race_with_its_reason(clean_root, strategy_cfg):
    ids = [
        "2024_monza",
        "2024_toy_rules",
        "2024_small_fixture",
        "2024_wet_fixture",
        "2024_thin_fixture",
        "2024_not_built",
    ]
    run, excluded = cw.discover_races(clean_root, ids, strategy_cfg)
    assert run == ["2024_monza", "2024_toy_rules"]
    why = {e.race_id: e.reason for e in excluded}
    assert set(why) == {
        "2024_small_fixture",
        "2024_wet_fixture",
        "2024_thin_fixture",
        "2024_not_built",
    }
    assert "no practice or sprint long run" in why["2024_small_fixture"]
    assert why["2024_wet_fixture"] == "refused: UNSUPPORTED_RACE_CONDITION"
    assert why["2024_thin_fixture"] == "refused: INSUFFICIENT_DATA"
    assert "no clean table" in why["2024_not_built"]


# ---- the data loop on a fixture race ----------------------------------------------------------


@pytest.fixture(scope="module")
def smoke_report(strategy_clean_root, tmp_path_factory):
    """One smoke run over the 36-lap fixture at cut 5, with a few runs. The backend calls are
    recorded, to check the seed and run count."""
    from parc.strategy import baseline

    calls: list[tuple] = []
    original = baseline.BaselineBackend.run_what_if

    def spy(
        self,
        race_id,
        driver,
        cut_lap,
        alt_pit_lap,
        alt_compound,
        alt_stops=None,
        n_runs=500,
        seed=42,
    ):
        calls.append(
            (self.cfg.weekend_prior, driver, cut_lap, alt_pit_lap, alt_stops, n_runs, seed)
        )
        return original(
            self, race_id, driver, cut_lap, alt_pit_lap, alt_compound, alt_stops, n_runs, seed
        )

    baseline.BaselineBackend.run_what_if = spy
    try:
        out = tmp_path_factory.mktemp("compare_out")
        cfg = cw.CompareConfig(
            strategy_clean_root,
            out,
            (TOY, "2024_wet_fixture"),
            n_runs=60,
            seed=7,
            cuts=(5,),
            smoke=True,
        )
        report = cw.run_comparison(cfg)
    finally:
        baseline.BaselineBackend.run_what_if = original
    return report, out, calls


def test_the_loop_scores_the_same_driver_cuts_under_every_variant(smoke_report):
    report, _, _ = smoke_report
    assert report["n_driver_cuts"] >= 1
    for dc in report["driver_cuts"]:
        assert set(dc["scores"]) == set(wm.VARIANTS)
        laps = {s["n_laps"] for s in dc["scores"].values()}
        assert len(laps) == 1 and laps.pop() >= wm.MIN_SCORED_LAPS
        for s in dc["scores"].values():
            assert np.isfinite(s["absolute_s"]) and s["absolute_s"] >= 0.0
            assert s["regret_pts"] >= 0.0 and s["regret_mc_se"] >= 0.0


def test_the_loop_uses_one_seed_and_run_count_for_every_call(smoke_report):
    _, _, calls = smoke_report
    assert calls
    assert {(c[5], c[6]) for c in calls} == {(60, 7)}
    # every variant's backend was asked, with its own switch set on a config copy
    assert {c[0] for c in calls} == set(wm.VARIANTS)


def test_the_loop_reports_the_excluded_race_and_the_drops(smoke_report):
    report, _, _ = smoke_report
    assert report["races_run"] == [TOY]
    assert [e["race_id"] for e in report["races_excluded"]] == ["2024_wet_fixture"]
    assert isinstance(report["dropped"], dict)


def test_a_smoke_run_is_marked_and_does_not_change_the_default(smoke_report):
    report, out, _ = smoke_report
    assert report["smoke"] is True
    assert report["decision"]["default"] == "off"
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "SMOKE RUN" in md
    assert "circular" in md
    # accuracy against the real laps is reported before the regret columns' caveat is dropped
    assert md.index("abs error") < md.index("## Decision")


def test_the_report_files_are_written_and_the_yaml_is_untouched(smoke_report):
    report, out, _ = smoke_report
    on_disk = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert on_disk["n_driver_cuts"] == report["n_driver_cuts"]
    assert (out / "races" / f"{TOY}.json").is_file()
    assert 'weekend_prior: "off"' in (ROOT / "config" / "strategy.yaml").read_text(encoding="utf-8")


def test_resume_reuses_a_saved_race(strategy_clean_root, smoke_report, monkeypatch):
    _, out, _ = smoke_report
    cfg = cw.CompareConfig(
        strategy_clean_root, out, (TOY,), n_runs=60, seed=7, cuts=(5,), smoke=True, resume=True
    )

    def boom(*a, **k):
        raise AssertionError("a saved race was scored again")

    monkeypatch.setattr(cw, "score_race", boom)
    assert cw.run_comparison(cfg)["races_run"] == [TOY]


# ---- the prediction is ex_ante ----------------------------------------------------------------


def test_the_predicted_lap_times_do_not_depend_on_what_happens_after_the_cut(
    strategy_clean_root, scrambled_monza_root, strategy_cfg
):
    """The variants' predictions are ex_ante: rows scrambled after the cut change nothing, with the
    weekend prior on as with it off."""
    from parc.data.store import RaceStore
    from parc.strategy import fitting, sim

    cut = 10

    def predicted(root, variant):
        store = RaceStore(root / "2024_monza")
        cfg = strategy_cfg.model_copy(update={"weekend_prior": variant})
        fit = fitting.fit_at_cut(store, cfg, cut, history_root=root)
        spec = fitting.build_sim_spec(store, cfg, fit, "PIA", cut)
        lay = sim.theta_layout(spec.n_rivals, spec.n_compounds)
        th, tc = spec.theta_mean, spec.target_compound
        return wm.predicted_stint_times(
            b=float(th[lay.b.start]),
            o=float(th[lay.o.start + tc]),
            k=float(th[lay.k.start + tc]),
            f=float(th[lay.f]),
            age_next=float(spec.target_age_next_lap),
            fuel_next=float(spec.fuel_laps_next),
            n=8,
        )

    scrambled = scrambled_monza_root(cut)
    for variant in wm.VARIANTS:
        assert predicted(strategy_clean_root, variant) == pytest.approx(
            predicted(scrambled, variant), abs=0.0
        )


def test_the_harness_reads_hindsight_only_in_its_named_places():
    """The real laps are read by `ex_post_actual_laps` and the real stops by
    `expost.actual_rival_strategies`; the real safety-car windows are never read."""
    import ast

    tree = ast.parse((SCRIPTS / "compare_weekend_prior.py").read_text(encoding="utf-8"))
    used = {
        n.attr
        for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "expost"
    }
    assert used == {"actual_rival_strategies"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
    }
    assert "actual_sc_windows" not in names and "ex_post_inputs" not in names
    assert (
        sum(
            isinstance(n, ast.FunctionDef) and n.name == "ex_post_actual_laps"
            for n in ast.walk(tree)
        )
        == 1
    )
    # and nothing in src/ imports the harness
    for path in (ROOT / "src" / "parc").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "weekend_prior_metrics" not in text and "compare_weekend_prior" not in text


# ---- shards and the aggregate ------------------------------------------------------------------


def test_shards_cover_every_race_exactly_once():
    for n_races, n in [(0, 3), (5, 1), (14, 14), (68, 14), (10, 4), (3, 7)]:
        seen = [k for i in range(n) for k in cw.shard_indices(n_races, (i, n))]
        assert sorted(seen) == list(range(n_races))
    assert cw.shard_indices(5, None) == [0, 1, 2, 3, 4]
    assert cw.shard_indices(7, (1, 3)) == [1, 4]
    assert cw.parse_shard("0/14") == (0, 14)
    for bad in ["14/14", "-1/3", "a/b", "3", "0/0"]:
        with pytest.raises(ValueError):
            cw.parse_shard(bad)


def test_a_real_run_with_a_shard_keeps_the_same_fingerprint_and_rules(tmp_path):
    ids = tuple(cw.configured_race_ids(cw.CONFIG_DIR))
    whole = cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, tmp_path, ids)
    part = cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, tmp_path, ids, shard=(0, 14))
    part.validate()
    assert part.fingerprint() == whole.fingerprint()  # the shard is not part of it
    for kw in ({"n_runs": 999}, {"max_drivers": 5}, {"seed": 7}, {"cuts": (5,)}):
        with pytest.raises(ValueError):
            cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, tmp_path, ids, shard=(0, 14), **kw).validate()
    with pytest.raises(ValueError, match="every configured race"):
        cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, tmp_path, ids[:-1], shard=(0, 14)).validate()
    with pytest.raises(ValueError):
        cw.CompareConfig(cw.DEFAULT_CLEAN_ROOT, tmp_path, ids, shard=(14, 14)).validate()


def _sharded_cfg(root, out, **kw):
    kw = {"n_runs": 20, "cuts": (5,), "max_drivers": 2, "smoke": True} | kw
    ids = (TOY, "2024_monza", "2024_wet_fixture")
    return cw.CompareConfig(root, out, ids, **kw)


def test_a_shard_writes_per_race_files_but_no_report_or_decision(
    strategy_clean_root, strategy_cfg, tmp_path
):
    out = tmp_path / "o"
    done = cw.score_and_save(_sharded_cfg(strategy_clean_root, out, shard=(0, 2)), strategy_cfg)
    assert done == [TOY, "2024_wet_fixture"]  # indices 0 and 2
    assert sorted(p.name for p in (out / "races").iterdir()) == [
        f"{TOY}.json",
        "2024_wet_fixture.json",
    ]
    assert not (out / "results.json").exists() and not (out / "report.md").exists()
    assert json.loads((out / "races" / "2024_wet_fixture.json").read_text())["excluded"]
    with pytest.raises(ValueError, match="aggregate"):
        cw.run_comparison(_sharded_cfg(strategy_clean_root, out, shard=(0, 2)), strategy_cfg)
    assert not list((out / "races").glob("*.tmp"))  # atomic writes leave no temp file


def test_aggregate_refuses_a_missing_race_and_a_fingerprint_mismatch(
    strategy_clean_root, strategy_cfg, tmp_path
):
    out = tmp_path / "o"
    cw.score_and_save(_sharded_cfg(strategy_clean_root, out, shard=(0, 2)), strategy_cfg)
    with pytest.raises(cw.AggregateRefused, match="2024_monza"):
        cw.aggregate(_sharded_cfg(strategy_clean_root, out))
    assert not (out / "results.json").exists()
    cw.score_and_save(_sharded_cfg(strategy_clean_root, out, shard=(1, 2)), strategy_cfg)
    with pytest.raises(cw.AggregateRefused, match="fingerprint"):
        cw.aggregate(_sharded_cfg(strategy_clean_root, out, n_runs=21))
    assert not (out / "results.json").exists()
    assert cw.aggregate(_sharded_cfg(strategy_clean_root, out))["races_run"]
    assert cw.main(
        ["--aggregate", "--smoke", "--n-runs", "21", "--out-dir", str(out), "--races", TOY]
    ) == 2  # fmt: skip


def test_aggregate_of_shards_equals_a_normal_run(strategy_clean_root, strategy_cfg, tmp_path):
    whole_out, shard_out = tmp_path / "whole", tmp_path / "shards"
    whole = cw.run_comparison(_sharded_cfg(strategy_clean_root, whole_out), strategy_cfg)
    for i in range(3):
        cw.score_and_save(_sharded_cfg(strategy_clean_root, shard_out, shard=(i, 3)), strategy_cfg)
    agg = cw.aggregate(_sharded_cfg(strategy_clean_root, shard_out))
    assert agg["config"] == whole["config"]
    assert agg == whole | {"config": agg["config"]}
    assert whole["n_driver_cuts"] >= 1
    assert (shard_out / "report.md").read_text() == (whole_out / "report.md").read_text()


def test_the_script_sets_single_thread_libraries_before_numpy():
    text = (SCRIPTS / "compare_weekend_prior.py").read_text(encoding="utf-8")
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        assert var in text
    assert text.index("OMP_NUM_THREADS") < text.index("import numpy")

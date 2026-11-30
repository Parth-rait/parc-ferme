"""The weekend prior behind its switch (PLAN_TRACK_A.md A2b).

Two kinds of data, both synthetic (no cache, no network). The strategy fixture race of
tests/synth.py (`2024_monza`: three drivers, one compound each per practice session, so no driver
is on two compounds, as at the real Monza 2024), and frames built here with `long_run_rows`, whose
truth is known: wear k and offset o per compound, in-run slope = k - f with the era fuel effect f.
The ids are fixture names only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import yaml

import synth
from parc.core import Cut
from parc.data.store import RaceStore
from parc.strategy import fitting
from parc.strategy.baseline import BaselineBackend
from parc.strategy.weekend import CAVEAT, weekend_prior

from .helpers import ROOT, figures_in, long_run_rows, weekend_frame

MONZA = "2024_monza"
K = {"SOFT": 0.09, "MEDIUM": 0.05, "HARD": 0.03}  # true wear rates of the built frames
O = {"SOFT": -0.6, "MEDIUM": 0.0, "HARD": 0.5}  # noqa: E741  true offsets against MEDIUM


@pytest.fixture
def wp(strategy_cfg):
    return strategy_cfg.weekend_params


@pytest.fixture
def store(strategy_clean_root):
    return RaceStore(strategy_clean_root / MONZA)


def _weekend(store: RaceStore) -> pd.DataFrame:
    return store.weekend_table("weekend_laps", Cut(race_id=store.race_id, lap=0))


def _on(cfg, mode: str):
    return cfg.model_copy(update={"weekend_prior": mode})


def _run(f, session, role, driver, compound, *, k=None, base=80.0, **kw):
    """A built run with wear k (default the compound's) and offset O[compound]."""
    k = K[compound] if k is None else k
    return long_run_rows(
        session,
        role,
        driver,
        compound,
        intercept=base + O[compound],
        net_slope=k - f,
        **kw,
    )


def _truth_frame(f: float, noise: float = 0.02) -> pd.DataFrame:
    """Two drivers, each on all three compounds in Practice 2, and a longer Practice 1 on MEDIUM."""
    runs = []
    seed = 0
    for d, base in (("AAA", 80.0), ("BBB", 80.7)):
        for c in K:
            seed += 1
            runs.append(_run(f, "Practice 2", "practice", d, c, base=base, noise=noise, seed=seed))
    return weekend_frame(*runs)


# ---- the plan's three tests ---------------------------------------------------------------------


def test_weekend_prior_ignores_the_race(strategy_clean_root, tmp_path, race_cfg, wp):
    race = race_cfg(MONZA)
    store = RaceStore(strategy_clean_root / MONZA)
    a = weekend_prior(_weekend(store), race, "all_sessions", wp)
    assert a.runs and a.compounds["MEDIUM"].wear_rate is not None  # not vacuous: it estimated
    scrambled = synth.scramble_after(strategy_clean_root / MONZA, 0, tmp_path / MONZA, seed=3)
    before = pd.read_parquet(strategy_clean_root / MONZA / "laps.parquet")
    after = pd.read_parquet(scrambled / "laps.parquet")
    assert not before.equals(after)  # the scramble did change the race laps
    b = weekend_prior(_weekend(RaceStore(scrambled)), race, "all_sessions", wp)
    assert a == b


def test_race_rows_in_the_table_are_never_read(wp, race_cfg):
    f = wp.fuel_effect_s_per_lap
    clean = _truth_frame(f)
    race_rows = _run(f, "Race", "race", "AAA", "HARD", k=0.5, base=70.0, n_laps=30)
    both = weekend_frame(clean, race_rows)
    a = weekend_prior(clean, race_cfg(MONZA), "all_sessions", wp)
    assert a.compounds["HARD"].wear_rate is not None
    assert weekend_prior(both, race_cfg(MONZA), "all_sessions", wp) == a


def test_no_offset_without_two_compound_long_runs(store, race_cfg, wp):
    # The fixture is Monza 2024 in shape: no driver runs two compounds in any session.
    laps = _weekend(store)
    practice = laps[laps["role"] == "practice"]
    assert practice.groupby("driver")["compound"].nunique().max() == 1
    assert laps[laps["role"] == "qualifying"]["compound"].nunique() == 1  # SOFT only, no long run
    p = weekend_prior(laps, race_cfg(MONZA), "all_sessions", wp)
    assert set(p.compounds) == {"SOFT", "MEDIUM", "HARD"}
    for c in ("SOFT", "HARD"):
        assert p.compounds[c].offset_vs_medium is None
        assert p.compounds[c].offset_sd_s is None
        assert p.prior_sources[f"o_{c}"] == "default"
    assert p.compounds["MEDIUM"].offset_vs_medium is None  # the reference, 0 by definition
    for c in ("SOFT", "MEDIUM", "HARD"):  # but the wear rates are estimated
        assert p.compounds[c].wear_rate is not None
        assert p.prior_sources[f"k_{c}"].startswith("weekend")


def test_switch_off_changes_nothing(store, strategy_cfg):
    assert strategy_cfg.weekend_prior == "off"  # the shipped default
    wild = strategy_cfg.weekend_params.model_copy(
        update={"transfer_sd_mult": 50.0, "min_runs_per_compound": 1}
    )
    cfg = strategy_cfg.model_copy(update={"weekend_params": wild})  # off, but other settings
    for cut in (1, 5, 10, 25):
        a = fitting.fit_at_cut(store, strategy_cfg, cut)
        b = fitting.fit_at_cut(store, cfg, cut)
        assert np.array_equal(a.theta_mean, b.theta_mean)
        assert np.array_equal(a.theta_cov, b.theta_cov)
        assert a.prior_influence == b.prior_influence and a.priors_dominant == b.priors_dominant
        assert a.prior_sources == b.prior_sources
        assert all(v == "default" for k, v in a.prior_sources.items() if k[:2] in ("k_", "o_"))
        assert fitting.to_state(a, strategy_cfg) == fitting.to_state(b, cfg)


def test_switch_off_backend_state_is_identical(strategy_clean_root, strategy_cfg):
    off = BaselineBackend(RaceStore(strategy_clean_root / MONZA), strategy_cfg)
    explicit = BaselineBackend(RaceStore(strategy_clean_root / MONZA), _on(strategy_cfg, "off"))
    assert off.fit_at_cut(MONZA, 10) == explicit.fit_at_cut(MONZA, 10)


def test_mode_off_is_an_empty_prior_and_a_bad_mode_is_refused(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    p = weekend_prior(_truth_frame(f), race_cfg(MONZA), "off", wp)
    assert p.compounds == {} and p.runs == () and p.prior_sources == {}
    with pytest.raises(ValueError, match="mode"):
        weekend_prior(_truth_frame(f), race_cfg(MONZA), "some_sessions", wp)


# ---- what it estimates --------------------------------------------------------------------------


def test_it_recovers_wear_and_offsets_from_built_runs(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    p = weekend_prior(_truth_frame(f), race_cfg(MONZA), "all_sessions", wp)
    for c in K:
        cp = p.compounds[c]
        assert cp.n_runs == 2 and cp.sessions == ("Practice 2",)
        assert cp.wear_rate.value == pytest.approx(K[c], abs=0.01)
        assert cp.wear_rate.unit == "s/lap"
    for c in ("SOFT", "HARD"):
        o = p.compounds[c].offset_vs_medium
        assert o is not None and o.unit == "s"
        assert o.value == pytest.approx(O[c], abs=0.05)
        assert p.compounds[c].offset_sd_s >= wp.min_offset_sd_s
    assert p.compounds["MEDIUM"].offset_vs_medium is None
    assert p.sessions_used == ("Practice 2",)
    assert p.prior_sources["k_HARD"] == "weekend (Practice 2)"
    assert p.prior_sources["o_SOFT"] == "weekend (Practice 2)"


def test_each_run_has_its_own_intercept(race_cfg, wp):
    """A level difference between runs (fuel load, engine mode) moves a gap, never the wear. One run
    is on a used set (ages 11 to 20) at a different level: a pooled intercept would read the level
    jump as wear."""
    f = wp.fuel_effect_s_per_lap
    runs = [
        _run(f, "Practice 2", "practice", "AAA", "MEDIUM", base=80.0, noise=0.01, seed=1),
        _run(f, "Practice 2", "practice", "BBB", "MEDIUM", base=83.0, noise=0.01, seed=2, age0=10),
        _run(f, "Practice 2", "practice", "CCC", "MEDIUM", base=77.0, noise=0.01, seed=3),
    ]
    p = weekend_prior(weekend_frame(*runs), race_cfg(MONZA), "all_sessions", wp)
    assert p.compounds["MEDIUM"].n_runs == 3
    assert p.compounds["MEDIUM"].wear_rate.value == pytest.approx(K["MEDIUM"], abs=0.01)


def test_best_session_and_all_sessions_weight_by_role(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    best = [
        _run(f, "Practice 2", "practice", d, "MEDIUM", noise=0.01, seed=i)
        for i, d in enumerate(("AAA", "BBB", "CCC"))
    ]
    other = [_run(f, "Practice 1", "practice", "AAA", "MEDIUM", k=0.20, noise=0.01, seed=9)]
    frame = weekend_frame(*best, *other)
    b = weekend_prior(frame, race_cfg(MONZA), "best_session", wp)
    a = weekend_prior(frame, race_cfg(MONZA), "all_sessions", wp)
    assert b.sessions_used == ("Practice 2",) and b.compounds["MEDIUM"].n_runs == 3
    assert a.sessions_used == ("Practice 1", "Practice 2") and a.compounds["MEDIUM"].n_runs == 4
    kb, ka = b.compounds["MEDIUM"].wear_rate.value, a.compounds["MEDIUM"].wear_rate.value
    assert kb == pytest.approx(K["MEDIUM"], abs=0.01)
    assert ka > kb  # the other practice session pulls the estimate...
    equal_weight = (3 * K["MEDIUM"] + 0.20) / 4
    assert ka < equal_weight - 0.005  # ...less than an equal weight would
    assert {r.sd_mult for r in a.runs if r.session == "Practice 1"} == {wp.other_practice_sd_mult}
    assert {r.sd_mult for r in a.runs if r.session == "Practice 2"} == {1.0}


def test_the_sprint_counts_most(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    sprint = [
        _run(f, "Sprint", "sprint", d, "MEDIUM", noise=0.01, seed=i) for i, d in enumerate("AB")
    ]
    fp1 = [
        _run(f, "Practice 1", "practice", d, "MEDIUM", noise=0.01, seed=5 + i)
        for i, d in enumerate("ABC")
    ]
    fp2 = [_run(f, "Practice 2", "practice", "A", "MEDIUM", k=0.2, noise=0.01, seed=9)]
    frame = weekend_frame(*sprint, *fp1, *fp2)
    b = weekend_prior(frame, race_cfg(MONZA), "best_session", wp)
    assert b.sessions_used == ("Practice 1", "Sprint")  # the sprint and the busiest practice
    a = weekend_prior(frame, race_cfg(MONZA), "all_sessions", wp)
    assert {r.sd_mult for r in a.runs if r.session in ("Sprint", "Practice 1")} == {1.0}
    assert {r.sd_mult for r in a.runs if r.session == "Practice 2"} == {wp.other_practice_sd_mult}


def test_the_widened_uncertainty_is_at_least_the_floor(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    p = weekend_prior(
        _truth_frame(f, noise=0.0), race_cfg(MONZA), "all_sessions", wp
    )  # a perfect fit
    for c in K:
        assert p.compounds[c].wear_sd_s_per_lap >= wp.min_wear_sd_s_per_lap


def test_a_gap_across_sessions_is_wider_than_one_in_a_session(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    same = [
        _run(f, "Practice 2", "practice", d, c, noise=0.02, seed=i * 3 + j)
        for i, d in enumerate("AB")
        for j, c in enumerate(("MEDIUM", "HARD"))
    ]
    apart = [
        _run(
            f,
            "Practice 2" if c == "MEDIUM" else "Practice 1",
            "practice",
            d,
            c,
            noise=0.02,
            seed=i * 3 + j,
        )
        for i, d in enumerate("AB")
        for j, c in enumerate(("MEDIUM", "HARD"))
    ]
    ps = weekend_prior(weekend_frame(*same), race_cfg(MONZA), "all_sessions", wp)
    pa = weekend_prior(weekend_frame(*apart), race_cfg(MONZA), "all_sessions", wp)
    assert ps.compounds["HARD"].offset_vs_medium is not None
    assert pa.compounds["HARD"].offset_vs_medium is not None
    assert pa.compounds["HARD"].offset_sd_s > ps.compounds["HARD"].offset_sd_s


# ---- qualifying, fallbacks, the cross-check -----------------------------------------------------


def test_qualifying_never_feeds_pace(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    practice = [
        _run(f, "Practice 2", "practice", d, c, noise=0.01, seed=i)
        for i, (d, c) in enumerate((("A", "MEDIUM"), ("B", "MEDIUM"), ("A", "SOFT"), ("B", "SOFT")))
    ]

    def quali(scale: float) -> pd.DataFrame:
        rows = [
            _run(f, name, role, d, "HARD", k=0.0, base=60.0 * scale, n_laps=8)
            for name, role in (
                ("Qualifying", "qualifying"),
                ("Sprint Qualifying", "sprint_qualifying"),
            )
            for d in "AB"
        ]
        return weekend_frame(*rows)

    base = weekend_prior(weekend_frame(*practice), race_cfg(MONZA), "all_sessions", wp)
    a = weekend_prior(weekend_frame(*practice, quali(1.0)), race_cfg(MONZA), "all_sessions", wp)
    b = weekend_prior(weekend_frame(*practice, quali(1.5)), race_cfg(MONZA), "all_sessions", wp)
    assert a.compounds["HARD"].wear_rate is None  # qualifying-only HARD has no pace evidence
    assert a.prior_sources["k_HARD"] == "default"
    assert a.compounds == b.compounds == base.compounds  # not a single pace figure moved
    assert a.runs == base.runs and a.prior_sources == base.prior_sources
    assert {r.role for r in a.runs} == {"practice"}
    assert a.qualifying_sets == {"HARD": 4}  # set usage is all it is used for
    assert base.qualifying_sets == {}


def test_a_compound_without_enough_long_runs_falls_back_and_says_so(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    runs = [
        _run(f, "Practice 2", "practice", d, "MEDIUM", noise=0.01, seed=i)
        for i, d in enumerate("ABC")
    ]
    runs.append(_run(f, "Practice 2", "practice", "A", "HARD", noise=0.01, seed=7))  # one run
    p = weekend_prior(weekend_frame(*runs), race_cfg(MONZA), "all_sessions", wp)
    assert wp.min_runs_per_compound == 2
    assert p.compounds["MEDIUM"].wear_rate is not None
    assert p.compounds["HARD"].wear_rate is None and p.compounds["HARD"].n_runs == 0
    assert p.compounds["SOFT"].wear_rate is None
    assert p.prior_sources["k_MEDIUM"].startswith("weekend")
    assert p.prior_sources["k_HARD"] == "default" and p.prior_sources["k_SOFT"] == "default"
    assert p.prior_sources["o_HARD"] == "default" and p.prior_sources["o_SOFT"] == "default"


def test_a_weekend_with_no_usable_session_gives_all_defaults(race_cfg, wp):
    for empty in (pd.DataFrame(), pd.DataFrame(columns=["role"])):
        p = weekend_prior(empty, race_cfg(MONZA), "all_sessions", wp)
        assert set(p.compounds) == {"SOFT", "MEDIUM", "HARD"} and p.runs == ()
        assert all(v == "default" for v in p.prior_sources.values()) and p.prior_sources


def test_the_pit_lane_cross_check_is_not_a_prior(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    runs = [
        _run(f, "Practice 2", "practice", d, "MEDIUM", noise=0.01, seed=i, pit_lane_s=lane)
        for i, (d, lane) in enumerate((("A", 21.0), ("B", 25.0), ("C", 60.0)))  # 60 s: a real stop
    ]
    sprint = _run(f, "Sprint", "sprint", "A", "MEDIUM", noise=0.01, seed=8, pit_lane_s=30.0)
    p = weekend_prior(weekend_frame(*runs, sprint), race_cfg(MONZA), "all_sessions", wp)
    chk = p.pit_lane_check
    assert chk is not None and chk.value == pytest.approx(23.0)  # the sprint's 30 s is not used
    assert chk.evidence == "INFERRED" and chk.unit == "s"
    # the cross-check never reaches a prior: change the lane times, nothing else moves
    runs2 = [
        _run(f, "Practice 2", "practice", d, "MEDIUM", noise=0.01, seed=i, pit_lane_s=lane)
        for i, (d, lane) in enumerate((("A", 31.0), ("B", 35.0), ("C", 60.0)))
    ]
    q = weekend_prior(weekend_frame(*runs2, sprint), race_cfg(MONZA), "all_sessions", wp)
    assert q.pit_lane_check.value == pytest.approx(33.0)
    assert q.compounds == p.compounds and q.prior_sources == p.prior_sources


def test_every_weekend_figure_is_inferred_ex_ante_with_the_caveat(store, race_cfg, wp):
    p = weekend_prior(_weekend(store), race_cfg(MONZA), "all_sessions", wp)
    figs = figures_in(p)
    assert len(figs) >= 4 and p.pit_lane_check is not None
    for fig in figs:
        assert fig.evidence == "INFERRED" and fig.mode == "ex_ante"
        assert "fuel load" in fig.caveat or "drive-through" in fig.caveat
    for fig in (c.wear_rate for c in p.compounds.values()):
        assert "fuel load" in fig.caveat and "engine mode" in fig.caveat
    assert "fuel load" in CAVEAT and "engine mode" in CAVEAT


def test_the_long_run_thresholds_equal_params_yaml(wp):
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))["long_runs"]
    assert wp.long_runs.min_laps == params["min_laps"]
    assert wp.long_runs.max_ratio == params["max_ratio"]


def test_the_shipped_switch_is_off_and_every_setting_is_labelled_assumed():
    text = (ROOT / "config" / "strategy.yaml").read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if x.startswith("weekend_prior:"))
    assert '"off"' in line and "ASSUMED" in line
    block = text[text.index("weekend_params:") : text.index("caveats:")]
    for entry in block.splitlines()[1:]:
        if entry.strip() and not entry.lstrip().startswith("#") and ":" in entry:
            key = entry.split(":")[0].strip()
            if key != "long_runs":  # the header of the nested thresholds, labelled on each
                assert "ASSUMED" in entry, f"{key} is not labelled ASSUMED"


# ---- in the fit ---------------------------------------------------------------------------------


def test_the_weekend_prior_changes_the_fit_and_marks_its_sources(store, strategy_cfg):
    on = _on(strategy_cfg, "all_sessions")
    off_fit = fitting.fit_at_cut(store, strategy_cfg, 5)
    on_fit = fitting.fit_at_cut(store, on, 5)
    assert all(v.startswith("weekend") for k, v in on_fit.prior_sources.items() if k[:2] == "k_")
    assert on_fit.prior_sources["o_SOFT"] == "default"  # no two-compound driver: no offset prior
    assert not np.array_equal(off_fit.theta_mean, on_fit.theta_mean)  # not vacuous
    # a prior-sourced coefficient is INFERRED, not ASSUMED
    state = fitting.to_state(on_fit, on)
    off_state = fitting.to_state(off_fit, strategy_cfg)
    for c in ("SOFT", "MEDIUM", "HARD"):
        assert state.params[f"k_{c}"].evidence == "INFERRED"
        assert state.prior_sources[f"k_{c}"].startswith("weekend")
        assert "weekend" in state.params[f"k_{c}"].caveat
    assert off_state.params["k_HARD"].evidence == "ASSUMED"
    assert state.params["o_SOFT"].evidence == "ASSUMED"  # still the default
    # at cut 1 no race lap is clean: every k is its prior, and now the weekend's
    one = fitting.fit_at_cut(store, on, 1)
    base = fitting.fit_at_cut(store, strategy_cfg, 1)
    assert one.priors_dominant and base.priors_dominant
    s1 = fitting.to_state(one, on)
    assert all(s1.params[f"k_{c}"].evidence == "INFERRED" for c in ("SOFT", "MEDIUM", "HARD"))
    prior = weekend_prior(_weekend(store), synth.race_cfg(MONZA), "all_sessions", on.weekend_params)
    lay = one.layout
    for c, name in enumerate(one.compounds):
        assert one.theta_mean[lay.k.start + c] == pytest.approx(
            prior.compounds[name].wear_rate.value
        )


def test_the_ridge_weight_of_the_prior_falls_as_race_laps_arrive(store, strategy_cfg):
    on = _on(strategy_cfg, "all_sessions")
    cuts = (3, 8, 15, 30, 50)
    infl = [fitting.fit_at_cut(store, on, cut).prior_influence["k_MEDIUM"] for cut in cuts]
    assert all(0.0 < x <= 1.0 for x in infl)
    assert all(a > b for a, b in zip(infl, infl[1:], strict=False)), infl
    # and the weekend prior itself does not move with the cut
    race = synth.race_cfg(MONZA)
    first = weekend_prior(_weekend(store), race, "all_sessions", on.weekend_params)
    later = weekend_prior(
        store.weekend_table("weekend_laps", Cut(race_id=MONZA, lap=store.total_laps)),
        race,
        "all_sessions",
        on.weekend_params,
    )
    assert first == later


def test_insufficient_weekend_evidence_leaves_the_fit_unchanged(store, strategy_cfg):
    """best_session on the fixture: one run per compound, below the minimum, so every compound keeps
    the A2 default and the fit is the off fit."""
    cfg = _on(strategy_cfg, "best_session")
    p = weekend_prior(_weekend(store), synth.race_cfg(MONZA), "best_session", cfg.weekend_params)
    assert p.runs == () and all(c.wear_rate is None for c in p.compounds.values())
    a = fitting.fit_at_cut(store, strategy_cfg, 10)
    b = fitting.fit_at_cut(store, cfg, 10)
    assert np.array_equal(a.theta_mean, b.theta_mean) and a.prior_sources == b.prior_sources


def test_a_recommendation_with_the_prior_on_ignores_what_happens_after_the_cut(
    strategy_cfg, strategy_clean_root, scrambled_monza_root
):
    on = _on(strategy_cfg, "all_sessions")
    cut = 12
    real = fitting.fit_at_cut(RaceStore(strategy_clean_root / MONZA), on, cut)
    other = fitting.fit_at_cut(RaceStore(scrambled_monza_root(cut) / MONZA), on, cut)
    assert any(v.startswith("weekend") for v in real.prior_sources.values())  # the prior was used
    assert np.array_equal(real.theta_mean, other.theta_mean)
    assert np.array_equal(real.theta_cov, other.theta_cov)
    assert real.prior_influence == other.prior_influence
    assert real.pit_loss_s == other.pit_loss_s


def test_the_switch_on_reads_the_weekend_table_with_a_cut(store, strategy_cfg, monkeypatch):
    seen: list[tuple[str, int]] = []
    orig = RaceStore.weekend_table

    def spy(self, name, cut):
        seen.append((name, cut.lap))
        return orig(self, name, cut)

    monkeypatch.setattr(RaceStore, "weekend_table", spy)
    fitting.fit_at_cut(store, _on(strategy_cfg, "all_sessions"), 7)
    assert seen == [("weekend_laps", 7)]
    seen.clear()
    fitting.fit_at_cut(store, strategy_cfg, 7)
    assert seen == []  # off: no weekend read at all


def test_weekend_module_reads_no_real_strategy():
    from .helpers import calls_outside, importers_of

    assert "parc.strategy.weekend" not in importers_of("parc.strategy.expost")
    assert not [h for h in calls_outside("actual_strategy", "strategy/expost.py") if "weekend" in h]
    assert not [
        h for h in calls_outside("actual_sc_windows", "strategy/expost.py") if "weekend" in h
    ]


def test_a_what_if_with_the_prior_on_runs_and_says_so(strategy_clean_root, strategy_cfg):
    from .helpers import PIA_VISIBLE_CUT

    def run(cfg):
        be = BaselineBackend(RaceStore(strategy_clean_root / MONZA), cfg)
        return be.run_what_if(MONZA, "PIA", PIA_VISIBLE_CUT, 30, "HARD", n_runs=50)

    on, off = run(_on(strategy_cfg, "all_sessions")), run(strategy_cfg)
    assert on.status == "ok" and off.status == "ok"
    assert any("Weekend prior on" in c and "INFERRED" in c for c in on.caveats)
    assert not any("Weekend prior" in c for c in off.caveats)
    assert any(v.startswith("weekend") for v in on.prior_sources.values())
    assert all(v == "default" for k, v in off.prior_sources.items() if k[:2] in ("k_", "o_"))


# ---- the widths and the fallbacks (review of A2b) -----------------------------------------------


def _two_compound_frame(f, *, hard_k_by_driver=None, hard_base_by_driver=None, noise=0.02):
    """Drivers AAA and BBB, each on MEDIUM and HARD in Practice 2."""
    runs, seed = [], 0
    for d in ("AAA", "BBB"):
        for c in ("MEDIUM", "HARD"):
            seed += 1
            k = (hard_k_by_driver or {}).get(d) if c == "HARD" else None
            base = (hard_base_by_driver or {}).get(d, 80.0) if c == "HARD" else 80.0
            runs.append(
                _run(
                    f, "Practice 2", "practice", d, c, k=k, base=base - O[c], noise=noise, seed=seed
                )
            )
    return weekend_frame(*runs)


def _prior(frame, race_cfg, wp, **update):
    return weekend_prior(frame, race_cfg(MONZA), "all_sessions", wp.model_copy(update=update))


def test_the_wear_sd_includes_the_fuel_effect_sd(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    p = _prior(_truth_frame(f, noise=0.0), race_cfg, wp)
    assert wp.fuel_effect_sd_s_per_lap > wp.min_wear_sd_s_per_lap  # else the floor hides the term
    for c in K:  # a perfect fit: the sd of the fuel effect is all there is
        got = p.compounds[c].wear_sd_s_per_lap
        assert got == pytest.approx(wp.fuel_effect_sd_s_per_lap, abs=1e-6)


def test_transfer_sd_mult_widens_the_wear_and_offset_sds(race_cfg, wp):
    frame = _two_compound_frame(wp.fuel_effect_s_per_lap, noise=0.05)
    narrow = _prior(frame, race_cfg, wp, transfer_sd_mult=1.0)
    wide = _prior(frame, race_cfg, wp, transfer_sd_mult=8.0)
    assert wide.compounds["HARD"].offset_sd_s > narrow.compounds["HARD"].offset_sd_s
    assert wide.compounds["HARD"].wear_sd_s_per_lap > narrow.compounds["HARD"].wear_sd_s_per_lap
    assert wide.compounds["MEDIUM"].wear_sd_s_per_lap > narrow.compounds["MEDIUM"].wear_sd_s_per_lap


def test_the_offset_sd_includes_the_run_mismatch_term(race_cfg, wp):
    frame = _two_compound_frame(wp.fuel_effect_s_per_lap, noise=0.01)
    on = _prior(frame, race_cfg, wp)
    off = _prior(frame, race_cfg, wp, offset_run_mismatch_sd_s=0.0)
    assert wp.offset_run_mismatch_sd_s == 0.3
    assert on.compounds["HARD"].offset_sd_s >= wp.offset_run_mismatch_sd_s
    assert off.compounds["HARD"].offset_sd_s < wp.offset_run_mismatch_sd_s
    assert off.compounds["HARD"].offset_sd_s >= wp.min_offset_sd_s


def test_a_slope_below_the_fuel_effect_gives_no_wear_prior_and_says_why(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    runs = [
        _run(f, "Practice 2", "practice", d, "MEDIUM", noise=0.01, seed=i)
        for i, d in enumerate("AB")
    ] + [
        _run(f, "Practice 2", "practice", d, "HARD", k=-0.1, noise=0.01, seed=5 + i)
        for i, d in enumerate("AB")
    ]  # lap times fall faster than fuel alone explains: track evolution, not wear
    p = weekend_prior(weekend_frame(*runs), race_cfg(MONZA), "all_sessions", wp)
    assert p.compounds["HARD"].wear_rate is None and p.compounds["HARD"].wear_sd_s_per_lap is None
    src = p.prior_sources["k_HARD"]
    assert src.startswith("default") and "fuel effect" in src and "track evolution" in src
    assert p.prior_sources["k_MEDIUM"].startswith("weekend")
    assert p.compounds["MEDIUM"].wear_rate.evidence == "INFERRED"


def test_runs_or_drivers_that_disagree_widen_the_sds(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    a = _prior(_two_compound_frame(f, noise=0.01), race_cfg, wp)
    w = _prior(
        _two_compound_frame(f, hard_k_by_driver={"AAA": 0.02, "BBB": 0.12}, noise=0.01),
        race_cfg,
        wp,
    )
    g = _prior(
        _two_compound_frame(f, hard_base_by_driver={"AAA": 80.0, "BBB": 81.0}, noise=0.01),
        race_cfg,
        wp,
    )
    assert w.compounds["HARD"].wear_sd_s_per_lap > 2 * a.compounds["HARD"].wear_sd_s_per_lap
    assert g.compounds["HARD"].offset_sd_s > 1.5 * a.compounds["HARD"].offset_sd_s


def test_min_runs_per_compound_is_honoured(race_cfg, wp):
    f = wp.fuel_effect_s_per_lap
    frame = weekend_frame(
        *[
            _run(f, "Practice 2", "practice", d, "MEDIUM", noise=0.01, seed=i)
            for i, d in enumerate("AB")
        ]
    )
    two = _prior(frame, race_cfg, wp)
    three = _prior(frame, race_cfg, wp, min_runs_per_compound=3)
    assert two.compounds["MEDIUM"].wear_rate is not None
    assert three.compounds["MEDIUM"].wear_rate is None and three.runs == ()
    assert three.prior_sources["k_MEDIUM"] == "default"


# ---- the ridge uses the weekend values and widths -------------------------------------------------


def _solve_with(store, cfg, cut, prior):
    vis = fitting._visible(store, cfg, cut)
    drivers = tuple(sorted(set(vis.laps["driver"])))
    lay = fitting._Layout(drivers, tuple(cfg.compounds.dry), cfg.compounds.reference)
    rows = fitting._fit_rows(vis, cfg)
    b0 = float(rows["lap_time_s"].median())
    return fitting._solve(rows, lay, cfg, cfg.fuel.f_prior_s_per_lap, b0, prior), lay


def _with_cp(prior, name, **update):
    cp = prior.compounds[name].model_copy(update=update)
    return prior.model_copy(update={"compounds": {**prior.compounds, name: cp}})


def test_the_ridge_uses_the_weekend_wear_value_and_sd(store, strategy_cfg, wp):
    base = weekend_prior(_weekend(store), synth.race_cfg(MONZA), "all_sessions", wp)
    target = 0.4
    wr = base.compounds["MEDIUM"].wear_rate.model_copy(update={"value": target})
    tight = _with_cp(base, "MEDIUM", wear_rate=wr, wear_sd_s_per_lap=1e-5)
    loose = _with_cp(base, "MEDIUM", wear_rate=wr, wear_sd_s_per_lap=5.0)
    st, lay = _solve_with(store, strategy_cfg, 30, tight)
    sl, _ = _solve_with(store, strategy_cfg, 30, loose)
    i = lay.names.index("k_MEDIUM")
    assert st.theta[i] == pytest.approx(target, abs=1e-3)  # the weekend sd, not the era tau_k
    assert abs(sl.theta[i] - target) > 0.1  # a wide prior lets the race laps decide


def test_the_ridge_applies_the_weekend_offset_prior_with_its_sd(store, strategy_cfg, wp):
    truth = _truth_frame(wp.fuel_effect_s_per_lap)
    base = weekend_prior(truth, synth.race_cfg(MONZA), "all_sessions", wp)
    target = -2.0
    o = base.compounds["SOFT"].offset_vs_medium.model_copy(update={"value": target})
    tight = _with_cp(base, "SOFT", offset_vs_medium=o, offset_sd_s=1e-5)
    loose = _with_cp(base, "SOFT", offset_vs_medium=o, offset_sd_s=5.0)
    none = _with_cp(base, "SOFT", offset_vs_medium=None, offset_sd_s=None)
    st, lay = _solve_with(store, strategy_cfg, 5, tight)
    sl, _ = _solve_with(store, strategy_cfg, 5, loose)
    sn, _ = _solve_with(store, strategy_cfg, 5, none)
    i = lay.names.index("o_SOFT")
    assert st.theta[i] == pytest.approx(target, abs=1e-3)
    assert abs(st.theta[i] - target) < abs(sn.theta[i] - target) - 0.1  # toward the prior
    assert abs(sl.theta[i] - target) > abs(st.theta[i] - target)  # its sd is what holds it


def test_the_fuel_sensitivity_solves_move_the_weekend_wear_prior(store, strategy_cfg, monkeypatch):
    calls = []
    orig = fitting._solve

    def spy(rows, lay, cfg, f_prior, b0, prior=None):
        calls.append((f_prior, prior))
        return orig(rows, lay, cfg, f_prior, b0, prior)

    monkeypatch.setattr(fitting, "_solve", spy)
    lo, hi = strategy_cfg.fuel.sensitivity_range_s_per_lap
    fitting.fit_at_cut(store, _on(strategy_cfg, "all_sessions"), 12)
    by_f = dict(calls)
    assert lo in by_f and hi in by_f and lo != hi
    for c in ("SOFT", "MEDIUM", "HARD"):
        k_lo = by_f[lo].compounds[c].wear_rate.value
        k_hi = by_f[hi].compounds[c].wear_rate.value
        assert k_hi - k_lo == pytest.approx(hi - lo)  # the add-back follows f
    calls.clear()
    fitting.fit_at_cut(store, strategy_cfg, 12)  # off: no prior anywhere
    assert calls and all(pr is None for _, pr in calls)

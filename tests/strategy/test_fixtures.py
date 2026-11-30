"""The strategy fixtures are what the strategy tests say they are. These tests need no strategy
code: they check tests/synth.py's strategy races against the data engine's own verdicts."""

from __future__ import annotations

import json

import pandas as pd
import pytest

import synth
from parc.core import Cut
from parc.data.eligibility import eligibility
from parc.data.models import EligibilityParams, RaceNotEligible
from parc.data.store import RaceStore

ELIGIBLE = [r for r, (_, code) in synth.STRATEGY_RACES.items() if code is None]
REFUSED = [r for r, (_, code) in synth.STRATEGY_RACES.items() if code is not None]


@pytest.mark.parametrize("race_id", ELIGIBLE)
def test_eligible_fixture_races_pass_eligibility(race_id):
    """With the result-driver minimum lowered to the three cars: the thresholds' default of ten
    cars is a property of real grids, and a three-car race cannot meet it."""
    raw = synth.synthetic_weekend(**synth.strategy_options(race_id))
    assert eligibility(raw, EligibilityParams(min_result_drivers=3)).race == "ok"


@pytest.mark.parametrize("race_id", REFUSED)
def test_refused_fixture_races_carry_the_engines_own_verdict(race_id):
    raw = synth.synthetic_weekend(**synth.strategy_options(race_id))
    verdict = eligibility(raw, EligibilityParams())
    assert str(verdict.race) == synth.STRATEGY_RACES[race_id][1]


def test_strategy_clean_root_holds_every_fixture_race(strategy_clean_root):
    for race_id, (_, code) in synth.STRATEGY_RACES.items():
        store = RaceStore(strategy_clean_root / race_id)
        assert store.race_id == race_id
        written = json.loads((store.root / "eligibility.json").read_text())["race"]
        assert written == (code or "ok")
        if code is not None:
            with pytest.raises(RaceNotEligible):
                store.table("laps", Cut(race_id=race_id, lap=3))


def test_monza_fixture_shape(strategy_clean_root):
    store = RaceStore(strategy_clean_root / "2024_monza")
    laps = store.table("laps", Cut(race_id="2024_monza", lap=store.total_laps))
    assert store.total_laps == 53 and set(laps.driver) == {"PIA", "LEC", "NOR"}
    pits = laps[laps.pit_in].groupby("driver").lap.apply(list).to_dict()
    assert pits == {"PIA": [19, 40], "LEC": [15, 36], "NOR": [22, 41]}
    assert not laps[laps.lap <= 14].pit_in.any()  # no stop before lap 14, as the plan's test says
    assert set(laps.compound) <= {"SOFT", "MEDIUM", "HARD"}


def test_small_and_toy_fixture_shapes(strategy_clean_root):
    small = RaceStore(strategy_clean_root / "2024_small_fixture")
    toy = RaceStore(strategy_clean_root / "2024_toy_rules")
    assert small.total_laps == 12 and toy.total_laps == 36
    laps = small.table("laps", Cut(race_id="2024_small_fixture", lap=12))
    assert laps[laps.pit_in].groupby("driver").lap.apply(list).to_dict() == {
        "AAA": [5],
        "BBB": [6],
        "CCC": [4],
    }


def test_three_seasons_root_gives_monza_its_circuit_history(strategy_three_seasons_root):
    from parc.data.history import circuit_history

    cfg = synth.RaceConfig(
        race_id="2024_monza",
        year=2024,
        round=9,
        event_name="Fixture Grand Prix 2024",
        circuit_key="fixture",
        event_format="conventional",
        sessions=[n for n, _ in synth.SESSION_PLANS["conventional"]],
        race_date=synth.STRATEGY_RACE_DATE,
    )
    hist = circuit_history(strategy_three_seasons_root, cfg)
    assert hist.race_ids == ["2022_monza", "2023_monza"]
    assert 22.0 < hist.median_pit_loss_s < 24.0


def test_the_plain_root_gives_monza_no_circuit_history(strategy_clean_root):
    from parc.data.history import circuit_history

    cfg = synth.RaceConfig(
        race_id="2024_monza",
        year=2024,
        round=9,
        event_name="Fixture Grand Prix 2024",
        circuit_key="fixture",
        event_format="conventional",
        sessions=[n for n, _ in synth.SESSION_PLANS["conventional"]],
        race_date=synth.STRATEGY_RACE_DATE,
    )
    assert circuit_history(strategy_clean_root, cfg).race_ids == []


@pytest.mark.parametrize("lap", [10, 38])
def test_scrambled_roots_change_only_the_future(scrambled_monza_root, strategy_clean_root, lap):
    root = scrambled_monza_root(lap)
    before = pd.read_parquet(strategy_clean_root / "2024_monza" / "laps.parquet")
    after = pd.read_parquet(root / "2024_monza" / "laps.parquet")
    t_cut = before.loc[before.lap == lap, "lap_end_s"].min()
    assert before[before.lap_end_s <= t_cut].equals(after[after.lap_end_s <= t_cut])
    assert not before[before.lap_end_s > t_cut].equals(after[after.lap_end_s > t_cut])

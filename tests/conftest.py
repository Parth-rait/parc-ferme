"""Shared fixtures for Track A. The generators live in tests/synth.py and never import the code
they check; only the fixtures at the bottom (features.parquet) reach for parc.features, and only
when it exists.

This file sits at the tests root, so Track B's `pytest tests/lab` imports it too, and the lab extra
has no pandas. Everything that needs pandas, synth or parc.data is therefore imported inside a
function, never at module level (tests/test_conftest_lazy.py proves it)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
# `import synth` works from any test module (importlib mode puts nothing on sys.path). The tests
# folder goes LAST: it holds packages named core, data, lab, runs and world, and a path entry at the
# front would let any of them hide a library or module of that name for the whole session
# (tests/test_conftest_lazy.py checks that nothing is shadowed).
if str(TESTS) not in sys.path:
    sys.path.append(str(TESTS))

CACHE = ROOT / "data" / "fastf1_cache"


def _synth():
    """tests/synth.py (needs pandas), imported on first use by a Track A fixture."""
    import synth

    return synth


def pytest_runtest_setup(item):
    if item.get_closest_marker("needs_cache") and not (CACHE / "2024").is_dir():
        pytest.skip("needs the FastF1 cache (data/fastf1_cache), a person-placed input (H2)")


# ---- configuration ------------------------------------------------------------------------


@pytest.fixture(scope="session")
def race_cfg():
    """race_cfg("2024_monza"): a RaceConfig from config/races, or a fixture one."""
    return _synth().race_cfg


@pytest.fixture(scope="session")
def monza_race_cfg():
    return _synth().race_cfg("2024_monza")


@pytest.fixture(scope="session")
def fixture_circuits():
    """Circuits for the synthetic races, in the shape of config/circuits.yaml's `circuits` mapping."""
    return _synth().FIXTURE_CIRCUITS


# ---- raw weekends -------------------------------------------------------------------------


@pytest.fixture
def synthetic_weekend():
    """The factory: synthetic_weekend(wet_race_laps=3, ...) -> RawWeekend."""
    return _synth().synthetic_weekend


@pytest.fixture
def synthetic_frames():
    """Frames for parc.data.ingest.to_raw, for the default conventional weekend."""
    return _synth().synthetic_frames(n_teams=3)


@pytest.fixture
def synthetic_race_cfg():
    return _synth().synthetic_race_config(n_teams=3)


@pytest.fixture
def frozen_fixture():
    """One lap of raw car data with a 5-sample frozen run at 250 km/h planted in it."""
    return _synth().frozen_car_data()


# ---- clean-table races --------------------------------------------------------------------


def _add_features(race):
    """Write features.parquet with the shared feature_view, once it exists, then re-hash."""
    from parc.core import Cut
    from parc.data.store import RaceStore

    try:
        from parc.features import feature_view
    except ImportError:
        return race
    store = RaceStore(race.root)
    feature_view(store, Cut(race_id=race.race_id, lap=race.total_laps)).to_parquet(
        race.root / "features.parquet", index=False
    )
    _synth().finalise_manifest(race.root, race.race_id)
    return race


@pytest.fixture(scope="session")
def synthetic_race(tmp_path_factory):
    """A conventional-weekend race, as clean tables (a SyntheticRace)."""
    return _add_features(_synth().synthetic_race(tmp_path_factory.mktemp("synthetic_race")))


@pytest.fixture(scope="session")
def synthetic_sprint_race(tmp_path_factory):
    """A sprint-weekend race (Sprint Qualifying format), as clean tables."""
    return _add_features(
        _synth().synthetic_race(
            tmp_path_factory.mktemp("synthetic_sprint_race"), event_format="sprint_qualifying"
        )
    )


@pytest.fixture
def synthetic_race_factory(tmp_path):
    """synthetic_race_factory(**opts) -> SyntheticRace, written under the test's tmp_path."""
    count = [0]

    def make(**opts):
        count[0] += 1
        return _synth().synthetic_race(tmp_path / f"race_{count[0]}", **opts)

    return make


@pytest.fixture
def scramble_after():
    return _synth().scramble_after


@pytest.fixture
def clean_root_three_seasons(tmp_path):
    """Same circuit and layout in 2022, 2023, 2024: folders 2022_monza, 2023_monza, 2024_monza."""
    return _synth().history_three_seasons(tmp_path / "clean_three")


@pytest.fixture
def clean_root_layout_change(tmp_path):
    """Same circuit, new layout in 2023: folders 2022_layout_fixture, 2023_layout_fixture."""
    return _synth().history_layout_change(tmp_path / "clean_layout")


# ---- strategy (Task A2) -------------------------------------------------------------------
# A strategy clean root holds several races side by side (the baseline reads other races as
# `store.root.parent / race_id`). Ids and driver codes are fixture names only; see tests/synth.py.


def _write_strategy_root(root, earlier: bool):
    synth = _synth()
    if earlier:
        synth.write_earlier_strategy_races(root)
    for race_id, (_, code) in synth.STRATEGY_RACES.items():
        if earlier and race_id != "2024_monza":
            continue
        race = synth.write_strategy_race(root, race_id)
        if code is None:
            _add_features(race)
    return root


@pytest.fixture(scope="session")
def strategy_clean_root(tmp_path_factory):
    """data/clean-shaped folder with 2024_monza (PIA, LEC, NOR; 53 laps), 2024_small_fixture (12
    laps), 2024_toy_rules (36 laps) and the refused 2024_wet_fixture, 2024_red_fixture and
    2024_thin_fixture (AAA, BBB, CCC)."""
    return _write_strategy_root(tmp_path_factory.mktemp("strategy_clean"), earlier=False)


@pytest.fixture(scope="session")
def strategy_three_seasons_root(tmp_path_factory):
    """2022_monza and 2023_monza (laps only, same circuit and layout) beside the full 2024_monza."""
    return _write_strategy_root(tmp_path_factory.mktemp("strategy_three"), earlier=True)


@pytest.fixture(scope="session")
def strategy_cfg():
    from parc.strategy.config import load_strategy_config

    return load_strategy_config()


@pytest.fixture
def make_backend(strategy_cfg):
    """make_backend(root, race_id="2024_monza", rule_config=None) -> BaselineBackend.

    `rule_config` is the injection hook for a RuleConfig (it applies to every race the backend
    reads); it is passed only when given, so None means the season default."""
    from parc.strategy.baseline import BaselineBackend

    from parc.data.store import RaceStore

    def make(root, race_id="2024_monza", rule_config=None):
        store = RaceStore(root / race_id)
        if rule_config is None:
            return BaselineBackend(store, strategy_cfg)
        return BaselineBackend(store, strategy_cfg, rule_config=rule_config)

    return make


@pytest.fixture
def baseline(make_backend, strategy_clean_root):
    """BaselineBackend over the strategy clean root, primary race 2024_monza."""
    return make_backend(strategy_clean_root)


@pytest.fixture
def baseline_three_seasons(make_backend, strategy_three_seasons_root):
    """As `baseline`, with 2022_monza and 2023_monza as earlier races at the same circuit."""
    return make_backend(strategy_three_seasons_root)


@pytest.fixture(scope="session")
def small_race():
    """Race id of the 12-lap, 3-car, one-stop-each race (AAA, BBB, CCC) in strategy_clean_root."""
    return "2024_small_fixture"


@pytest.fixture(scope="session")
def toy_race_with_rules():
    """Race id of the 36-lap race (AAA, BBB, CCC; two stops each) used with an injected
    RuleConfig of two mandatory stops and a 20-lap stint limit (tests/strategy/helpers.py)."""
    return "2024_toy_rules"


@pytest.fixture(scope="session")
def scrambled_monza_root(tmp_path_factory, strategy_clean_root):
    """scrambled_monza_root(lap) -> a clean root whose 2024_monza has every row after the cut
    moment of `lap` permuted (tests/synth.scramble_after). Roots are built once per lap. A scramble
    that changed nothing would make a leak test vacuous, so it raises instead."""
    synth = _synth()
    made: dict[int, object] = {}

    def at(lap: int):
        if lap not in made:
            import pandas as pd

            root = tmp_path_factory.mktemp(f"scrambled_{lap}")
            synth.scramble_after(strategy_clean_root / "2024_monza", lap, root / "2024_monza", 11)
            before = pd.read_parquet(strategy_clean_root / "2024_monza" / "laps.parquet")
            after = pd.read_parquet(root / "2024_monza" / "laps.parquet")
            t_cut = float(before.loc[before["lap"] == lap, "lap_end_s"].min())
            assert not before[before.lap_end_s > t_cut].equals(after[after.lap_end_s > t_cut]), (
                f"scrambling after lap {lap} changed no row after the cut"
            )
            assert before[before.lap_end_s <= t_cut].equals(after[after.lap_end_s <= t_cut])
            made[lap] = root
        return made[lap]

    return at


@pytest.fixture
def scrambled_backend_at(make_backend, scrambled_monza_root):
    """scrambled_backend_at(lap) -> BaselineBackend over 2024_monza scrambled after `lap`."""
    return lambda lap: make_backend(scrambled_monza_root(lap))


@pytest.fixture
def scrambled_backend(scrambled_backend_at):
    """2024_monza scrambled after lap 38 (the plan's leak test)."""
    return scrambled_backend_at(38)


@pytest.fixture
def broken_backend(make_backend, strategy_clean_root, monkeypatch):
    """A BaselineBackend whose simulator raises: every public function of parc.strategy.sim is
    replaced (there and in parc.strategy.baseline, where it may have been imported by name)."""
    import inspect

    from parc.strategy import baseline, sim

    def boom(*args, **kwargs):
        raise RuntimeError("the simulator is broken on purpose")

    for name, fn in list(vars(sim).items()):
        if name.startswith("_") or not inspect.isfunction(fn) or fn.__module__ != sim.__name__:
            continue
        monkeypatch.setattr(sim, name, boom)
        if getattr(baseline, name, None) is fn:
            monkeypatch.setattr(baseline, name, boom)
    return make_backend(strategy_clean_root)


@pytest.fixture
def real_monza_backend(strategy_cfg):
    """BaselineBackend over the real clean 2024_monza table; skipped without it (needs_cache)."""
    root = ROOT / "data" / "clean" / "2024_monza"
    if not (root / "manifest.json").is_file():
        pytest.skip("needs the clean 2024_monza table (data/clean), built by `make data`")
    from parc.strategy.baseline import BaselineBackend

    from parc.data.store import RaceStore

    return BaselineBackend(RaceStore(root), strategy_cfg)

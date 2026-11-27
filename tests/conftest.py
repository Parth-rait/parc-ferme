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

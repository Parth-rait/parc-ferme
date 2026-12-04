"""Circuit layout resolution by season."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from parc.data.models import CircuitLengthMissing, RaceConfig
from parc.data.sessions import UnknownCircuit, circuit_for, load_circuits

CONFIG = Path(__file__).resolve().parents[2] / "config"


def _race(year: int, key: str) -> RaceConfig:
    return RaceConfig(
        race_id=f"{year}_{key}",
        year=year,
        round=1,
        event_name="x",
        circuit_key=key,
        event_format="conventional",
        sessions=["Practice 1", "Practice 2", "Practice 3", "Qualifying", "Race"],
        race_date=date(year, 6, 1),
    )


@pytest.fixture
def circuits():
    return {
        "fixture": {
            "name": "Fixture Ring",
            "layouts": [
                {"from": 2022, "to": 2022, "official_length_m": 4000},
                {
                    "from": 2023,
                    "to": None,
                    "official_length_m": 3900,
                    "sector_bounds_m": [1300, 2600],
                    "zones": [{"name": "T1", "start_m": 0, "end_m": 90}],
                },
            ],
        },
        "unmeasured": {
            "name": "Not Entered",
            "layouts": [{"from": 2022, "to": None, "official_length_m": None}],
        },
        "late": {
            "name": "Late",
            "layouts": [{"from": 2024, "to": None, "official_length_m": 5000}],
        },
    }


def test_layout_is_chosen_by_season(circuits):
    old, new = (
        circuit_for(_race(2022, "fixture"), circuits),
        circuit_for(_race(2024, "fixture"), circuits),
    )
    assert (old.official_length_m, new.official_length_m) == (4000.0, 3900.0)
    assert old.layout_id == "fixture@2022" and new.layout_id == "fixture@2023"
    assert new.sector_bounds_m == [1300, 2600] and new.zones[0]["name"] == "T1"
    assert old.sector_bounds_m is None


def test_a_missing_length_stops_the_race(circuits):
    with pytest.raises(CircuitLengthMissing, match="unmeasured@2022"):
        circuit_for(_race(2023, "unmeasured"), circuits)


def test_unknown_circuit_or_season_is_a_clear_error(circuits):
    with pytest.raises(UnknownCircuit, match="nowhere"):
        circuit_for(_race(2023, "nowhere"), circuits)
    with pytest.raises(UnknownCircuit, match="2022"):
        circuit_for(_race(2022, "late"), circuits)


def test_committed_circuits_change_layout_where_the_plan_says():
    circuits = load_circuits(CONFIG / "circuits.yaml")
    old, new = (
        circuit_for(_race(2022, "barcelona"), circuits),
        circuit_for(_race(2023, "barcelona"), circuits),
    )
    assert old.layout_id != new.layout_id and old.official_length_m != new.official_length_m
    assert circuit_for(_race(2024, "barcelona"), circuits).layout_id == new.layout_id
    bay = [circuit_for(_race(y, "marina_bay"), circuits).layout_id for y in (2022, 2023, 2024)]
    assert bay[0] != bay[1] and bay[1] == bay[2]

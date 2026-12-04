"""EXPERIMENTAL telemetry plug points: replay source, mapper, and the LiveRaceState schema (no networking)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parc.learn.agents import ReinforceAgent
from parc.learn.env_pit import PitParams
from parc.learn.telemetry_plug import LiveRaceState, ReplayTelemetrySource, SimulationMapper

FIX = Path(__file__).parent / "fixtures" / "replay"
SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "live_race_state.schema.json"


def test_replay_source_yields_the_winners_laps_in_order_then_stops():
    src = ReplayTelemetrySource(FIX / "race.json", FIX / "laps.json")
    states = []
    while (s := src.snapshot()) is not None:
        states.append(s)
    assert src.driver == "HDJ"
    assert [s.lap for s in states] == list(range(1, len(states) + 1))
    assert states[0].tyre_age == 0
    assert all(s.compound in {"S", "M", "H"} for s in states)
    assert all(s.source == "replay" and s.total_laps == 58 for s in states)
    assert src.snapshot() is None
    src.reset()
    assert src.snapshot().lap == 1


def test_mapper_returns_policy_and_oracle_suggestions_with_caveat():
    p = PitParams()
    agent = ReinforceAgent(p, seed=0)  # untrained: the mapper contract is what is tested here
    mapper = SimulationMapper(agent)
    src = ReplayTelemetrySource(FIX / "race.json", FIX / "laps.json")
    live = [src.snapshot() for _ in range(20)][-1]
    sug = mapper.suggest(live)
    assert sug.policy_label in {"stay out", "pit to S", "pit to M", "pit to H"}
    assert sug.oracle_label in {"stay out", "pit to S", "pit to M", "pit to H"}
    assert 1 <= sug.env_lap <= p.laps
    assert "EXPERIMENTAL" in sug.caveat and "not the World" in sug.caveat


def test_mapper_env_obs_is_legal_and_counts_compound_changes():
    mapper = SimulationMapper(ReinforceAgent(PitParams(), seed=0))
    live_a = LiveRaceState(lap=1, total_laps=58, tyre_age=0, compound="M", sc=False)
    live_b = LiveRaceState(lap=30, total_laps=58, tyre_age=0, compound="H", sc=True)
    mapper.to_env_obs(live_a)
    obs = mapper.to_env_obs(live_b)
    assert obs["stops"] == 1 and obs["rule_met"] is True and obs["sc"] is True
    assert obs["legal_actions"][0] == 0


def test_schema_file_is_valid_and_accepts_a_sample():
    schema = json.loads(SCHEMA.read_text())
    assert schema["required"] == ["lap", "tyre_age", "compound", "sc"]
    jsonschema = pytest.importorskip("jsonschema")
    sample = {"lap": 3, "total_laps": 58, "tyre_age": 2, "compound": "M", "sc": False, "energy_mj": 1.5}
    jsonschema.validate(sample, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"lap": 3, "tyre_age": 2, "compound": "X", "sc": False}, schema)

"""Session roles come from the event format and position; race configs are written offline."""

from __future__ import annotations

import pandas as pd
import pytest
import yaml

from parc.data.models import UnknownFormat
from parc.data.sessions import (
    UnknownCircuit,
    load_circuit_aliases,
    load_race_configs,
    session_roles,
    write_race_config,
)

CONVENTIONAL = ["Practice 1", "Practice 2", "Practice 3", "Qualifying", "Race"]


def test_session_roles_come_from_the_format():
    roles = session_roles(
        "sprint_qualifying",
        ["Practice 1", "Sprint Qualifying", "Sprint", "Qualifying", "Race"],
    )
    assert list(roles.values()) == ["practice", "sprint_qualifying", "sprint", "qualifying", "race"]
    sprint = session_roles("sprint", ["Practice 1", "Qualifying", "Practice 2", "Sprint", "Race"])
    assert sprint["Qualifying"] == "qualifying"
    assert sprint["Practice 2"] == "practice" and sprint["Sprint"] == "sprint"
    with pytest.raises(UnknownFormat):
        session_roles("testing", ["Day 1"])


def test_conventional_and_shootout_weekends():
    roles = session_roles("conventional", CONVENTIONAL)
    assert list(roles.values()) == ["practice"] * 3 + ["qualifying", "race"]
    shootout = session_roles(
        "sprint_shootout",
        ["Practice 1", "Qualifying", "Sprint Shootout", "Sprint", "Race"],
    )
    assert shootout["Sprint Shootout"] == "sprint_qualifying"
    assert shootout["Qualifying"] == "qualifying" and shootout["Sprint"] == "sprint"


def test_role_follows_position():
    # The same name sits at different positions in different formats, and the position decides.
    assert (
        session_roles("sprint", ["Practice 1", "Qualifying", "Practice 2", "Sprint", "Race"])[
            "Practice 2"
        ]
        == "practice"
    )
    shootout = session_roles(
        "sprint_shootout", ["Practice 1", "Qualifying", "Sprint Shootout", "Sprint", "Race"]
    )
    assert list(shootout.values()) == [
        "practice",
        "qualifying",
        "sprint_qualifying",
        "sprint",
        "race",
    ]


def test_a_session_list_that_does_not_fit_the_format_is_refused():
    with pytest.raises(UnknownFormat):
        session_roles("conventional", ["Practice 1", "Race"])
    with pytest.raises(UnknownFormat):
        session_roles("sprint_qualifying", CONVENTIONAL)


def _schedule(rows):
    cols = ["RoundNumber", "Location", "EventName", "EventFormat", "EventDate"]
    cols += [f"Session{i}" for i in range(1, 6)]
    return pd.DataFrame(rows, columns=cols)


ALIASES = {"Sakhir": "bahrain", "Imola": "imola", "Montréal": "montreal"}


def _row(rnd, loc, name, fmt, date, sessions):
    return [rnd, loc, name, fmt, pd.Timestamp(date), *sessions]


def test_write_race_config_round_trip(tmp_path):
    schedule = _schedule(
        [
            _row(
                0,
                "Sakhir",
                "Pre-Season Testing",
                "testing",
                "2024-02-23",
                ["Practice 1"] + [""] * 4,
            ),
            _row(1, "Sakhir", "Bahrain Grand Prix", "conventional", "2024-03-02", CONVENTIONAL),
            _row(
                2,
                "Imola",
                "Emilia Romagna Grand Prix",
                "sprint",
                "2024-05-19",
                ["Practice 1", "Qualifying", "Practice 2", "Sprint", "Race"],
            ),
        ]
    )
    out = tmp_path / "races" / "2024.yaml"
    write_race_config(schedule, 2024, out, aliases=ALIASES)
    races = load_race_configs(out.parent)
    assert list(races) == ["2024_bahrain", "2024_imola"]  # testing is never written
    bahrain = races["2024_bahrain"]
    assert (bahrain.round, bahrain.year, bahrain.circuit_key) == (1, 2024, "bahrain")
    assert bahrain.event_format == "conventional" and bahrain.sessions == CONVENTIONAL
    assert str(bahrain.race_date) == "2024-03-02"
    assert races["2024_imola"].sessions[3] == "Sprint"


def test_unknown_location_is_reported_not_guessed(tmp_path):
    schedule = _schedule(
        [
            _row(1, "Sakhir", "Bahrain Grand Prix", "conventional", "2024-03-02", CONVENTIONAL),
            _row(2, "Nowhere", "Made Up Grand Prix", "conventional", "2024-03-09", CONVENTIONAL),
        ]
    )
    with pytest.raises(UnknownCircuit, match="Nowhere"):
        write_race_config(schedule, 2024, tmp_path / "2024.yaml", aliases=ALIASES)
    assert not (tmp_path / "2024.yaml").exists()


def test_write_defaults_to_the_alias_file_beside_the_races_folder(tmp_path):
    (tmp_path / "circuit_aliases.yaml").write_text(
        yaml.safe_dump({"locations": ALIASES}, allow_unicode=True), encoding="utf-8"
    )
    assert load_circuit_aliases(tmp_path / "circuit_aliases.yaml")["Montréal"] == "montreal"
    schedule = _schedule(
        [_row(9, "Montréal", "Canadian Grand Prix", "conventional", "2024-06-09", CONVENTIONAL)]
    )
    write_race_config(schedule, 2024, tmp_path / "races" / "2024.yaml")
    assert list(load_race_configs(tmp_path)) == ["2024_montreal"]


def test_duplicate_race_ids_are_refused(tmp_path):
    (tmp_path / "races").mkdir()
    entry = {
        "race_id": "2024_bahrain",
        "year": 2024,
        "round": 1,
        "event_name": "x",
        "circuit_key": "bahrain",
        "event_format": "conventional",
        "sessions": CONVENTIONAL,
        "race_date": "2024-03-02",
    }
    for name in ("a.yaml", "b.yaml"):
        (tmp_path / "races" / name).write_text(yaml.safe_dump({"races": [entry]}), encoding="utf-8")
    with pytest.raises(ValueError, match="2024_bahrain"):
        load_race_configs(tmp_path / "races")


def test_committed_race_configs_cover_the_cached_seasons():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "config"
    races = load_race_configs(root / "races")
    for year, n in ((2022, 22), (2023, 22), (2024, 24)):
        assert sum(r.year == year for r in races.values()) == n
    assert races["2024_monza"].sessions == CONVENTIONAL
    assert races["2024_miami"].event_format == "sprint_qualifying"
    assert races["2023_baku"].event_format == "sprint_shootout"
    assert races["2022_imola"].event_format == "sprint"
    circuits = yaml.safe_load((root / "circuits.yaml").read_text(encoding="utf-8"))["circuits"]
    assert {r.circuit_key for r in races.values()} <= set(circuits)

"""`get_rules(season, event=<race id>)` for a configured race that has no event notes (D71).

A race id is `<year>_<circuit_key>` (config/races); an event id is `<year>_<FastF1 location slug>`
(race_starts.yaml, event rule files). They differ for 2023_spa (event 2023_spa_francorchamps), so
a race id is matched to its event by the race date, never guessed: no start known means an
UNAVAILABLE error that names the command to run. No network and no model."""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
import yaml

from parc.data.sessions import load_race_configs
from parc.mcp import tools
from parc.mcp.errors import ToolFailure
from parc.mcp.server import ServerConfig, Service

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))  # mcp_fakes, beside this file
MID = datetime(2023, 4, 1, 14, 0, tzinfo=UTC)


def _races(tmp_path: Path) -> Path:
    d = tmp_path / "races"
    d.mkdir()
    entries = [
        # circuit_key differs from the event slug; the race date is the start's date
        ("2023_mid_circuit", date(2023, 4, 1)),
        ("2023_lonely", date(2023, 9, 10)),  # no start recorded for that date
    ]
    body = [
        {
            "race_id": rid,
            "year": 2023,
            "round": i + 1,
            "event_name": "Test Grand Prix",
            "circuit_key": rid[5:],
            "event_format": "conventional",
            "sessions": ["Race"],
            "race_date": when,
        }
        for i, (rid, when) in enumerate(entries)
    ]
    (d / "2023.yaml").write_text(yaml.safe_dump({"races": body}), encoding="utf-8")
    return d


@pytest.fixture
def service(tmp_path):
    cfg = ServerConfig(
        data_root=tmp_path,
        races_dir=_races(tmp_path),
        index_factory=_index,
        llm_factory=_llm,
    )
    return Service(cfg)


def _index():
    import mcp_fakes

    return mcp_fakes.make_index()


def _llm():
    import mcp_fakes

    return mcp_fakes.make_llm()


Q = "How many different compounds must be used"


def test_a_race_without_event_notes_answers_from_the_season_rules_at_its_start(service):
    a = tools.get_rules(service, Q, 2023, "2023_mid_circuit")
    assert a["status"] == "ok", a
    assert a["as_of"].startswith("2023-04-01T14:00:00")  # the start of its event, not season end
    assert a["citations"][0]["issue"] == 2  # as in force on that date, same as event 2023_mid


def test_an_event_in_the_index_still_works_unchanged(service):
    a = tools.get_rules(service, Q, 2023, "2023_mid")
    assert a["status"] == "ok" and a["citations"][0]["issue"] == 2


def test_a_configured_race_with_no_known_start_is_unavailable_never_a_guessed_date(service):
    with pytest.raises(ToolFailure) as exc:
        tools.get_rules(service, Q, 2023, "2023_lonely")
    err = exc.value.error
    assert err.code == "UNAVAILABLE"
    assert err.message == "The race start date is not recorded."
    assert "scripts/make_race_starts.py" in err.hint


def test_an_event_that_is_no_configured_race_stays_invalid(service):
    with pytest.raises(ToolFailure) as exc:
        tools.get_rules(service, Q, 2023, "2023_unknown")
    assert exc.value.error.code == "INVALID_ARGUMENT"


def test_the_matching_never_picks_between_two_events_a_day_apart():
    starts = {
        "2023_a": datetime(2023, 5, 6, 13, 0, tzinfo=UTC),
        "2023_b": datetime(2023, 5, 8, 13, 0, tzinfo=UTC),
    }
    assert tools.match_event_start(date(2023, 5, 7), starts) is None  # both a day away
    assert tools.match_event_start(date(2023, 5, 6), starts) == "2023_a"
    assert tools.match_event_start(date(2023, 5, 9), starts) == "2023_b"  # one within a day


def test_a_race_that_starts_late_in_the_evening_local_time_matches(service):
    # 22:00 at -08:00 is 06:00 UTC the next day: the config race date is the local date
    starts = {"2024_las_vegas": datetime(2024, 11, 17, 6, 0, tzinfo=UTC)}
    assert tools.match_event_start(date(2024, 11, 16), starts) == "2024_las_vegas"


def test_every_configured_race_of_2022_to_2024_has_exactly_one_recorded_start():
    """The real tables: 2023_spa is the race that failed before (event 2023_spa_francorchamps)."""
    doc = yaml.safe_load((ROOT / "config" / "events" / "race_starts.yaml").read_text("utf-8"))
    starts = {k: datetime.fromisoformat(v) for k, v in doc["starts"].items() if "_" in str(k)}
    races = load_race_configs(ROOT / "config" / "races")
    missing = []
    for rid, race in races.items():
        if race.year not in (2022, 2023, 2024) or race.race_date is None:
            continue
        season = {k: v for k, v in starts.items() if k.startswith(f"{race.year}_")}
        if tools.match_event_start(race.race_date, season) is None:
            missing.append(rid)
    assert missing == []
    spa = {k: v for k, v in starts.items() if k.startswith("2023_")}
    assert tools.match_event_start(races["2023_spa"].race_date, spa) == "2023_spa_francorchamps"

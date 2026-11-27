"""circuit_history: earlier eligible races at the same circuit, layout and era, never a later one."""

from __future__ import annotations

import json
from datetime import date

import pandas as pd
import pytest

import synth
from parc.data.history import circuit_history
from parc.data.models import RaceConfig


def _race(race_id: str, year: int, circuit_key: str, race_date: date | None) -> RaceConfig:
    return RaceConfig(
        race_id=race_id,
        year=year,
        round=1,
        event_name=race_id,
        circuit_key=circuit_key,
        event_format="conventional",
        sessions=[n for n, _ in synth.SESSION_PLANS["conventional"]],
        race_date=race_date,
    )


def _write_race(root, race_id, race_date, layout_id, circuit_key="monza", eligible="ok"):
    sub = root / race_id
    sub.mkdir(parents=True)
    rows = []
    for d, drv in enumerate(("D01", "D02")):
        for lap in range(1, 6):
            pit = lap == 2 + d
            rows.append(
                {
                    "driver": drv,
                    "lap": lap,
                    "pit_in": pit,
                    "pit_lane_s": 21.0 + d if pit else None,
                    "track_status": "4" if lap == 3 else "1",
                }
            )
    pd.DataFrame(rows).to_parquet(sub / "laps.parquet", index=False)
    (sub / "eligibility.json").write_text(
        json.dumps({"race": eligible, "reasons": [], "sessions": {}, "session_reasons": {}}),
        encoding="utf-8",
    )
    (sub / "meta.json").write_text(
        json.dumps(
            {
                "race_id": race_id,
                "race_date": race_date.isoformat(),
                "circuit_key": circuit_key,
                "layout_id": layout_id,
            }
        ),
        encoding="utf-8",
    )
    return sub


def test_history_never_reads_a_later_race(
    clean_root_three_seasons,
):  # same circuit in 2022, 2023 and 2024
    h = circuit_history(clean_root_three_seasons, synth.race_cfg("2023_monza"))
    assert h.race_ids == ["2022_monza"]


def test_history_stops_at_a_layout_change(
    clean_root_layout_change,
):  # same circuit, new layout in 2023
    assert (
        circuit_history(clean_root_layout_change, synth.race_cfg("2023_layout_fixture")).race_ids
        == []
    )


def test_history_pools_earlier_races_in_date_order_and_never_the_race_itself(
    clean_root_three_seasons,
):
    h = circuit_history(clean_root_three_seasons, synth.race_cfg("2024_monza"))
    assert h.race_ids == ["2022_monza", "2023_monza"]
    assert "2024_monza" not in h.neutralisation_counts
    assert len(h.pit_lane_losses) == 4 * 2  # two earlier races, four pit stops each
    assert h.median_pit_loss_s is not None


def test_history_neutralisation_counts_are_laps_not_rows(clean_root_three_seasons):
    h = circuit_history(clean_root_three_seasons, synth.race_cfg("2024_monza"))
    # the fixture neutralises laps 6 and 7 in 2022 and nothing in 2023; each lap has one row per driver
    assert h.neutralisation_counts == {"2022_monza": 2, "2023_monza": 0}


def test_history_excludes_an_ineligible_earlier_race(clean_root_three_seasons):
    (clean_root_three_seasons / "2022_monza" / "eligibility.json").write_text(
        json.dumps({"race": "UNSUPPORTED_RACE_CONDITION", "reasons": []}), encoding="utf-8"
    )
    h = circuit_history(clean_root_three_seasons, synth.race_cfg("2024_monza"))
    assert h.race_ids == ["2023_monza"]


def test_history_never_pools_a_2026_race_into_a_2025_race(tmp_path):
    root = tmp_path / "clean"
    # Same circuit and layout_id on purpose, so only the era rule can separate them. Real calendars
    # never put a 2026 race before a 2025 one, so the 2026 race carries an artificial early date to
    # show that the era rule alone excludes it.
    _write_race(root, "2026_monza", date(2025, 8, 1), "monza@2022")
    _write_race(root, "2024_monza", date(2024, 9, 1), "monza@2022")
    _write_race(root, "2025_monza", date(2025, 9, 7), "monza@2022")  # the race being modelled
    h = circuit_history(root, _race("2025_monza", 2025, "monza", date(2025, 9, 7)))
    assert h.race_ids == ["2024_monza"]


def test_history_needs_the_race_date(clean_root_three_seasons):
    with pytest.raises(ValueError):
        circuit_history(clean_root_three_seasons, _race("2024_monza", 2024, "monza", None))

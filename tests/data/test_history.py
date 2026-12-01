"""circuit_history: earlier eligible races at the same circuit, layout and era, never a later one."""

from __future__ import annotations

import json
from datetime import date

import pandas as pd
import pytest

import synth
from parc.data.history import circuit_history, green_stop_losses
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


# ---- green stop losses (D64) ---------------------------------------------------------------


def _stint_laps(times: dict[int, float], pits: tuple[int, ...] = (), status=None, driver="D01"):
    status = status or {}
    return pd.DataFrame(
        [
            {
                "driver": driver,
                "lap": lap,
                "lap_time_s": t,
                "pit_in": lap in pits,
                "pit_out": lap - 1 in pits,
                "track_status": status.get(lap, "1"),
            }
            for lap, t in times.items()
        ]
    )


def _all_clean(laps):
    return pd.Series(True, index=laps.index)


def test_a_green_stop_loss_is_in_plus_out_minus_twice_the_reference():
    times = {lap: 90.0 for lap in range(1, 21)}
    times[10], times[11] = 90.0 + 4.0, 90.0 + 18.0  # a known loss of 22 s
    laps = _stint_laps(times, pits=(10,))
    assert green_stop_losses(laps, _all_clean(laps)) == pytest.approx([22.0])


def test_the_reference_is_the_window_then_the_driver_then_the_field():
    # in-lap 20, out-lap 21; the window is laps 15 to 26. One-sided on purpose: inside it, 89 s
    # before the stop and 91 s after (median 90); outside it, fast before (80 s) and slow after
    # (100 s). A window that looks only after the stop, is stretched or shifted, or is one lap
    # short on either side gives another median.
    times = {lap: 80.0 for lap in range(1, 15)}
    times.update({lap: 89.0 for lap in range(15, 20)})
    times.update({lap: 91.0 for lap in range(22, 27)})
    times.update({lap: 100.0 for lap in range(27, 31)})
    times[20], times[21] = 94.0, 108.0
    laps = _stint_laps(times, pits=(20,))
    assert green_stop_losses(laps, _all_clean(laps), window_laps=5) == pytest.approx([22.0])
    # no clean lap in the window: the driver's whole median (laps 2 to 14 at 80 s, 27 to 30 at 100)
    near = laps.lap.between(15, 26) & ~laps.lap.isin([20, 21])
    clean = ~near
    assert green_stop_losses(laps, clean, window_laps=5) == pytest.approx([94 + 108 - 160.0])
    # no clean lap for the driver: the field's median (a second car at 91 s)
    other = _stint_laps({lap: 91.0 for lap in range(1, 31)}, driver="D02")
    both = pd.concat([laps, other], ignore_index=True)
    mask = pd.Series(both.driver == "D02", index=both.index)
    assert green_stop_losses(both, mask) == pytest.approx([94 + 108 - 182.0])
    # no reference anywhere: the stop is skipped
    assert green_stop_losses(laps, pd.Series(False, index=laps.index)) == []


def test_a_neutralised_or_unfinished_stop_is_skipped():
    times = {lap: 90.0 for lap in range(1, 21)}
    under_sc = _stint_laps(times, pits=(10,), status={11: "4"})
    assert green_stop_losses(under_sc, _all_clean(under_sc)) == []
    under_vsc = _stint_laps(times, pits=(10,), status={10: "6"})
    assert green_stop_losses(under_vsc, _all_clean(under_vsc)) == []
    no_out_lap = _stint_laps({lap: 90.0 for lap in range(1, 11)}, pits=(10,))
    assert green_stop_losses(no_out_lap, _all_clean(no_out_lap)) == []
    lap_one = _stint_laps(times, pits=(1,))
    assert green_stop_losses(lap_one, _all_clean(lap_one)) == []


def test_history_stop_losses_use_the_same_definition_on_green_stops(clean_root_three_seasons):
    h = circuit_history(clean_root_three_seasons, synth.race_cfg("2024_monza"))
    truth = []
    for rid in ("2022_monza", "2023_monza"):
        laps = pd.read_parquet(clean_root_three_seasons / rid / "laps.parquet").set_index(
            ["driver", "lap"]
        )
        for (d, n), r in laps[laps.pit_in].iterrows():
            if "4" in r.track_status or "4" in laps.loc[(d, n + 1), "track_status"]:
                continue  # 2022's safety car (laps 6 and 7) touches D02, D03 and D04's stops
            truth.append(r.pit_lane_s + synth.IN_LAP_EXTRA_S + synth.OUT_LAP_EXTRA_S)
    assert len(truth) == 5 and len(h.pit_stop_losses) == 5
    assert h.pit_stop_losses == pytest.approx(truth, abs=0.3)


def test_history_without_lap_times_gives_no_stop_loss(tmp_path):
    root = tmp_path / "clean"
    _write_race(root, "2023_monza", date(2023, 9, 3), "monza@2022")
    _write_race(root, "2024_monza", date(2024, 9, 1), "monza@2022")
    h = circuit_history(root, _race("2024_monza", 2024, "monza", date(2024, 9, 1)))
    assert h.race_ids == ["2023_monza"] and h.pit_lane_losses and h.pit_stop_losses == []

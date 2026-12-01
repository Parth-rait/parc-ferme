"""Race starts come from the offline FastF1 cache's session_info, on a tiny synthetic cache."""

from __future__ import annotations

import hashlib
import pickle
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from parc.data.schedule import DEFAULT_FREEZE, ScheduleError, event_slug, race_starts


def _write(root: Path, year: int, folder: str, session: str, info: dict) -> None:
    d = root / str(year) / folder / session
    d.mkdir(parents=True)
    with open(d / "session_info.ff1pkl", "wb") as fh:
        pickle.dump({"version": 15, "data": info}, fh)


def _info(location: str, start: datetime, offset: timedelta, kind: str = "Race") -> dict:
    return {
        "Meeting": {"Location": location},
        "Name": kind,
        "Type": kind,
        "StartDate": start,
        "GmtOffset": offset,
    }


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    root = tmp_path / "cache"
    _write(
        root,
        2024,
        "2024-09-01_Italian_Grand_Prix",
        "2024-09-01_Race",
        _info("Monza", datetime(2024, 9, 1, 15), timedelta(hours=2)),
    )
    # a sprint and a qualifying session in the same weekend must be ignored
    _write(
        root,
        2024,
        "2024-09-01_Italian_Grand_Prix",
        "2024-08-31_Qualifying",
        _info("Monza", datetime(2024, 8, 31, 15), timedelta(hours=2), "Qualifying"),
    )
    _write(
        root,
        2024,
        "2024-05-05_Miami_Grand_Prix",
        "2024-05-05_Race",
        _info("Miami", datetime(2024, 5, 5, 16), timedelta(hours=-4)),
    )
    _write(
        root,
        2024,
        "2024-06-09_Canadian_Grand_Prix",
        "2024-06-09_Race",
        _info("Montr�al", datetime(2024, 6, 9, 14), timedelta(hours=-4)),
    )
    _write(
        root,
        2024,
        "2024-12-01_Qatar_Grand_Prix",
        "2024-12-01_Race",
        _info("Lusail", datetime(2024, 12, 1, 19), timedelta(hours=3)),
    )
    _write(
        root,
        2025,
        "2025-05-25_Monaco_Grand_Prix",
        "2025-05-25_Race",
        _info("Monaco", datetime(2025, 5, 25, 15), timedelta(hours=2)),
    )
    return root


@pytest.fixture
def overrides(tmp_path: Path) -> Path:
    path = tmp_path / "event_slugs.yaml"
    path.write_text("slugs:\n  lusail: qatar\n  montral: montreal\n", encoding="utf-8")
    return path


def test_slug_is_lowercase_location_with_overrides(overrides: Path):
    assert event_slug("Mexico City", overrides_path=overrides) == "mexico_city"
    assert event_slug("Spa-Francorchamps", overrides_path=overrides) == "spa_francorchamps"
    assert event_slug("Lusail", overrides_path=overrides) == "qatar"
    assert event_slug("Montr�al", overrides_path=overrides) == "montreal"
    assert event_slug("Montréal", overrides_path=overrides) == "montreal"


def test_race_starts_keep_the_circuit_offset(cache: Path, overrides: Path):
    starts = race_starts(2024, cache, overrides_path=overrides)
    assert set(starts) == {"2024_monza", "2024_miami", "2024_montreal", "2024_qatar"}
    monza = starts["2024_monza"]
    assert monza == datetime(2024, 9, 1, 13, tzinfo=UTC)
    assert monza.utcoffset() == timedelta(hours=2)
    assert monza.isoformat() == "2024-09-01T15:00:00+02:00"
    assert starts["2024_miami"].isoformat() == "2024-05-05T16:00:00-04:00"
    assert starts["2024_qatar"].tzinfo == timezone(timedelta(hours=3))
    assert all(v.tzinfo is not None for v in starts.values())


def test_holdout_season_is_refused_without_a_freeze(cache: Path, overrides: Path, tmp_path: Path):
    with pytest.raises(ScheduleError, match="holdout"):
        race_starts(2025, cache, overrides_path=overrides, freeze_path=tmp_path / "FREEZE.md")


def test_holdout_season_opens_after_the_freeze(cache: Path, overrides: Path, tmp_path: Path):
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("frozen", encoding="utf-8")
    starts = race_starts(2025, cache, overrides_path=overrides, freeze_path=freeze)
    assert starts["2025_monaco"].isoformat() == "2025-05-25T15:00:00+02:00"


def test_missing_season_folder_raises(tmp_path: Path, overrides: Path):
    with pytest.raises(ScheduleError, match="no cached"):
        race_starts(2023, tmp_path, overrides_path=overrides)


def test_default_freeze_path_is_absolute_in_the_repo():
    assert DEFAULT_FREEZE.is_absolute()
    assert DEFAULT_FREEZE.parts[-2:] == ("docs", "FREEZE.md")


def test_freeze_with_a_matching_gate_hash_opens_the_holdout(cache, overrides, tmp_path):
    (tmp_path / "config").mkdir()
    gate = tmp_path / "config" / "gate.yaml"
    gate.write_text("a: 1\n", encoding="utf-8")
    digest = hashlib.sha256(gate.read_bytes()).hexdigest()
    (tmp_path / "docs").mkdir()
    freeze = tmp_path / "docs" / "FREEZE.md"
    freeze.write_text(f"commit abc\ngate.yaml sha256: {digest}\n", encoding="utf-8")
    assert "2025_monaco" in race_starts(2025, cache, overrides_path=overrides, freeze_path=freeze)
    gate.write_text("a: 2\n", encoding="utf-8")  # the gate changed after the freeze
    with pytest.raises(ScheduleError, match="gate.yaml"):
        race_starts(2025, cache, overrides_path=overrides, freeze_path=freeze)

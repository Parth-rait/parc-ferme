"""Tests for parc.data.quality. Counts files are written here by hand: the synthetic clean tables
carry no raw-quality information (frozen is always False, dropped samples are simply absent)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc.data.quality import (
    QualityParams,
    load_quality_params,
    quality_report,
)

ROOT = Path(__file__).resolve().parents[2]


def _stage(race, tmp_path):
    """quality_report wants <clean_root>/<race_id>/: copy the race's tables there."""
    out = tmp_path / "clean_root"
    shutil.rmtree(out / race.race_id, ignore_errors=True)
    shutil.copytree(race.root, out / race.race_id)
    return out


def _counts(race, *, frozen_laps=(), frozen_n=0, gap_laps=(), gap_n=0, closure=0.0):
    cd = pd.read_parquet(race.root / "car_data_clean.parquet")
    c = cd.groupby(["driver", "lap"]).size().rename("n_samples_raw").reset_index()
    c["n_throttle_104"] = 0
    c["n_frozen"] = np.where(c.lap.isin(frozen_laps), frozen_n, 0)
    c["n_gap"] = np.where(c.lap.isin(gap_laps), gap_n, 0)
    c["closure_error_pct"] = closure
    c.to_parquet(race.root / "quality_counts.parquet", index=False)
    return c


def test_plan_shape_without_counts_file(synthetic_race, tmp_path):
    q = quality_report(_stage(synthetic_race, tmp_path), [synthetic_race.race_id])
    m = q.metrics
    need = {
        "race_id",
        "session",
        "team",
        "throttle_104_pct",
        "frozen_span_pct",
        "gap_gt_1s_pct",
        "closure_error_pct",
        "misaligned_laps",
        "repaired_stints",
        "alert",
    }
    assert need <= set(m.columns)
    assert m.team.nunique() == 10 and set(m.alert) <= {"act", "look", "always_so"}
    assert q.races[synthetic_race.race_id].eligibility == "ok"


def test_raw_quality_json_drives_alerts(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    team = r.team_of[r.drivers[0]]
    sess = r.sessions[0]
    (r.root / "raw_quality.json").write_text(
        json.dumps({sess: {"misaligned": {r.drivers[0]: 2}, "repaired_stints": {r.drivers[0]: 4}}})
    )
    q = quality_report(_stage(r, tmp_path), [r.race_id])
    row = q.metrics[(q.metrics.session == sess) & (q.metrics.team == team)].iloc[0]
    assert row.misaligned_laps == 2 and row.repaired_stints == 4 and row.alert == "look"
    others = q.metrics[(q.metrics.session == sess) & (q.metrics.team != team)]
    assert (others.repaired_stints == 0).all() and (others.alert == "always_so").all()


def test_planted_frozen_race_alerts_and_trace_unusable(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    _counts(r, frozen_laps=range(1, 11), frozen_n=40, gap_laps=(3,), gap_n=10)
    q = quality_report(_stage(r, tmp_path), [r.race_id])
    race_rows = q.metrics[q.metrics.frozen_span_pct.notna()]
    assert (race_rows.frozen_span_pct > 2.0).all()
    assert race_rows.alert.isin(["act", "look"]).all()
    assert q.trace_usable(r.drivers[0], 3) is False
    assert q.trace_usable(r.drivers[0], 5) is False  # frozen alone is over the share
    assert q.trace_usable(r.drivers[0], 12) is True


def test_closure_error_act_and_look(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    _counts(r, closure=3.0)
    m = quality_report(_stage(r, tmp_path), [r.race_id]).metrics
    assert (m[m.closure_error_pct.notna()].alert == "act").all()
    _counts(r, closure=1.0)
    m = quality_report(_stage(r, tmp_path), [r.race_id]).metrics
    assert (m[m.closure_error_pct.notna()].alert == "look").all()


def test_fallback_estimates_from_clean_table(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory(throttle_104=12)
    m = quality_report(_stage(r, tmp_path), [r.race_id]).metrics
    assert m.throttle_104_pct.max() > 0


def test_params_load_and_classify():
    p = load_quality_params(ROOT / "params.yaml")
    assert isinstance(p, QualityParams) and p.trace_unusable_share == 0.15
    assert p.classify("closure_error_pct", 2.5) == "act"
    assert p.classify("closure_error_pct", 0.6) == "look"
    assert p.classify("closure_error_pct", 0.1) == "always_so"
    assert p.classify("throttle_104_pct", 6.0) == "look"
    assert p.classify("throttle_104_pct", float("nan")) == "always_so"
    assert p.classify("repaired_stints", 4) == "look"


def test_rain_on_slicks_is_surfaced_as_a_look_alert(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    elig = json.loads((r.root / "eligibility.json").read_text())
    elig["reasons"] = ["rain_on_slicks"]
    (r.root / "eligibility.json").write_text(json.dumps(elig))
    rq = quality_report(_stage(r, tmp_path), [r.race_id]).races[r.race_id]
    assert "rain_on_slicks" in rq.flags
    assert rq.alert == "look"  # nothing else is wrong with this race: the flag alone raises it


def test_a_race_without_rain_has_no_flags_and_no_alert(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    rq = quality_report(_stage(r, tmp_path), [r.race_id]).races[r.race_id]
    assert rq.flags == [] and rq.alert == "always_so"


def test_rain_flag_never_lowers_an_act_alert(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    _counts(r, closure=3.0)
    elig = json.loads((r.root / "eligibility.json").read_text())
    elig["reasons"] = ["rain_on_slicks"]
    (r.root / "eligibility.json").write_text(json.dumps(elig))
    rq = quality_report(_stage(r, tmp_path), [r.race_id]).races[r.race_id]
    assert rq.alert == "act" and "rain_on_slicks" in rq.flags


def test_long_run_coverage_is_computed_when_weekend_laps_exist(synthetic_race, tmp_path):
    rq = quality_report(_stage(synthetic_race, tmp_path), [synthetic_race.race_id]).races[
        synthetic_race.race_id
    ]
    assert rq.long_run_coverage is not None
    assert all(isinstance(v, int) for v in rq.long_run_coverage.values())


def test_a_real_error_in_long_runs_is_not_swallowed(synthetic_race_factory, tmp_path):
    r = synthetic_race_factory()
    pd.DataFrame({"unrelated": [1, 2, 3]}).to_parquet(r.root / "weekend_laps.parquet", index=False)
    with pytest.raises(KeyError):
        quality_report(_stage(r, tmp_path), [r.race_id])


def test_long_run_coverage_of_an_empty_weekend_table_is_empty_not_an_error(tmp_path):
    from parc.data.quality import _find_params, _long_run_coverage

    d = tmp_path / "2023_spa"
    d.mkdir()
    pd.DataFrame().to_parquet(d / "weekend_laps.parquet")
    assert _long_run_coverage(d, _find_params(tmp_path)) == {}


def test_params_are_found_beside_the_clean_root_never_in_the_working_directory(
    tmp_path, monkeypatch
):
    """The nearest params.yaml above the clean root wins; with none there, the repository's own. A
    params.yaml in the directory the process happens to run in is never read."""
    from parc.data.quality import _find_params

    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "params.yaml").write_text("long_runs: {}\n", encoding="utf-8")
    monkeypatch.chdir(other)

    project = tmp_path / "project"
    clean = project / "data" / "clean"
    clean.mkdir(parents=True)
    assert _find_params(clean) == ROOT / "params.yaml"  # none above it: this repository's
    (project / "params.yaml").write_text("long_runs: {}\n", encoding="utf-8")
    assert _find_params(clean) == (project / "params.yaml").resolve()
    assert _find_params(clean).parent != other.resolve()

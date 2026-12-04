"""parc.data.pipeline: the per-race DVC stages, run on a synthetic weekend in tmp dirs."""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import pandas as pd
import pytest
import yaml

import synth
from parc.core import Cut
from parc.data.eligibility import eligibility
from parc.data.models import EligibilityParams
from parc.data.pipeline import STAGES, run_stage
from parc.data.store import RaceStore
from parc.features import feature_view

REPO = Path(__file__).resolve().parents[2]


def _setup(tmp_path, **opts):
    """A tmp root with params.yaml, and a loader and circuits for one synthetic race."""
    ref = synth.synthetic_race(tmp_path / "ref", telemetry=False)
    raw = synth.synthetic_weekend(telemetry=False, **opts)
    root = tmp_path / "root"
    root.mkdir()
    (root / "params.yaml").write_text(
        (REPO / "params.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    kw = dict(
        root=root,
        loader=lambda cache_dir, race: raw,
        circuit_loader=lambda race: ref.circuit,
        race_loader=lambda rid: raw.config,
    )
    return raw, root, kw


def _all(rid, kw, upto="quality"):
    for stage in STAGES[: STAGES.index(upto) + 1]:
        run_stage(stage, rid, **kw)


def test_ingest_writes_the_raw_weekend(tmp_path):
    raw, root, kw = _setup(tmp_path)
    rid = raw.config.race_id
    run_stage("ingest", rid, **kw)
    got = pickle.loads((root / "data" / "raw" / rid / "raw.pkl").read_bytes())
    assert set(got.sessions) == set(raw.sessions)


def test_eligibility_stage_matches_eligibility(tmp_path):
    raw, root, kw = _setup(tmp_path, wet_race_laps=3)
    rid = raw.config.race_id
    _all(rid, kw, "eligibility")
    params = yaml.safe_load((root / "params.yaml").read_text())["eligibility"]
    want = eligibility(raw, EligibilityParams(**params))
    got = json.loads((root / "data" / "eligibility" / f"{rid}.json").read_text())
    assert got["race"] == want.race.value
    assert got["reasons"] == want.reasons


def test_clean_on_a_wet_race_records_a_refusal_and_writes_no_clean_dir(tmp_path):
    raw, root, kw = _setup(tmp_path, wet_race_laps=3)
    rid = raw.config.race_id
    _all(rid, kw, "clean")
    status = json.loads((root / "data" / "clean" / f"{rid}.status.json").read_text())
    assert status["status"] == "refused"
    assert status["code"] == "UNSUPPORTED_RACE_CONDITION"
    assert status["reasons"]
    assert not (root / "data" / "clean" / rid).exists()
    # the later stages still succeed and say so
    run_stage("features", rid, **kw)
    run_stage("quality", rid, **kw)
    q = json.loads((root / "data" / "quality" / f"{rid}.json").read_text())
    assert q["status"] == "refused"
    assert not (root / "data" / "clean" / rid).exists()


def test_built_race_features_equal_feature_view_and_quality_is_written(tmp_path):
    raw, root, kw = _setup(tmp_path)
    rid = raw.config.race_id
    _all(rid, kw)
    clean = root / "data" / "clean"
    st = json.loads((clean / f"{rid}.status.json").read_text())
    assert st["status"] == "built" and st["code"] == "ok"
    assert st["files"]  # the manifest hashes, so the status file's hash covers the tables
    store = RaceStore(clean / rid)
    want = pd.read_parquet(clean / rid / "features.parquet")
    have = feature_view(store, Cut(race_id=rid, lap=store.total_laps))
    pd.testing.assert_frame_equal(
        want.reset_index(drop=True), have.reset_index(drop=True), check_dtype=False
    )
    fs = json.loads((clean / f"{rid}.features.status.json").read_text())
    assert fs["status"] == "built"
    q = json.loads((root / "data" / "quality" / f"{rid}.json").read_text())
    assert q["status"] == "built" and q["race_id"] == rid
    assert q["races"][rid]["eligibility"] == "ok"


def _set_params(root, **sections):
    doc = yaml.safe_load((root / "params.yaml").read_text(encoding="utf-8"))
    for section, values in sections.items():
        doc[section] = {**doc[section], **values}
    (root / "params.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")


def test_params_yaml_eligibility_thresholds_reach_build_clean(tmp_path):
    """H2: with lap coverage 80 percent, the default threshold (90) refuses the race; a looser
    params.yaml threshold lets the eligibility stage pass it, and the clean stage must build it
    with the same threshold, not re-refuse it with the defaults."""
    raw, root, kw = _setup(tmp_path, missing_laps_pct=20)
    rid = raw.config.race_id
    assert eligibility(raw, EligibilityParams()).race != "ok"
    _set_params(root, eligibility={"min_lap_coverage": 0.75})
    _all(rid, kw, "clean")
    status = json.loads((root / "data" / "clean" / f"{rid}.status.json").read_text())
    assert status["status"] == "built", status
    assert (root / "data" / "clean" / rid / "laps.parquet").is_file()


def test_params_yaml_long_run_thresholds_reach_the_features_stage(tmp_path):
    """H2: the features stage writes long_runs.parquet with params.yaml `long_runs`."""
    counts = {}
    for min_laps in (6, 9):
        raw, root, kw = _setup(tmp_path / f"m{min_laps}")
        rid = raw.config.race_id
        _set_params(root, long_runs={"min_laps": min_laps})
        _all(rid, kw, "features")
        lr = pd.read_parquet(root / "data" / "clean" / rid / "long_runs.parquet")
        fs = json.loads((root / "data" / "clean" / f"{rid}.features.status.json").read_text())
        assert fs["long_run_params"]["min_laps"] == min_laps and fs["long_runs"] == len(lr)
        assert (lr["laps"] >= min_laps).all()
        counts[min_laps] = len(lr)
    assert counts[6] > counts[9]  # practice runs have 8 flying laps: none reach 9


def test_the_manifest_covers_the_files_the_features_stage_adds(tmp_path):
    """H3: manifest.json lists features.parquet and long_runs.parquet with their SHA-256."""
    import hashlib

    raw, root, kw = _setup(tmp_path)
    rid = raw.config.race_id
    _all(rid, kw, "features")
    clean = root / "data" / "clean" / rid
    manifest = json.loads((clean / "manifest.json").read_text())
    names = {p.name for p in clean.iterdir() if p.is_file()} - {"manifest.json"}
    assert {"features.parquet", "long_runs.parquet"} <= set(manifest["files"]) == names
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((clean / name).read_bytes()).hexdigest() == digest
    fs = json.loads((root / "data" / "clean" / f"{rid}.features.status.json").read_text())
    assert fs["files"] == manifest["files"]


def test_unknown_stage_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        run_stage("nope", "x", root=tmp_path)


def test_dvc_yaml_has_the_five_stages_per_race():
    doc = yaml.safe_load((REPO / "dvc.yaml").read_text(encoding="utf-8"))
    for stage in STAGES:
        body = doc["stages"][stage]
        assert body["foreach"] == "${races}"
        do = body["do"]
        assert f"parc.data.pipeline {stage} ${{item}}" in do["cmd"]
        assert do["outs"] and do["deps"]

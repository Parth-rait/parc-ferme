"""The 2025 holdout path of the coverage run: a fake loader, no cache, no network (D48)."""

from pathlib import Path

import pytest
import yaml

from parc.data.coverage import HOLDOUT_YEARS, run_coverage
from parc.data.models import EligibilityParams

ROOT = Path(__file__).resolve().parents[2]


def _run(tmp_path, *, years=HOLDOUT_YEARS, freeze=None, loader=None):
    exp = tmp_path / "exp.yaml"
    exp.write_text(yaml.safe_dump({"races": []}))

    def refuse_every_load(cache, race):
        raise RuntimeError("no cache in this test")

    return run_coverage(
        cache_dir=tmp_path,
        config_dir=ROOT / "config" / "races",
        circuits_path=ROOT / "config" / "circuits.yaml",
        expectations_path=exp,
        params=EligibilityParams(),
        clean_out=tmp_path / "clean",
        report_path=tmp_path / "holdout_coverage.json",
        years=years,
        loader=loader or refuse_every_load,
        builder=lambda *a, **k: None,
        leak_check=lambda *a, **k: None,
        holdout=True,
        freeze_path=freeze,
    )


def test_the_holdout_is_refused_without_the_freeze_file(tmp_path):
    with pytest.raises(ValueError, match="FREEZE"):
        _run(tmp_path, freeze=tmp_path / "FREEZE.md")


def test_the_holdout_scores_2025_only(tmp_path):
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("commit: 0\n")
    with pytest.raises(ValueError, match="scores"):
        _run(tmp_path, years=(2024,), freeze=freeze)


def test_the_holdout_reports_every_2025_race_per_race_and_pooled(tmp_path):
    freeze = tmp_path / "FREEZE.md"
    freeze.write_text("commit: 0\n")
    report = _run(tmp_path, freeze=freeze)
    ids = [r["race_id"] for r in report["races"]]
    assert ids and all(i.startswith("2025_") for i in ids)
    assert report["years"] == [2025]
    assert report["summary"]["races"] == len(ids)
    assert report["summary"]["errors"] == len(ids)  # every load refused in this test
    assert report["summary"]["agreement_pct"] == 0.0
    assert (tmp_path / "holdout_coverage.json").is_file()


def test_the_default_run_still_refuses_2025(tmp_path):
    exp = tmp_path / "exp.yaml"
    exp.write_text(yaml.safe_dump({"races": []}))
    with pytest.raises(ValueError, match="OUT_OF_SCOPE_V1"):
        run_coverage(
            cache_dir=tmp_path,
            config_dir=ROOT / "config" / "races",
            circuits_path=ROOT / "config" / "circuits.yaml",
            expectations_path=exp,
            params=EligibilityParams(),
            clean_out=tmp_path / "clean",
            report_path=tmp_path / "r.json",
            years=(2025,),
        )

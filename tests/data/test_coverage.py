"""The coverage run, with a fake loader: no cache, no network."""

import json
from pathlib import Path

import pytest
import yaml

from parc.data.coverage import BUILD_YEARS, run_coverage
from parc.data.models import EligibilityParams

ROOT = Path(__file__).resolve().parents[2]


def _run(
    tmp_path,
    synthetic_weekend,
    expectations,
    years=(2024,),
    loader=None,
    builds=None,
    params=None,
    seen_params=None,
):
    exp = tmp_path / "exp.yaml"
    exp.write_text(yaml.safe_dump({"races": expectations}))
    built = [] if builds is None else builds
    seen = [] if seen_params is None else seen_params

    def builder(raw, race, circuit, out, params=None):
        built.append(race.race_id)
        seen.append(params)

    def default_loader(cache, race):
        return synthetic_weekend(year=race.year, round=race.round, circuit_key=race.circuit_key)

    return run_coverage(
        cache_dir=tmp_path,
        config_dir=ROOT / "config" / "races",
        circuits_path=ROOT / "config" / "circuits.yaml",
        expectations_path=exp,
        params=params or EligibilityParams(),
        clean_out=tmp_path / "clean",
        report_path=tmp_path / "reports" / "coverage.json",
        years=years,
        loader=loader or default_loader,
        builder=builder,
    )


def test_years_outside_the_build_years_are_refused(tmp_path, synthetic_weekend):
    with pytest.raises(ValueError, match="OUT_OF_SCOPE_V1"):
        _run(tmp_path, synthetic_weekend, [], years=(2025,))
    assert BUILD_YEARS == (2022, 2023, 2024)


def test_a_failing_race_is_an_error_not_a_crash_and_the_report_is_written(
    tmp_path, synthetic_weekend
):
    def boom(cache, race):
        raise RuntimeError("cache miss")

    r = _run(tmp_path, synthetic_weekend, [], loader=boom)
    assert r["summary"]["errors"] == r["summary"]["races"] > 0
    assert r["summary"]["accounted_pct"] == 0.0
    assert json.loads((tmp_path / "reports" / "coverage.json").read_text())["summary"]["errors"] > 0


def test_ok_races_are_built_and_agreement_is_measured(tmp_path, synthetic_weekend):
    from parc.data.sessions import load_race_configs

    races = [x for x in load_race_configs(ROOT / "config" / "races").values() if x.year == 2024]
    exp = [{"year": x.year, "round": x.round, "expect": "ok"} for x in races]
    built: list = []
    r = _run(tmp_path, synthetic_weekend, exp, builds=built)
    assert r["summary"]["built"] == len(races) == len(built)
    assert r["summary"]["agreement_pct"] == 100.0 and r["summary"]["accounted_pct"] == 100.0


def test_a_wrong_expectation_is_a_disagreement(tmp_path, synthetic_weekend):
    from parc.data.sessions import load_race_configs

    races = [x for x in load_race_configs(ROOT / "config" / "races").values() if x.year == 2024]
    exp = [
        {"year": x.year, "round": x.round, "expect": "UNSUPPORTED_RACE_CONDITION"} for x in races
    ]
    r = _run(tmp_path, synthetic_weekend, exp)
    assert r["summary"]["agreement_pct"] == 0.0 and len(r["summary"]["disagreements"]) == len(races)


def test_the_builder_gets_the_same_eligibility_params(tmp_path, synthetic_weekend):
    """build_clean re-checks eligibility: it must use the params.yaml thresholds the run used."""
    from parc.data.sessions import load_race_configs

    races = [x for x in load_race_configs(ROOT / "config" / "races").values() if x.year == 2024]
    exp = [{"year": x.year, "round": x.round, "expect": "ok"} for x in races]
    params = EligibilityParams(min_lap_coverage=0.5, min_result_drivers=3)
    seen: list = []
    _run(tmp_path, synthetic_weekend, exp, params=params, seen_params=seen)
    assert seen and all(p == params for p in seen)

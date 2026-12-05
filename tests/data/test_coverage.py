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
        leak_check=lambda root, rid: None,  # the fake builder writes no clean folder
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


def _configured_ids(years=BUILD_YEARS):
    from parc.data.sessions import load_race_configs

    return {
        r.race_id for r in load_race_configs(ROOT / "config" / "races").values() if r.year in years
    }


def test_coverage_report_accounts_for_every_race(tmp_path, synthetic_weekend):
    """Every configured race of 2022 to 2024 is in the report, and no other: none dropped, no 2025."""
    r = _run(tmp_path, synthetic_weekend, [], years=BUILD_YEARS)
    ids = [x["race_id"] for x in r["races"]]
    assert len(ids) == len(set(ids))
    assert set(ids) == _configured_ids()
    assert not any(i.startswith("2025") for i in ids)
    on_disk = json.loads((tmp_path / "reports" / "coverage.json").read_text())
    assert {x["race_id"] for x in on_disk["races"]} == set(ids)
    for x in on_disk["races"]:
        assert {"race_id", "verdict", "code", "excluded_sessions", "long_run_coverage"} <= set(x)


def test_a_refused_race_writes_its_eligibility_file_and_is_not_built(tmp_path, synthetic_weekend):
    from parc.data.models import RaceNotEligible  # noqa: F401  (the catalogue's refusal type)

    def wet(cache, race):
        return synthetic_weekend(
            year=race.year, round=race.round, circuit_key=race.circuit_key, wet_race_laps=3
        )

    out = tmp_path / "eligibility"
    built: list = []
    exp = tmp_path / "exp.yaml"
    exp.write_text(yaml.safe_dump({"races": []}))
    r = run_coverage(
        cache_dir=tmp_path,
        config_dir=ROOT / "config" / "races",
        circuits_path=ROOT / "config" / "circuits.yaml",
        expectations_path=exp,
        params=EligibilityParams(),
        clean_out=tmp_path / "clean",
        report_path=tmp_path / "r.json",
        years=(2024,),
        loader=wet,
        builder=lambda raw, race, circuit, o, params=None: built.append(race.race_id),
        leak_check=lambda root, rid: None,
        eligibility_out=out,
    )
    refused = [x for x in r["races"] if x["status"] == "refused"]
    assert refused and not built
    for x in refused:
        doc = json.loads((out / f"{x['race_id']}.json").read_text())
        assert doc["race"] == x["code"] == "UNSUPPORTED_RACE_CONDITION"
        assert doc["race_id"] == x["race_id"]


def test_a_leak_failure_makes_the_race_an_error(tmp_path, synthetic_weekend):
    from parc.data.sessions import load_race_configs

    races = [x for x in load_race_configs(ROOT / "config" / "races").values() if x.year == 2024]
    exp = [{"year": x.year, "round": x.round, "expect": "ok"} for x in races]

    def leaky(root, rid):
        raise AssertionError(f"{rid}: laps passes the cut")

    exp_path = tmp_path / "exp.yaml"
    exp_path.write_text(yaml.safe_dump({"races": exp}))
    r = run_coverage(
        cache_dir=tmp_path,
        config_dir=ROOT / "config" / "races",
        circuits_path=ROOT / "config" / "circuits.yaml",
        expectations_path=exp_path,
        params=EligibilityParams(),
        clean_out=tmp_path / "clean",
        report_path=tmp_path / "r.json",
        years=(2024,),
        loader=lambda c, race: synthetic_weekend(
            year=race.year, round=race.round, circuit_key=race.circuit_key
        ),
        builder=lambda raw, race, circuit, o, params=None: None,
        leak_check=leaky,
    )
    assert r["summary"]["errors"] == len(races) and r["summary"]["leak_checks_passed"] == 0


def test_a_leak_failure_quarantines_the_clean_folder(tmp_path, synthetic_weekend):
    """A race built but failing the leak check must leave data/clean, so neither the bundle nor
    the API can use it; a race that passes stays in place."""
    from parc.data.coverage import QUARANTINE_FILE
    from parc.data.sessions import load_race_configs

    races = sorted(
        (x for x in load_race_configs(ROOT / "config" / "races").values() if x.year == 2024),
        key=lambda x: x.round,
    )
    bad, good = races[0].race_id, races[1].race_id
    clean, quarantine = tmp_path / "clean", tmp_path / "quarantine"

    def builder(raw, race, circuit, out, params=None):
        d = Path(out) / race.race_id
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps({"race_id": race.race_id}), "utf-8")
        (d / "eligibility.json").write_text(json.dumps({"race": "ok"}), "utf-8")

    def leak_check(root, rid):
        if rid == bad:
            raise AssertionError(f"{rid}: laps passes the cut")

    exp_path = tmp_path / "exp.yaml"
    exp_path.write_text(yaml.safe_dump({"races": []}))
    r = run_coverage(
        cache_dir=tmp_path,
        config_dir=ROOT / "config" / "races",
        circuits_path=ROOT / "config" / "circuits.yaml",
        expectations_path=exp_path,
        params=EligibilityParams(),
        clean_out=clean,
        report_path=tmp_path / "r.json",
        years=(2024,),
        loader=lambda c, race: synthetic_weekend(
            year=race.year, round=race.round, circuit_key=race.circuit_key
        ),
        builder=builder,
        leak_check=leak_check,
        quarantine_out=quarantine,
    )
    row = next(x for x in r["races"] if x["race_id"] == bad)
    assert row["status"] == "error" and row["leak_check"] == "failed"
    assert not (clean / bad).exists()
    assert row["quarantined"] == str(quarantine / bad)
    doc = json.loads((quarantine / bad / QUARANTINE_FILE).read_text("utf-8"))
    assert doc["race_id"] == bad and "passes the cut" in doc["reason"]
    assert (clean / good / "manifest.json").is_file()
    assert not (clean / good / QUARANTINE_FILE).exists()
    assert next(x for x in r["races"] if x["race_id"] == good)["status"] == "built"


def test_quarantine_defaults_beside_the_clean_folder(tmp_path):
    from parc.data.coverage import QUARANTINE_FILE, quarantine_race

    (tmp_path / "clean" / "2024_x").mkdir(parents=True)
    (tmp_path / "quarantine" / "2024_x").mkdir(parents=True)  # an older copy is replaced
    got = quarantine_race(tmp_path / "clean", "2024_x", "why")
    assert got == tmp_path / "quarantine" / "2024_x"
    assert not (tmp_path / "clean" / "2024_x").exists()
    assert (got / QUARANTINE_FILE).is_file()
    assert quarantine_race(tmp_path / "clean", "2024_none", "why") is None


def test_the_leak_check_passes_a_clean_race_and_catches_a_late_row(
    synthetic_race_factory, monkeypatch
):
    from parc.data import coverage
    from parc.data.store import RaceStore

    race = synthetic_race_factory()
    coverage.leak_check_dir(race.root)  # a store that cuts correctly passes

    real = RaceStore.table

    def leaky(self, name, cut):
        return self._read(name) if name == "laps" and cut.lap > 0 else real(self, name, cut)

    monkeypatch.setattr(RaceStore, "table", leaky)
    with pytest.raises(AssertionError, match="passes the cut"):
        coverage.leak_check_dir(race.root)


def test_long_run_coverage_of_an_empty_weekend_table_is_empty_not_an_error(tmp_path):
    import pandas as pd

    from parc.data.coverage import _long_run_coverage

    d = tmp_path / "2023_spa"
    d.mkdir()
    pd.DataFrame().to_parquet(d / "weekend_laps.parquet")
    assert _long_run_coverage(tmp_path, "2023_spa", ROOT / "params.yaml") == {}
    assert _long_run_coverage(tmp_path, "2023_nowhere", ROOT / "params.yaml") is None

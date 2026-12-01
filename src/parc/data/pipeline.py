"""The per-race DVC stages: `python -m parc.data.pipeline <stage> <race_id>`.

Stages, in order: ingest, eligibility, clean, features, quality. Each reads its inputs from disk
under `root` and writes hashed outputs, so `dvc repro` runs them per race (dvc.yaml, foreach over
params.yaml `races`):

    ingest       data/raw/<race_id>/raw.pkl            the RawWeekend (a local DVC intermediate)
    eligibility  data/eligibility/<race_id>.json       the verdict, with params.yaml `eligibility:`
    clean        data/clean/<race_id>/                 build_clean, for an eligible race only
                 data/clean/<race_id>.status.json      always: {status: built|refused, code, ...}
    features     data/clean/<race_id>/features.parquet feature_view at the last lap
                 data/clean/<race_id>/long_runs.parquet long_runs, with params.yaml `long_runs:`
                 data/clean/<race_id>/manifest.json    re-hashed, so it covers the two new files
                 data/clean/<race_id>.features.status.json   always
    quality      data/quality/<race_id>.json           quality_report on the one race

A refused race (wet, red-flagged, too little data) is a successful stage that records the refusal
and writes no clean folder; the later stages see the status and record it too. The status files
are the DVC outputs, because a refused race has no folder to hash. The clean status carries the
manifest hashes of the tables, and the features status the re-hashed manifest's. Every threshold
comes from params.yaml: `eligibility` for both the eligibility and the clean stage (build_clean
re-checks with the same values), `long_runs` for the features stage.
"""

from __future__ import annotations

import dataclasses
import json
import pickle
import sys
from collections.abc import Callable
from pathlib import Path

import yaml

from parc.core import Cut
from parc.data.models import (
    CircuitConfig,
    EligibilityParams,
    RaceConfig,
    RaceNotEligible,
    RawWeekend,
)

STAGES = ("ingest", "eligibility", "clean", "features", "quality")


def _write_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True, default=str), encoding="utf-8")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _params(root: Path) -> dict:
    return yaml.safe_load((root / "params.yaml").read_text(encoding="utf-8")) or {}


def _paths(root: Path, race_id: str) -> dict[str, Path]:
    d = root / "data"
    return {
        "raw": d / "raw" / race_id / "raw.pkl",
        "elig": d / "eligibility" / f"{race_id}.json",
        "clean_root": d / "clean",
        "clean": d / "clean" / race_id,
        "status": d / "clean" / f"{race_id}.status.json",
        "fstatus": d / "clean" / f"{race_id}.features.status.json",
        "quality": d / "quality" / f"{race_id}.json",
        "cache": d / "fastf1_cache",
    }


def _eligibility_params(root: Path) -> EligibilityParams:
    return EligibilityParams(**_params(root).get("eligibility", {}))


def _long_run_params(root: Path):
    from parc.features import LongRunParams

    return LongRunParams(**_params(root).get("long_runs", {}))


def _load_raw(p: dict[str, Path]) -> RawWeekend:
    return pickle.loads(p["raw"].read_bytes())  # our own intermediate, written by `ingest`


def _default_race_loader(root: Path) -> Callable[[str], RaceConfig]:
    from parc.data.sessions import load_race_configs

    def load(race_id: str) -> RaceConfig:
        return load_race_configs(root / "config" / "races")[race_id]

    return load


def _default_circuit_loader(root: Path) -> Callable[[RaceConfig], CircuitConfig]:
    from parc.data.sessions import circuit_for, load_circuits

    def load(race: RaceConfig) -> CircuitConfig:
        return circuit_for(race, load_circuits(root / "config" / "circuits.yaml"))

    return load


def run_stage(
    stage: str,
    race_id: str,
    *,
    root: Path,
    loader: Callable[[Path, RaceConfig], RawWeekend] | None = None,
    race_loader: Callable[[str], RaceConfig] | None = None,
    circuit_loader: Callable[[RaceConfig], CircuitConfig] | None = None,
) -> None:
    """Run one stage for one race under `root` (the repo root, or a tmp dir in tests).

    The three loaders are seams for tests; by default they read config/races, config/circuits.yaml
    and the FastF1 cache under `root`.
    """
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}; stages are {', '.join(STAGES)}")
    root = Path(root)
    p = _paths(root, race_id)

    if stage == "ingest":
        if loader is None:
            from parc.data.ingest import load_weekend as loader
        race = (race_loader or _default_race_loader(root))(race_id)
        raw = loader(p["cache"], race)
        p["raw"].parent.mkdir(parents=True, exist_ok=True)
        p["raw"].write_bytes(pickle.dumps(raw, protocol=pickle.HIGHEST_PROTOCOL))

    elif stage == "eligibility":
        from parc.data.eligibility import eligibility

        verdict = eligibility(_load_raw(p), _eligibility_params(root))
        _write_json(p["elig"], {"race_id": race_id, **verdict.model_dump(mode="json")})

    elif stage == "clean":
        from parc.data.clean import build_clean

        verdict = _read_json(p["elig"])
        if verdict["race"] != "ok":
            _write_json(
                p["status"],
                {
                    "race_id": race_id,
                    "status": "refused",
                    "code": verdict["race"],
                    "reasons": verdict["reasons"],
                },
            )
            return
        raw = _load_raw(p)
        circuit = (circuit_loader or _default_circuit_loader(root))(raw.config)
        try:
            manifest = build_clean(
                raw, raw.config, circuit, p["clean_root"], params=_eligibility_params(root)
            )
        except RaceNotEligible as e:  # build_clean re-checks, with the same thresholds
            code = str(getattr(e.args[0], "value", e.args[0])) if e.args else "unknown"
            _write_json(
                p["status"],
                {"race_id": race_id, "status": "refused", "code": code, "reasons": []},
            )
            return
        _write_json(
            p["status"],
            {
                "race_id": race_id,
                "status": "built",
                "code": "ok",
                "total_laps": manifest.total_laps,
                "files": manifest.files,
            },
        )

    elif stage == "features":
        from parc.data.clean import rehash_manifest
        from parc.data.store import RaceStore
        from parc.features import feature_view, long_runs

        status = _read_json(p["status"])
        if status["status"] != "built":
            _write_json(p["fstatus"], {**status, "stage": "features", "skipped": True})
            return
        store = RaceStore(p["clean"])
        cut = Cut(race_id=race_id, lap=store.total_laps)
        view = feature_view(store, cut)
        view.to_parquet(p["clean"] / "features.parquet", index=False)
        lr_params = _long_run_params(root)
        runs = long_runs(store.weekend_table("weekend_laps", cut), lr_params)
        runs.to_parquet(p["clean"] / "long_runs.parquet", index=False)
        manifest = rehash_manifest(p["clean"])  # the manifest now covers both new files
        _write_json(
            p["fstatus"],
            {
                "race_id": race_id,
                "status": "built",
                "code": "ok",
                "rows": int(len(view)),
                "long_runs": int(len(runs)),
                "long_run_params": lr_params.model_dump(),
                "files": manifest.files,
            },
        )

    else:  # quality
        from parc.data.quality import quality_report

        status = _read_json(p["status"])
        if status["status"] != "built":
            _write_json(p["quality"], {**status, "stage": "quality"})
            return
        rep = quality_report(p["clean_root"], [race_id])
        _write_json(
            p["quality"],
            {
                "race_id": race_id,
                "status": "built",
                "metrics": json.loads(rep.metrics.to_json(orient="records")),
                "races": {k: dataclasses.asdict(v) for k, v in rep.races.items()},
                "params": rep.params.model_dump(mode="json"),
            },
        )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in STAGES:
        print(
            f"usage: python -m parc.data.pipeline <{'|'.join(STAGES)}> <race_id>", file=sys.stderr
        )
        return 2
    root = Path(__file__).resolve().parents[3]
    run_stage(args[0], args[1], root=root)
    return 0


if __name__ == "__main__":
    sys.exit(main())

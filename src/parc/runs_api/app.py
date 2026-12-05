"""Read-only run API (W8 skeleton): `GET /runs`, `GET /runs/{id}`, `GET /runs/{id}/provenance`.

Every value is read from a file under `outputs/` and carries its source path (CLAUDE.md invariants
1 and 2). A field a file does not record is `{"value": null, "source": null}`, never inferred.
Run ids come from an index built by scanning fixed locations, so a request names a run and never
a path: unknown ids are 404. Payloads are capped: a file over `MAX_JSON_BYTES` is reported as
truncated, not parsed, and a list is at most `MAX_LIST` runs per page.

Kinds: `w6_corpus` (outputs/w6/pilot/*/w6_run.json, summary timing.json), `rl_lab`
(outputs/learn/*/summary.json), `w5_study` (each JSON under outputs/w5).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUTS = REPO_ROOT / "outputs"
MAX_JSON_BYTES = 256_000
MAX_LIST = 200
MAX_PROVENANCE_CHARS = 4_000

CAVEAT_KEYS = ("caveat", "label")
CONFIG_HASH_KEYS = ("config_hash", "config_hash_sha256", "config_hashes")
PROVENANCE_KEYS = (
    "provenance", "world_commit", "world_manifest_hash", "config_hashes", "config_hash",
    "caveat", "label", "schema_version", "conventions_version", "fidelity", "seed", "export_kind",
)
# A fidelity phrase in the file's own caveat or label. Only these exact phrases classify a run.
FIDELITY_PHRASES = (
    ("World", re.compile(r"World simulat|World simulator")),
    ("Lab", re.compile(r"Lab toy|Lab model|Lab race")),
)


def _field(value: Any, source: str | None) -> dict[str, Any]:
    return {"value": value, "source": source if value is not None else None}


def _rel(path: Path, outputs_root: Path) -> str:
    return "outputs/" + path.relative_to(outputs_root).as_posix()


def _load(path: Path | None) -> tuple[Any, int | None]:
    """(parsed JSON or None, byte size). Over the cap, or unreadable, the data is None."""
    if path is None or not path.is_file():
        return None, None
    size = path.stat().st_size
    if size > MAX_JSON_BYTES:
        return None, size
    try:
        return json.loads(path.read_text(encoding="utf-8")), size
    except (OSError, ValueError):
        return None, size


def discover(outputs_root: Path) -> list[dict[str, Any]]:
    """The runs under `outputs_root`: each a dict with kind, id, manifest and summary paths."""
    runs: list[dict[str, Any]] = []
    for p in sorted((outputs_root / "w6" / "pilot").glob("*/w6_run.json")):
        timing = p.parent / "timing.json"
        runs.append({"kind": "w6_corpus", "primary": p, "manifest": p,
                     "summary": timing if timing.is_file() else None})
    for p in sorted((outputs_root / "learn").glob("*/summary.json")):
        runs.append({"kind": "rl_lab", "primary": p, "manifest": None, "summary": p})
    for p in sorted((outputs_root / "w5").rglob("*.json")):
        runs.append({"kind": "w5_study", "primary": p, "manifest": p, "summary": None})
    for run in runs:
        rel = run["primary"].relative_to(outputs_root).with_suffix("")
        run["id"] = "__".join(rel.parts)
    return runs


def _fidelity(data: dict[str, Any], caveat_key: str | None) -> tuple[Any, str | None]:
    if "fidelity" in data and data["fidelity"] is not None:
        return data["fidelity"], "/fidelity"
    if caveat_key is None or not isinstance(data.get(caveat_key), str):
        return None, None
    for name, pattern in FIDELITY_PHRASES:
        if pattern.search(data[caveat_key]):
            return name, f"/{caveat_key}"
    return None, None


def _seed(data: dict[str, Any]) -> tuple[Any, str | None]:
    if data.get("seed") is not None:
        return data["seed"], "/seed"
    argv = data.get("argv")
    if isinstance(argv, list) and "--seed" in argv:
        i = argv.index("--seed")
        if i + 1 < len(argv):
            return argv[i + 1], f"/argv/{i + 1}"
    return None, None


def _summary_record(run: dict[str, Any], outputs_root: Path) -> dict[str, Any]:
    data, _ = _load(run["primary"])
    data = data if isinstance(data, dict) else {}
    caveat_key = next((k for k in CAVEAT_KEYS if isinstance(data.get(k), str)), None)
    seed, seed_src = _seed(data)
    chash_key = next((k for k in CONFIG_HASH_KEYS if data.get(k) is not None), None)
    fidelity, fid_src = _fidelity(data, caveat_key)
    primary_rel = _rel(run["primary"], outputs_root)
    return {
        "id": run["id"],
        "kind": run["kind"],
        "fidelity": _field(fidelity, primary_rel + fid_src if fid_src else None),
        "seed": _field(seed, primary_rel + seed_src if seed_src else None),
        "config_hash": _field(
            data.get(chash_key) if chash_key else None,
            primary_rel + "/" + chash_key if chash_key else None,
        ),
        "caveat": _field(
            data.get(caveat_key) if caveat_key else None,
            primary_rel + "/" + caveat_key if caveat_key else None,
        ),
        "manifest_source": _rel(run["manifest"], outputs_root) if run["manifest"] else None,
        "summary_source": _rel(run["summary"], outputs_root) if run["summary"] else None,
    }


def _capped(path: Path | None, outputs_root: Path) -> dict[str, Any] | None:
    if path is None:
        return None
    data, size = _load(path)
    source = _rel(path, outputs_root)
    if data is None and size is not None and size > MAX_JSON_BYTES:
        return {"source": source, "truncated": True, "bytes": size,
                "note": f"over the {MAX_JSON_BYTES}-byte cap; read the file at source"}
    return {"source": source, "truncated": False, "data": data}


def _provenance(run: dict[str, Any], outputs_root: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for path in (run["manifest"], run["summary"]):
        data, _ = _load(path)
        if not isinstance(data, dict):
            continue
        for key in PROVENANCE_KEYS:
            if key not in data or key in out:
                continue
            value = data[key]
            if len(json.dumps(value, default=str)) > MAX_PROVENANCE_CHARS:
                value = {"truncated": True, "note": "over the provenance cap; read the file"}
            out[key] = _field(value, f"{_rel(path, outputs_root)}/{key}")
    return out


def create_app(outputs_root: Path | None = None) -> FastAPI:
    root = Path(outputs_root) if outputs_root is not None else DEFAULT_OUTPUTS
    app = FastAPI(title="PARC run API (read-only)", version="0.1")

    def index() -> dict[str, dict[str, Any]]:
        return {r["id"]: r for r in discover(root)}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/runs")
    def list_runs(
        limit: int = Query(100, ge=1, le=MAX_LIST), offset: int = Query(0, ge=0)
    ) -> dict[str, Any]:
        runs = discover(root)
        page = runs[offset: offset + limit]
        return {
            "total": len(runs),
            "offset": offset,
            "limit": limit,
            "runs": [_summary_record(r, root) for r in page],
        }

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        run = index().get(run_id)
        if run is None:
            raise HTTPException(404, detail="no run with this id")
        return {
            **_summary_record(run, root),
            "manifest": _capped(run["manifest"], root),
            "summary": _capped(run["summary"], root),
        }

    @app.get("/runs/{run_id}/provenance")
    def get_provenance(run_id: str) -> dict[str, Any]:
        run = index().get(run_id)
        if run is None:
            raise HTTPException(404, detail="no run with this id")
        return {"id": run_id, "kind": run["kind"], "provenance": _provenance(run, root)}

    return app


app = create_app()

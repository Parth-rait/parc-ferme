"""An on-disk cache of the rules index, so a server never embeds the corpus inside a tool call.

A person runs `scripts/build_rules_index.py` once: it parses the FIA PDFs, embeds every article
version in small batches (bounded memory, a progress line per batch) and writes the cache. The MCP
server only loads it. Retrieval is the same code on the same versions and vectors, so its results are
those of a fresh `build_index` (tests/rules/test_index_cache.py).

The cache key is a sha256 of: the manifest bytes, the sha256 of every PDF the manifest lists, the
source of `pdfs.py` and `index.py`, pypdf's version and the embedding model's identity (its name and
the sha256 of every file in the model directory, or an injected embedder's `identity`). Any change
to the corpus, the parser, the index code or the model makes the cache stale: it is then refused
(`load_index_cache` returns the reason), never used.

Layout of a cache directory: `meta.json` (written last, so a half-written cache has none),
`versions.jsonl` (one `ArticleVersion` per line) and `vectors.npy` (unit rows, float64, the exact
array `build_index` makes). Event starts are not cached: they are cheap and the holdout rule
(D48) is applied when the server reads them.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pypdf
import yaml

import parc.rules.index as _index_module
import parc.rules.pdfs as _pdfs_module
from parc.rules.index import Embedder, FastembedEmbedder, RuleIndex, assemble_index
from parc.rules.pdfs import ArticleVersion

BATCH_SIZE = 16  # 64 grew past 3 GB in the first 200 versions (padding to the longest text)
FORMAT = 1


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pdf_hashes(rules_root: Path, manifest: bytes) -> list[str]:
    """`file:sha256` for every PDF the manifest lists (a missing file is recorded as such)."""
    docs = (yaml.safe_load(manifest) or {}).get("documents") or []
    out = []
    for d in sorted(docs, key=lambda d: str(d.get("file"))):
        f = Path(rules_root) / str(d.get("file"))
        out.append(f"{d.get('file')}:{_sha(f) if f.is_file() else 'missing'}")
    return out


def parse_key(rules_root: Path) -> str:
    """The key of the parsed article versions: the formula of scripts/rag_eval.py, so the two share
    outputs/rag/versions.pkl."""
    manifest = (Path(rules_root) / "manifest.yaml").read_bytes()
    parts = [
        manifest.hex(),
        *pdf_hashes(rules_root, manifest),
        hashlib.sha256(Path(_pdfs_module.__file__).read_bytes()).hexdigest(),
        pypdf.__version__,
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def model_identity(model_dir: Path) -> str:
    """The embedding model's name and the sha256 of every file under its directory."""
    root = Path(model_dir)
    files = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []
    parts = [f"{p.relative_to(root).as_posix()}:{_sha(p)}" for p in files]
    return hashlib.sha256(
        ("\n".join([FastembedEmbedder.MODEL, *parts])).encode("utf-8")
    ).hexdigest()


def index_key(rules_root: Path, model_id: str) -> str:
    parts = [
        parse_key(rules_root),
        hashlib.sha256(Path(_index_module.__file__).read_bytes()).hexdigest(),
        model_id,
        f"format{FORMAT}",
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def embed_in_batches(
    embedder: Embedder,
    texts: Sequence[str],
    *,
    batch_size: int = BATCH_SIZE,
    progress: Callable[[int, int], None] | None = None,
    checkpoint: Path | None = None,
    checkpoint_every: int = 10,
) -> np.ndarray:
    """Unit-normalised embeddings of `texts`, `batch_size` at a time. `progress(done, total)` is
    called after every batch. With a `checkpoint` path the rows done so far are saved every
    `checkpoint_every` batches and a rerun resumes from them (the caller deletes it when finished)."""
    from parc.rules.index import _unit

    total = len(texts)
    rows: list[np.ndarray] = []
    done = 0
    if checkpoint is not None and Path(checkpoint).is_file():
        saved = np.load(checkpoint)
        if saved.ndim == 2 and len(saved) <= total:
            rows, done = [saved], len(saved)
    n_batches = 0
    while done < total:
        batch = list(texts[done : done + batch_size])
        rows.append(_unit(embedder.embed(batch)))
        done += len(batch)
        n_batches += 1
        if progress is not None:
            progress(done, total)
        if checkpoint is not None and n_batches % checkpoint_every == 0 and done < total:
            _atomic_npy(Path(checkpoint), np.vstack(rows))
            rows = [np.vstack(rows)]
    return np.vstack(rows) if rows else np.zeros((0, 1))


def _atomic_npy(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        np.save(fh, array)
    os.replace(tmp, path)


def save_index_cache(
    cache_dir: Path,
    key: str,
    versions: Sequence[ArticleVersion],
    vectors: np.ndarray,
    model_id: str,
) -> None:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    meta = cache_dir / "meta.json"
    if meta.exists():
        meta.unlink()  # a cache with no meta is refused, so a crash below never leaves a stale one
    vs = cache_dir / "versions.jsonl"
    tmp = vs.with_name(vs.name + ".tmp")
    tmp.write_text("\n".join(v.model_dump_json() for v in versions) + "\n", encoding="utf-8")
    os.replace(tmp, vs)
    _atomic_npy(cache_dir / "vectors.npy", np.asarray(vectors, dtype=float))
    body = {
        "format": FORMAT,
        "key": key,
        "model_identity": model_id,
        "n_versions": len(versions),
        "dim": int(np.asarray(vectors).shape[1]) if len(versions) else 0,
    }
    tmp = meta.with_name(meta.name + ".tmp")
    tmp.write_text(json.dumps(body, indent=2), encoding="utf-8")
    os.replace(tmp, meta)


def load_index_cache(cache_dir: Path, key: str) -> tuple[list[ArticleVersion], np.ndarray] | str:
    """The cached versions and vectors when the cache exists and carries `key`, else the reason
    as a short string (never raises on a missing or damaged cache)."""
    cache_dir = Path(cache_dir)
    try:
        meta: dict[str, Any] = json.loads((cache_dir / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "no rules index cache has been built"
    if meta.get("format") != FORMAT or meta.get("key") != key:
        return "the rules index cache is stale (the corpus, the parser, the index code or the model changed)"
    try:
        lines = (cache_dir / "versions.jsonl").read_text(encoding="utf-8").splitlines()
        versions = [ArticleVersion.model_validate_json(line) for line in lines if line.strip()]
        vectors = np.load(cache_dir / "vectors.npy")
    except (OSError, ValueError):
        return "the rules index cache is damaged"
    if len(versions) != meta.get("n_versions") or len(vectors) != len(versions):
        return "the rules index cache is damaged"
    return versions, vectors


def cached_index(
    cache_dir: Path,
    rules_root: Path,
    model_dir: Path,
    embedder: Embedder,
    event_starts: Any,
    *,
    model_id: str | None = None,
) -> RuleIndex | str:
    """The index from the cache, or the reason it cannot be used. The key is computed from the files
    on disk now, so a changed PDF, parser, index module or model never matches."""
    mid = model_id if model_id is not None else model_identity(model_dir)
    loaded = load_index_cache(cache_dir, index_key(rules_root, mid))
    if isinstance(loaded, str):
        return loaded
    versions, vectors = loaded
    return assemble_index(versions, vectors, embedder, event_starts)

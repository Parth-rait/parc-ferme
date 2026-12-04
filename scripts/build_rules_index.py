"""Build the rules index cache the MCP server loads (person-run; offline; no network).

Parses the FIA PDFs (reusing outputs/rag/versions.pkl, shared with scripts/rag_eval.py, when its key
matches), embeds every article version in small batches with the local bge-small-en-v1.5 (one
progress line per batch, a resumable checkpoint) and writes the cache to data/models/rules_index.
`get_rules` then answers from that cache and never embeds the corpus itself.

Run: uv run --extra track-a python scripts/build_rules_index.py [--batch-size 64] [--force]
"""

from __future__ import annotations

import argparse
import pickle
import time
from pathlib import Path

from parc.rules.index import FastembedEmbedder
from parc.rules.index_cache import (
    BATCH_SIZE,
    embed_in_batches,
    index_key,
    load_index_cache,
    model_identity,
    parse_key,
    save_index_cache,
)
from parc.rules.pdfs import parse_pdfs, version_articles

ROOT = Path(__file__).resolve().parents[1]
FIA = ROOT / "data" / "sources" / "fia"
MODEL_DIR = ROOT / "data" / "models" / "bge-small-en-v1.5"
OUT = ROOT / "data" / "models" / "rules_index"
VERSIONS_CACHE = ROOT / "outputs" / "rag" / "versions.pkl"


def rss_mb() -> float:
    try:
        import psutil

        return psutil.Process().memory_info().rss / 1e6
    except Exception:  # noqa: BLE001 - memory is only reported, never needed
        return float("nan")


def load_versions(rules_root: Path) -> list:
    sha = parse_key(rules_root)
    if VERSIONS_CACHE.is_file():
        with open(VERSIONS_CACHE, "rb") as fh:
            blob = pickle.load(fh)  # noqa: S301 (our own cache, same file as scripts/rag_eval.py)
        if blob.get("sha") == sha:
            print(f"parsed versions: reused {VERSIONS_CACHE} ({len(blob['versions'])} versions)")
            return blob["versions"]
    t0 = time.perf_counter()
    print("parsing the FIA PDFs (several minutes) ...", flush=True)
    passages = parse_pdfs(rules_root)
    versions = version_articles(passages)
    VERSIONS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    with open(VERSIONS_CACHE, "wb") as fh:
        pickle.dump({"sha": sha, "versions": versions, "passages": len(passages)}, fh)
    print(
        f"parsed {len(passages)} passages into {len(versions)} versions in "
        f"{time.perf_counter() - t0:.0f} s"
    )
    return versions


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    ap.add_argument("--force", action="store_true", help="rebuild even if the cache is current")
    a = ap.parse_args()

    mid = model_identity(MODEL_DIR)
    key = index_key(FIA, mid)
    if not a.force and not isinstance(load_index_cache(OUT, key), str):
        print(f"the rules index cache is current (key {key[:12]}); nothing to do")
        return
    versions = load_versions(FIA)
    embedder = FastembedEmbedder(MODEL_DIR)
    t0 = time.perf_counter()
    peak = [rss_mb()]

    def progress(done: int, total: int) -> None:
        peak[0] = max(peak[0], rss_mb())
        el = time.perf_counter() - t0
        print(
            f"embedded {done}/{total} ({100 * done / total:.1f}%) elapsed {el:.0f} s "
            f"rss {rss_mb():.0f} MB",
            flush=True,
        )

    checkpoint = OUT.parent / f"rules_index.partial.{key[:12]}.npy"
    vectors = embed_in_batches(
        embedder,
        [v.text for v in versions],
        batch_size=a.batch_size,
        progress=progress,
        checkpoint=checkpoint,
    )
    save_index_cache(OUT, key, versions, vectors, mid)
    checkpoint.unlink(missing_ok=True)
    print(
        f"wrote {OUT}: {len(versions)} versions, {vectors.shape[1]} dims, key {key[:12]}, "
        f"embedding {time.perf_counter() - t0:.0f} s, peak rss {peak[0]:.0f} MB"
    )


if __name__ == "__main__":
    main()

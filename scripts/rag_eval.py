"""Measure FIA RAG retrieval on the golden questions (Task A3). Offline, retrieval only, no tuning.

Writes eval/rag_errors.md. 2025 race starts are never read (holdout, D48).
Run: uv run --extra track-a python scripts/rag_eval.py
"""

from __future__ import annotations

import hashlib
import pickle
from datetime import date
from pathlib import Path

import pypdf
import yaml

from parc.data.schedule import race_starts
from parc.rules.answer import GoldenQuestion, load_golden, rag_metrics
from parc.rules.index import build_index, resolve_moment, retrieve
from parc.rules.pdfs import parse_pdfs, version_articles

ROOT = Path(__file__).resolve().parents[1]
FIA = ROOT / "data" / "sources" / "fia"
MODEL_DIR = ROOT / "data" / "models" / "bge-small-en-v1.5"
GOLDEN = ROOT / "eval" / "rag_golden.jsonl"
CACHE = ROOT / "outputs" / "rag" / "versions.pkl"
OUT = ROOT / "eval" / "rag_errors.md"
PDFS_SRC = ROOT / "src" / "parc" / "rules" / "pdfs.py"
CACHE_ROOT = ROOT / "data" / "fastf1_cache"
OVERRIDES = ROOT / "config" / "events" / "event_slugs.yaml"
FREEZE = ROOT / "docs" / "FREEZE.md"
SEASONS = (2022, 2023, 2024)  # never 2025 (holdout)


def _listed_pdf_hashes(manifest: bytes) -> list[str]:
    """sha256 of every PDF the manifest lists under `documents[].file`, read from FIA; a missing
    file is recorded as such so the key changes."""
    docs = (yaml.safe_load(manifest) or {}).get("documents") or []
    out = []
    for d in sorted(docs, key=lambda d: str(d.get("file"))):
        f = FIA / str(d.get("file"))
        out.append(
            f"{d.get('file')}:{hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else 'missing'}"
        )
    return out


def cache_key() -> str:
    """sha256 of the manifest bytes, each listed PDF's sha256, the parser source and pypdf's
    version: any change to the corpus or the parser invalidates the cache."""
    manifest = (FIA / "manifest.yaml").read_bytes()
    parts = [
        manifest.hex(),
        *_listed_pdf_hashes(manifest),
        hashlib.sha256(PDFS_SRC.read_bytes()).hexdigest(),
        pypdf.__version__,
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def load_versions() -> tuple[list, int, str]:
    sha = cache_key()
    if CACHE.is_file():
        with open(CACHE, "rb") as fh:
            blob = pickle.load(fh)  # noqa: S301 (our own cache)
        if blob.get("sha") == sha:
            return blob["versions"], blob["passages"], sha
    passages = parse_pdfs(FIA)
    versions = version_articles(passages)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE, "wb") as fh:
        pickle.dump({"sha": sha, "versions": versions, "passages": len(passages)}, fh)
    return versions, len(passages), sha


def first_rank(hits, q: GoldenQuestion) -> int | None:
    for i, h in enumerate(hits, start=1):
        if any(h.doc == r.doc and h.article == r.article for r in q.relevant):
            return i
    return None


CHANGES_SECTION = """
## Changes made to the parser after seeing golden results

1. Strike-through removal. 2025 art 6.4 and Monza V4 16.2 checks (q22 and q36) were
   Neeti's pre-announced checks.
2. The 2026 splitter fix, made after the first run showed q44 and q45 missing because
   contents lines were read as articles.

| run | mode | ndcg@10 | recall@5 | missed_retrieval | wrong_article |
|---|---|---|---|---|---|
| first | bm25 | 0.702 | 0.750 | 7 | 9 |
| first | hybrid | 0.721 | 0.825 | 5 | 13 |
| second | bm25 | 0.725 | 0.800 | 5 | 11 |
| second | hybrid | 0.761 | 0.875 | 3 | 14 |
| third | bm25 | 0.725 | 0.800 | 5 | 11 |
| third | hybrid | 0.761 | 0.875 | 3 | 14 |

These were parser bugs found by golden failures, not retrieval tuning; no ranking parameter,
weight, model or threshold was changed.

Later fixes (third run, after the second independent review; metrics unchanged on these 45 questions):

- Per-glyph strike removal (struck words inside a longer text run), ligature normalisation
  (NFKC), contents-page and appendix handling for 2026 (appendices B1 to B4 kept, only the
  approved-changes appendix cut), PDF hash check. Corpus: 11763 to 12213 passages, 4218 to
  3779 article versions.
"""


def main() -> None:
    versions, n_passages, sha = load_versions()
    starts: dict[tuple[int, str], object] = {}
    for s in SEASONS:
        for ev, dt in race_starts(
            s, CACHE_ROOT, overrides_path=OVERRIDES, freeze_path=FREEZE
        ).items():
            starts[(s, ev)] = dt
    golden = load_golden(GOLDEN)
    missing = sorted(
        {
            (q.season, q.event)
            for q in golden
            if q.event is not None and (q.season, q.event) not in starts
        }
    )
    if missing:
        print("event_starts keys missing for golden events:", missing)
    golden_ok = [q for q in golden if (q.season, q.event) not in missing]

    index = build_index(versions, MODEL_DIR, event_starts=starts)
    res = {m: rag_metrics(index, golden_ok, mode=m) for m in ("bm25", "hybrid")}

    # relevant articles absent from the versions altogether
    have = {(v.doc, v.article) for v in versions}
    absent = sorted(
        {
            (r.doc, r.article, q.id)
            for q in golden
            for r in q.relevant
            if (r.doc, r.article) not in have
        }
    )

    L: list[str] = []
    L.append("# RAG retrieval errors (first measurement)\n")
    L.append(f"Date: {date.today().isoformat()}\n")
    L.append(
        f"Corpus and parser key (manifest, PDFs, pdfs.py, pypdf) sha256 `{sha}`; {n_passages} passages, {len(versions)} article versions. "
        f"Golden questions: {len(golden)} ({len(golden_ok)} run). "
        "Retrieval only, no model: citation validity and invalid_citation, unsupported_claim and "
        "wrong_refusal are not measured. Event starts read for seasons 2022 to 2024 only.\n"
    )
    if missing:
        L.append(f"Missing event_starts keys (golden questions skipped): {missing}\n")
    L.append("| metric | bm25 | hybrid |\n|---|---|---|")
    for k in ("ndcg_at_10", "recall_at_5"):
        L.append(f"| {k} | {res['bm25'][k]:.3f} | {res['hybrid'][k]:.3f} |")
    for k in ("missed_retrieval", "wrong_issue_or_date", "wrong_article", "partial_answer"):
        L.append(f"| {k} | {res['bm25']['error_modes'][k]} | {res['hybrid']['error_modes'][k]} |")
    L.append("| citation_validity and answer error modes | not measured | not measured |\n")
    L.append("## Relevant articles absent from the versions\n")
    L.append("\n".join(f"- {q}: {d} art {a}" for d, a, q in absent) if absent else "None.")
    L.append("\n## Questions that are not a clean hit\n")
    L.append(
        "Clean hit: rank 1 relevant, all relevant articles in the top 5, right issue. "
        "Rank is of the first relevant article in the top 10 (none = not in top 10). "
        "Top 3 as (doc, article, issue in force).\n"
    )

    def tag(q, hits, moment):
        from parc.rules.index import issue_in_force

        return [(h.doc, h.article, issue_in_force(h, moment)[0]) for h in hits[:3]]

    for q in golden_ok:
        moment, _ = resolve_moment(index, q.season, q.event, q.on_date)
        for m in ("bm25", "hybrid"):
            hits = retrieve(index, q.question, q.season, q.event, q.on_date, 10, mode=m)
            if q.expect == "refusal":
                L.append(
                    f"- {q.id} [{m}] REFUSAL expected (retrieval metrics do not apply). "
                    f"Retrieval returns: {tag(q, hits, moment)}"
                )
                continue
            rank = first_rank(hits, q)
            top5 = hits[:5]
            all5 = all(
                any(h.doc == r.doc and h.article == r.article for h in top5) for r in q.relevant
            )
            issue_ok = all(
                r.issue is None
                or any(
                    h.doc == r.doc
                    and h.article == r.article
                    and issue_in_force_num(h, moment) == r.issue
                    for h in hits
                )
                for r in q.relevant
            )
            if rank == 1 and all5 and issue_ok:
                continue
            if rank is None:
                mode = "missed_retrieval"
            elif not issue_ok:
                mode = "wrong_issue_or_date"
            elif rank != 1:
                mode = "wrong_article"
            else:
                mode = "partial_answer"
            L.append(
                f"- {q.id} [{m}] rank={rank} error={mode} relevant="
                f"{[(r.doc, r.article, r.issue) for r in q.relevant]} top3={tag(q, hits, moment)}"
            )
    L.append("\n## Specific checks\n")
    for qid in ("q22", "q36", "q44", "q45"):
        q = next((x for x in golden_ok if x.id == qid), None)
        if q is None:
            L.append(f"- {qid}: not in golden or skipped")
            continue
        moment, _ = resolve_moment(index, q.season, q.event, q.on_date)
        hits = retrieve(index, q.question, q.season, q.event, q.on_date, 5, mode="hybrid")
        L.append(
            f"- {qid} ({q.question}): hybrid top 5 {tag(q, hits, moment) + [(h.doc, h.article, issue_in_force_num(h, moment)) for h in hits[3:5]]}"
        )
        for h in hits:
            if any(h.doc == r.doc and h.article == r.article for r in q.relevant):
                L.append(f"  - relevant text of {h.doc} {h.article}: {h.text[:700]!r}")
    L.append(CHANGES_SECTION)
    L.append("\nProposed targets are not tuned toward; these are the first measurements.\n")
    OUT.write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L[:14]))
    print("written", OUT)


def issue_in_force_num(v, moment) -> int:
    from parc.rules.index import issue_in_force

    return issue_in_force(v, moment)[0]


if __name__ == "__main__":
    main()

"""The on-disk rules index cache: identical retrieval to a fresh build, and a stale key is refused."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest
from tests.rules.fia_fixtures import HashEmbedder, three_issues

from parc.rules.index import build_index, retrieve
from parc.rules.index_cache import (
    cached_index,
    embed_in_batches,
    index_key,
    load_index_cache,
    save_index_cache,
)
from parc.rules.pdfs import parse_pdfs, version_articles

STARTS = {
    (2023, "early_round_fixture"): datetime(2023, 2, 15, 14, 0, tzinfo=UTC),
    (2023, "late_round_fixture"): datetime(2023, 8, 1, 14, 0, tzinfo=UTC),
}
MID = "test-model"
QUERIES = ["tyre compounds", "dry compounds must be used", "wet race", "article thirty"]


def _build(root, tmp_path):
    versions = version_articles(parse_pdfs(root))
    texts = [v.text for v in versions]
    vectors = embed_in_batches(HashEmbedder(), texts, batch_size=2)
    key = index_key(root, MID)
    save_index_cache(tmp_path / "cache", key, versions, vectors, MID)
    return versions, key


def test_batched_embedding_equals_one_call_and_reports_each_batch(tmp_path):
    root = three_issues(tmp_path / "fia")
    texts = [v.text for v in version_articles(parse_pdfs(root))]
    seen: list[tuple[int, int]] = []
    batched = embed_in_batches(
        HashEmbedder(), texts, batch_size=3, progress=lambda d, t: seen.append((d, t))
    )
    fresh = build_index(
        version_articles(parse_pdfs(root)), root / "no", embedder=HashEmbedder()
    ).vectors
    assert np.array_equal(batched, fresh)
    assert seen[-1] == (len(texts), len(texts)) and len(seen) == -(-len(texts) // 3)


def test_checkpoint_resumes_to_the_same_vectors(tmp_path):
    root = three_issues(tmp_path / "fia")
    texts = [v.text for v in version_articles(parse_pdfs(root))]
    ck = tmp_path / "ck.npy"
    calls: list[int] = []

    class Crashing(HashEmbedder):
        def embed(self, t):
            calls.append(len(t))
            if len(calls) == 3:
                raise RuntimeError("killed")
            return super().embed(t)

    with pytest.raises(RuntimeError):
        embed_in_batches(Crashing(), texts, batch_size=1, checkpoint=ck, checkpoint_every=1)
    assert ck.is_file()
    resumed = embed_in_batches(HashEmbedder(), texts, batch_size=1, checkpoint=ck)
    assert np.array_equal(resumed, embed_in_batches(HashEmbedder(), texts, batch_size=4))


def test_retrieval_from_the_cache_is_identical_to_a_fresh_build(tmp_path):
    root = three_issues(tmp_path / "fia")
    versions, _ = _build(root, tmp_path)
    fresh = build_index(versions, root / "no", embedder=HashEmbedder(), event_starts=STARTS)
    loaded = cached_index(
        tmp_path / "cache", root, root / "no", HashEmbedder(), STARTS, model_id=MID
    )
    assert not isinstance(loaded, str)
    assert loaded.versions == fresh.versions
    assert np.array_equal(loaded.vectors, fresh.vectors)
    assert loaded.docs == fresh.docs and loaded.tokens == fresh.tokens
    for q in QUERIES:
        for ev in (None, "early_round_fixture", "late_round_fixture"):
            for mode in ("hybrid", "bm25"):
                a = retrieve(fresh, q, 2023, ev, mode=mode)
                b = retrieve(loaded, q, 2023, ev, mode=mode)
                assert a == b


def test_a_missing_cache_is_refused_with_a_reason(tmp_path):
    root = three_issues(tmp_path / "fia")
    got = cached_index(tmp_path / "none", root, root / "no", HashEmbedder(), {}, model_id=MID)
    assert isinstance(got, str) and "built" in got


def test_a_changed_corpus_model_or_cache_is_refused(tmp_path):
    root = three_issues(tmp_path / "fia")
    _build(root, tmp_path)
    cache = tmp_path / "cache"
    ok = cached_index(cache, root, root / "no", HashEmbedder(), {}, model_id=MID)
    assert not isinstance(ok, str)
    # another model
    assert isinstance(
        cached_index(cache, root, root / "no", HashEmbedder(), {}, model_id="other"), str
    )
    # a changed manifest (and so the corpus key)
    manifest = root / "manifest.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    assert isinstance(cached_index(cache, root, root / "no", HashEmbedder(), {}, model_id=MID), str)


def test_a_changed_pdf_is_refused(tmp_path):
    root = three_issues(tmp_path / "fia")
    _build(root, tmp_path)
    pdf = next(root.rglob("*.pdf"))
    pdf.write_bytes(pdf.read_bytes() + b"\n%edited")
    got = cached_index(tmp_path / "cache", root, root / "no", HashEmbedder(), {}, model_id=MID)
    assert isinstance(got, str)


def test_a_half_written_cache_is_refused(tmp_path):
    root = three_issues(tmp_path / "fia")
    _, key = _build(root, tmp_path)
    cache = tmp_path / "cache"
    (cache / "vectors.npy").write_bytes(b"not an array")
    assert isinstance(load_index_cache(cache, key), str)
    (cache / "meta.json").unlink()
    assert isinstance(load_index_cache(cache, key), str)

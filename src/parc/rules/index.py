"""Hybrid retrieval over article versions (Task A3): BM25 plus dense, fused by RRF, filtered by time.

Every read is filtered to the version in force at one moment (the event's race start, an explicit date,
or the end of the season), so a question about a past race never sees a later issue. A version from a
later season is never returned for an earlier one: season equality is the era boundary, and cross-era
questions have to ask for the later season explicitly.

Time (M8): every moment is a timezone-aware date-time compared as a UTC instant. A naive `on_date`
or race start is rejected with ValueError; the end-of-season default is Dec 31 23:59:59 UTC.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from rank_bm25 import BM25Okapi

from parc.rules.pdfs import ArticleVersion

RRF_K = 60


class ModelMissingError(RuntimeError):
    """The local embedding model directory is missing (human task H6)."""


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> np.ndarray: ...


class FastembedEmbedder:
    """bge-small-en-v1.5 loaded from a local directory only. Never downloads."""

    MODEL = "BAAI/bge-small-en-v1.5"

    def __init__(self, model_dir: Path):
        model_dir = Path(model_dir)
        if not model_dir.is_dir() or not any(model_dir.iterdir()):
            raise ModelMissingError(
                f"Embedding model not found in {model_dir}. Place {self.MODEL} there (human task H6); "
                "this code never downloads it."
            )
        from fastembed import TextEmbedding

        try:
            self._model = TextEmbedding(self.MODEL, cache_dir=str(model_dir), local_files_only=True)
        except Exception as exc:  # fastembed raises several types when files are absent
            raise ModelMissingError(
                f"Could not load {self.MODEL} from {model_dir} without network (human task H6): {exc}"
            ) from exc

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(list(self._model.embed(texts)), dtype=float)


_WORD = re.compile(r"[a-z0-9]+")


def tokenise(text: str, *, document: bool = False) -> list[str]:
    """Lower-case words. For documents, also join a word to its neighbour when either is a fragment
    of at most two letters, because PDF extraction splits words ('tyre s upplier' -> 'tyres', 'supplier')."""
    words = _WORD.findall(text.lower())
    if not document:
        return words
    joined = [
        a + b
        for a, b in zip(words, words[1:], strict=False)
        if (len(a) <= 2 or len(b) <= 2) and a.isalpha() and b.isalpha()
    ]
    return words + joined


def rrf_fuse(rank_lists: Sequence[Sequence[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal rank fusion. Ties break by the lower item id, so the order is deterministic."""
    score: dict[int, float] = {}
    for ranking in rank_lists:
        for rank, item in enumerate(ranking, start=1):
            score[item] = score.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(score, key=lambda i: (-score[i], i))


@dataclass
class RuleIndex:
    versions: list[ArticleVersion]
    docs: list[list[str]]  # BM25 tokens per version; statistics are fitted per query (see retrieve)
    tokens: list[set[str]]
    vectors: np.ndarray  # unit rows
    embedder: Any
    event_starts: dict[tuple[int, str], datetime] = field(default_factory=dict)


def as_utc(value: object, what: str) -> datetime:
    """A timezone-aware date-time as a UTC instant; a naive or non-date-time value is a ValueError."""
    if not isinstance(value, datetime):
        raise ValueError(f"{what} must be a timezone-aware datetime, not {value!r}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{what} is a naive date-time ({value.isoformat()}); give a timezone-aware value, "
            "e.g. with tzinfo=UTC or an offset such as +02:00"
        )
    return value.astimezone(UTC)


def _unit(m: np.ndarray) -> np.ndarray:
    m = np.atleast_2d(np.asarray(m, dtype=float))
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(n == 0, 1.0, n)


def build_index(
    versions: Sequence[ArticleVersion],
    model_dir: Path,
    *,
    embedder: Embedder | None = None,
    event_starts: Mapping[tuple[int, str], datetime] | None = None,
) -> RuleIndex:
    """`event_starts` maps (season, event id) to the race start (the injected lookup). The event id
    is the manifest's `event` string (e.g. '2024_monza'); each start must be timezone-aware
    (a naive one is a ValueError) and is kept in UTC."""
    emb = embedder if embedder is not None else FastembedEmbedder(model_dir)
    vs = list(versions)
    vectors = _unit(emb.embed([v.text for v in vs])) if vs else np.zeros((0, 1))
    return assemble_index(vs, vectors, emb, event_starts)


def assemble_index(
    versions: Sequence[ArticleVersion],
    vectors: np.ndarray,
    embedder: Any,
    event_starts: Mapping[tuple[int, str], datetime] | None = None,
) -> RuleIndex:
    """A RuleIndex from versions and their unit-row vectors (fresh or loaded from a cache):
    the BM25 tokens are recomputed from the text, so the index is the same either way."""
    starts = {
        key: as_utc(start, f"event_starts[{key!r}]") for key, start in (event_starts or {}).items()
    }
    vs = list(versions)
    docs = [tokenise(v.text, document=True) for v in vs]
    return RuleIndex(
        versions=vs,
        docs=docs,
        tokens=[set(d) for d in docs],
        vectors=vectors,
        embedder=embedder,
        event_starts=starts,
    )


def resolve_moment(
    index: RuleIndex, season: int, event: str | None, on_date: datetime | None
) -> tuple[datetime, bool]:
    """The moment a question is about, as a UTC instant, and whether it was defaulted to the end of
    the season (Dec 31 23:59:59 UTC). Give `event` or `on_date`, not both (ValueError). A naive
    `on_date` or race start is a ValueError (M8)."""
    if event is not None and on_date is not None:
        raise ValueError("give either event or on_date, not both")
    if event is not None:
        try:
            start = index.event_starts[(season, event)]
        except KeyError:
            raise ValueError(
                f"unknown event {event!r} for season {season}: no race start known"
            ) from None
        return as_utc(start, f"event_starts[{(season, event)!r}]"), False
    if on_date is not None:
        return as_utc(on_date, "on_date"), False
    return datetime(season, 12, 31, 23, 59, 59, tzinfo=UTC), True


def in_force(v: ArticleVersion, season: int, event: str | None, moment: datetime) -> bool:
    return (
        v.season == season
        and v.event in (None, event)
        and v.valid_from <= moment
        and (v.valid_to is None or moment < v.valid_to)
    )


def retrieve(
    index: RuleIndex,
    query: str,
    season: int,
    event: str | None,
    on_date: datetime | None = None,
    k: int = 10,
    *,
    mode: str = "hybrid",
) -> list[ArticleVersion]:
    if mode not in ("hybrid", "bm25"):
        raise ValueError(f"mode must be 'hybrid' or 'bm25', not {mode!r}")
    moment, _ = resolve_moment(index, season, event, on_date)
    ids = [i for i, v in enumerate(index.versions) if in_force(v, season, event, moment)]
    if not ids:
        return []
    q = tokenise(query)
    qset = set(q)
    # BM25 is fitted over the in-force, filtered versions only: IDF and average length taken over
    # all versions would let an issue that takes effect after the moment change this ranking.
    scores = dict(zip(ids, BM25Okapi([index.docs[i] for i in ids]).get_scores(q), strict=True))
    # only documents sharing a query word take part in the lexical ranking
    lexical = sorted((i for i in ids if index.tokens[i] & qset), key=lambda i: (-scores[i], i))
    if mode == "bm25":
        ranked = lexical
    else:
        # each version is embedded on its own, so a dense score never depends on other versions;
        # only the filtered ids are ranked and fused
        sims = index.vectors @ _unit(index.embedder.embed([query]))[0]
        dense = sorted(ids, key=lambda i: (-sims[i], i))
        ranked = rrf_fuse([lexical, dense])
    return [index.versions[i] for i in ranked[:k]]


def issue_in_force(v: ArticleVersion, moment: datetime) -> tuple[int, datetime]:
    """The latest issue of this version dated on or before the moment."""
    ok = [(d, i) for i, d in v.issue_dates.items() if d <= moment]
    d, i = max(ok) if ok else min((d, i) for i, d in v.issue_dates.items())
    return i, d

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from tests.rules.fia_fixtures import HashEmbedder, event_notes, three_issues, write_corpus

from parc.rules.index import (
    ModelMissingError,
    build_index,
    resolve_moment,
    retrieve,
    rrf_fuse,
)
from parc.rules.pdfs import parse_pdfs, version_articles

EARLY = datetime(2023, 2, 15, 14, 0, tzinfo=UTC)
LATE = datetime(2023, 8, 1, 14, 0, tzinfo=UTC)
PLUS2 = timezone(timedelta(hours=2))
STARTS = {(2023, "early_round_fixture"): EARLY, (2023, "late_round_fixture"): LATE}


def _index(root: Path, starts=None):
    versions = version_articles(parse_pdfs(root))
    return build_index(versions, root / "no_model", embedder=HashEmbedder(), event_starts=starts)


@pytest.fixture
def index_three_issues(tmp_path):
    return _index(three_issues(tmp_path), STARTS)


def test_rrf_fusion_order_on_a_crafted_case():
    # 0: 1/61 + 1/63, 1: 1/62 + 1/61, 2: 1/63 + 1/62
    assert rrf_fuse([[0, 1, 2], [1, 2, 0]]) == [1, 0, 2]


def test_rrf_item_missing_from_one_list_still_counts():
    assert rrf_fuse([[0, 1], [2]])[:2] == [0, 2]  # 0 and 2 are first in a list; 1 only second


def test_metadata_filter_respects_season(index_three_issues):
    hits = retrieve(index_three_issues, "dry compounds", season=2023, event=None)
    assert hits and all(h.season == 2023 for h in hits)
    assert retrieve(index_three_issues, "dry compounds", season=2024, event=None) == []


def test_the_version_in_force_on_the_race_date_wins(index_three_issues):
    early = retrieve(index_three_issues, "tyre compounds", 2023, "early_round_fixture")
    late = retrieve(index_three_issues, "tyre compounds", 2023, "late_round_fixture")
    v_early = next(h for h in early if h.article == "30.5")
    v_late = next(h for h in late if h.article == "30.5")
    assert v_early.valid_from <= EARLY and (v_early.valid_to is None or EARLY < v_early.valid_to)
    assert v_late.valid_from <= LATE and v_early.text != v_late.text
    assert "unless it is wet" in v_late.text and "unless it is wet" not in v_early.text


def test_no_version_after_the_race_date_is_retrieved(index_three_issues):
    hits = retrieve(index_three_issues, "tyre compounds", 2023, "early_round_fixture")
    assert hits and all(h.valid_from <= EARLY for h in hits)
    assert all(h.valid_to is None or EARLY < h.valid_to for h in hits)


def test_on_date_is_used_when_no_event(index_three_issues):
    hits = retrieve(
        index_three_issues, "compounds", 2023, None, on_date=datetime(2023, 4, 1, tzinfo=UTC)
    )
    v = next(h for h in hits if h.article == "30.5")
    assert "unless it is wet" not in v.text


def test_default_moment_is_end_of_season(index_three_issues):
    hits = retrieve(index_three_issues, "compounds", 2023, None)
    assert "unless it is wet" in next(h for h in hits if h.article == "30.5").text


def test_unknown_event_is_a_clear_error(index_three_issues):
    with pytest.raises(ValueError, match="unknown event"):
        retrieve(index_three_issues, "compounds", 2023, "nonexistent_round")


def test_same_day_versions_are_ordered_by_time(tmp_path):
    root = event_notes(tmp_path)
    versions = version_articles(parse_pdfs(root))
    tyre = [v for v in versions if v.article == "24"]
    assert len(tyre) == 1 and tyre[0].valid_from == datetime(2023, 10, 7, 16, 21, tzinfo=UTC)
    index = build_index(
        versions,
        tmp_path / "m",
        embedder=HashEmbedder(),
        event_starts={(2023, "2023_fixture"): datetime(2023, 10, 7, 12, 0, tzinfo=UTC)},
    )
    before = retrieve(index, "max laps per tyre set", 2023, "2023_fixture")
    assert all(h.article != "24" for h in before)
    index.event_starts[(2023, "2023_fixture")] = datetime(2023, 10, 7, 20, 0, tzinfo=UTC)
    after = retrieve(index, "max laps per tyre set", 2023, "2023_fixture")
    assert any(h.article == "24" for h in after)


def test_2026_is_never_returned_for_an_earlier_season(tmp_path):
    docs = [
        {
            "title": "Reg 2025",
            "season": 2025,
            "event": None,
            "issue": 1,
            "effective_date": "2025-01-01",
            "body": ["1) A", "1.1 Active aero is not allowed in 2025."],
        },
        {
            "title": "Reg 2026",
            "season": 2026,
            "event": None,
            "issue": 1,
            "effective_date": "2025-06-01",
            "body": ["1) A", "1.1 Active aero is allowed in 2026."],
        },
    ]
    index = _index(write_corpus(tmp_path, docs))
    for season in (2022, 2024, 2025):
        assert all(h.season <= 2025 for h in retrieve(index, "active aero", season, None))
    assert [
        h.season
        for h in retrieve(
            index, "active aero", 2025, None, on_date=datetime(2025, 12, 1, tzinfo=UTC)
        )
    ] == [2025]
    assert [h.season for h in retrieve(index, "active aero", 2026, None)] == [2026]


def test_bm25_mode_works_and_ignores_unmatched_documents(index_three_issues):
    hits = retrieve(index_three_issues, "thirteen sets", 2023, None, mode="bm25")
    assert hits[0].article == "30.4"
    assert all("thirteen" in h.text or "sets" in h.text for h in hits)


def test_split_words_from_pdf_extraction_are_still_found(tmp_path):
    docs = [
        {
            "title": "R",
            "season": 2023,
            "event": None,
            "issue": 1,
            "effective_date": "2023-01-01",
            "body": [
                "1) A",
                "1.1 The tyre s upplier provides all tyres.",
                "1.2 Teams must attend.",
            ],
        }
    ]
    index = _index(write_corpus(tmp_path, docs))
    assert retrieve(index, "supplier", 2023, None, mode="bm25")[0].article == "1.1"


class _BetaEmbedder:
    """Dense side that prefers any text with 'beta', so a lexical flip also flips the fused order."""

    def embed(self, texts):
        import numpy as np

        return np.array([[float(t.lower().count("beta")), 1.0] for t in texts])


_EARLY_BODY = [
    "1) A",
    "1.1 alpha alpha alpha gamma",
    "1.2 beta delta gamma",
    "1.3 gamma delta epsilon",
    "1.4 zeta theta kappa",
]
_LATER_EXTRA = ["2) B"] + [
    f"2.{j} alpha {w} words"
    for j, w in enumerate(["red", "green", "blue", "black", "white", "pink", "grey", "brown"], 1)
]


@pytest.mark.parametrize("mode", ["bm25", "hybrid"])
def test_a_later_issue_never_changes_an_earlier_ranking(tmp_path, mode):
    # Reviewer probe (B1): BM25 statistics fitted over every version let an issue effective
    # 2023-09-01 flip the ranking of passages in force on 2023-03-01.
    base = {"title": "R", "season": 2023, "event": None}
    one = [{**base, "issue": 1, "effective_date": "2023-01-01", "body": _EARLY_BODY}]
    two = [
        *one,
        {
            **base,
            "issue": 2,
            "effective_date": "2023-09-01",
            "body": _EARLY_BODY + _LATER_EXTRA,
        },
    ]

    def ranked(docs, sub):
        root = write_corpus(tmp_path / sub, docs)
        idx = build_index(version_articles(parse_pdfs(root)), root / "m", embedder=_BetaEmbedder())
        hits = retrieve(
            idx, "alpha beta", 2023, None, on_date=datetime(2023, 3, 1, tzinfo=UTC), mode=mode
        )
        return [(h.article, h.text) for h in hits]

    alone, with_later = ranked(one, "one"), ranked(two, "two")
    assert alone and [a for a, _ in alone][:2] == ["1.1", "1.2"]
    assert with_later == alone


def test_dense_scores_do_not_depend_on_other_versions():
    # Each version is embedded on its own; adding versions cannot change another's vector.
    emb = HashEmbedder()
    texts = ["1.1 alpha beta", "1.2 gamma"]
    alone = emb.embed(texts)
    more = emb.embed([*texts, "2.1 alpha alpha alpha"])
    assert (alone == more[:2]).all()


def test_valid_from_boundary_is_included(index_three_issues):
    hits = retrieve(
        index_three_issues, "organised", 2023, None, on_date=datetime(2023, 1, 10, tzinfo=UTC)
    )
    assert any(h.article == "12.1" for h in hits)
    before = datetime(2023, 1, 9, 23, 59, 59, tzinfo=UTC)
    assert retrieve(index_three_issues, "organised", 2023, None, on_date=before) == []


def test_valid_to_boundary_is_excluded(index_three_issues):
    # Art. 30.5 changed in issue 3, effective 2023-06-15 00:00: at that moment the new text holds.
    hits = retrieve(
        index_three_issues, "compounds", 2023, None, on_date=datetime(2023, 6, 15, tzinfo=UTC)
    )
    v = [h for h in hits if h.article == "30.5"]
    assert len(v) == 1 and "unless it is wet" in v[0].text
    assert v[0].valid_from == datetime(2023, 6, 15, tzinfo=UTC)


def test_one_events_notes_are_never_returned_for_another(tmp_path):
    docs = [
        {
            "title": "A Notes",
            "season": 2023,
            "event": "event_a",
            "issue": 1,
            "effective_date": "2023-04-01T10:00+00:00",
            "body": ["1) PIT LANE", "1.1 The pit lane speed limit is sixty."],
        },
        {
            "title": "B Notes",
            "season": 2023,
            "event": "event_b",
            "issue": 1,
            "effective_date": "2023-05-01T10:00+00:00",
            "body": ["1) PIT LANE", "1.1 The pit lane speed limit is eighty."],
        },
    ]
    starts = {
        (2023, "event_a"): datetime(2023, 4, 2, 15, 0, tzinfo=UTC),
        (2023, "event_b"): datetime(2023, 5, 2, 15, 0, tzinfo=UTC),
    }
    index = _index(write_corpus(tmp_path, docs), starts)
    for mode in ("bm25", "hybrid"):
        b = retrieve(index, "pit lane speed limit sixty", 2023, "event_b", mode=mode)
        assert b and all(h.event == "event_b" for h in b)
        a = retrieve(index, "pit lane speed limit eighty", 2023, "event_a", mode=mode)
        assert a and all(h.event == "event_a" for h in a)
    assert all(
        h.event is None
        for h in retrieve(index, "pit lane", 2023, None, on_date=datetime(2023, 6, 1, tzinfo=UTC))
    )


def test_missing_local_model_raises_a_clear_error_naming_h6(tmp_path):
    versions = version_articles(parse_pdfs(three_issues(tmp_path)))
    with pytest.raises(ModelMissingError, match="H6"):
        build_index(versions, tmp_path / "absent_model_dir")


# ---- M8: every date-time is timezone-aware; naive values are rejected ----


def test_naive_on_date_is_rejected(index_three_issues):
    with pytest.raises(ValueError, match="naive"):
        retrieve(index_three_issues, "compounds", 2023, None, on_date=datetime(2023, 4, 1))
    with pytest.raises(ValueError, match="naive"):
        resolve_moment(index_three_issues, 2023, None, datetime(2023, 4, 1))


def test_naive_event_start_is_rejected(tmp_path):
    versions = version_articles(parse_pdfs(three_issues(tmp_path)))
    with pytest.raises(ValueError, match=r"2023, 'late'.*naive"):
        build_index(
            versions,
            tmp_path / "m",
            embedder=HashEmbedder(),
            event_starts={(2023, "early"): EARLY, (2023, "late"): datetime(2023, 8, 1, 14)},
        )


def test_naive_event_start_put_in_after_building_is_rejected_at_read(index_three_issues):
    index_three_issues.event_starts[(2023, "sneaky")] = datetime(2023, 8, 1, 14)
    with pytest.raises(ValueError, match="naive"):
        retrieve(index_three_issues, "compounds", 2023, "sneaky")


def test_event_and_on_date_together_are_refused_by_retrieve(index_three_issues):
    with pytest.raises(ValueError, match="not both"):
        retrieve(index_three_issues, "compounds", 2023, "late_round_fixture", on_date=LATE)
    with pytest.raises(ValueError, match="not both"):
        resolve_moment(index_three_issues, 2023, "late_round_fixture", LATE)


def test_default_moment_is_end_of_season_in_utc(index_three_issues):
    moment, defaulted = resolve_moment(index_three_issues, 2023, None, None)
    assert defaulted and moment == datetime(2023, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert moment.utcoffset() == timedelta(0)


def test_moments_are_returned_in_utc(index_three_issues):
    m, _ = resolve_moment(index_three_issues, 2023, None, datetime(2023, 4, 1, 2, tzinfo=PLUS2))
    assert m == datetime(2023, 4, 1, 0, tzinfo=UTC) and m.utcoffset() == timedelta(0)


def test_on_date_offset_is_applied_across_a_version_boundary(index_three_issues):
    # Issue 3 (the 'wet' text of 30.5) starts 2023-06-15 00:00Z. 01:00+02:00 on the 15th is
    # 23:00Z on the 14th: issue 2 is still in force. Comparing wall times would pick issue 3.
    on = datetime(2023, 6, 15, 1, 0, tzinfo=PLUS2)
    v = next(
        h
        for h in retrieve(index_three_issues, "compounds", 2023, None, on_date=on)
        if h.article == "30.5"
    )
    assert "unless it is wet" not in v.text
    later = datetime(2023, 6, 15, 3, 0, tzinfo=PLUS2)  # 01:00Z: issue 3
    v = next(
        h
        for h in retrieve(index_three_issues, "compounds", 2023, None, on_date=later)
        if h.article == "30.5"
    )
    assert "unless it is wet" in v.text


def test_event_note_offset_orders_against_a_utc_race_start(tmp_path):
    # Two events, each with a note issued at 19:21 local wall time; both races start 17:00Z.
    # 19:21+03:00 is 16:21Z, before the start, so it is in force. 19:21+00:00 is after the start,
    # so it is not. Ignoring the offset would treat the two notes the same.
    def note(event, stamp):
        return {
            "title": f"{event} Notes",
            "season": 2024,
            "event": event,
            "issue": 1,
            "effective_date": stamp,
            "body": ["24) TYRES", "Maximum of eighteen laps per tyre set."],
        }

    root = write_corpus(
        tmp_path,
        [note("2024_plus3", "2024-08-31T19:21+03:00"), note("2024_utc", "2024-08-31T19:21+00:00")],
    )
    race = datetime(2024, 8, 31, 17, 0, tzinfo=UTC)
    index = _index(root, {(2024, "2024_plus3"): race, (2024, "2024_utc"): race})
    plus3 = retrieve(index, "laps per tyre set", 2024, "2024_plus3")
    assert [(h.event, h.article) for h in plus3] == [("2024_plus3", "24")]
    assert plus3[0].valid_from == datetime(2024, 8, 31, 16, 21, tzinfo=UTC)
    assert retrieve(index, "laps per tyre set", 2024, "2024_utc") == []


def test_event_start_with_an_offset_is_compared_as_an_instant(tmp_path):
    # Race start 18:00+02:00 is 16:00Z, before the 16:21Z note: the note is not in force.
    root = event_notes(tmp_path)
    start = datetime(2023, 10, 7, 18, 0, tzinfo=PLUS2)
    index = _index(root, {(2023, "2023_fixture"): start})
    assert all(
        h.article != "24" for h in retrieve(index, "max laps per tyre set", 2023, "2023_fixture")
    )
    index2 = _index(root, {(2023, "2023_fixture"): datetime(2023, 10, 7, 18, 30, tzinfo=PLUS2)})
    assert any(
        h.article == "24" for h in retrieve(index2, "max laps per tyre set", 2023, "2023_fixture")
    )

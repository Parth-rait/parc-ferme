from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from tests.rules.fia_fixtures import (
    BLUE,
    FONT_SIZE,
    GLYPH_W,
    PINK,
    RED,
    REG,
    X0,
    event_notes,
    line_y,
    one_page_marked,
    reg_body,
    three_issues,
    write_corpus,
    write_corpus_marked,
    write_manifest,
    write_pdf,
)

from parc.rules import pdfs
from parc.rules.pdfs import Passage, parse_pdfs, version_articles


@pytest.fixture
def fia_three_issues(tmp_path: Path) -> Path:
    return three_issues(tmp_path)


def _two_issue(tmp_path, body1, body2, d1="2023-01-10", d2="2023-03-01"):
    docs = [
        {
            "title": REG,
            "season": 2023,
            "event": None,
            "issue": 1,
            "effective_date": d1,
            "body": body1,
        },
        {
            "title": REG,
            "season": 2023,
            "event": None,
            "issue": 2,
            "effective_date": d2,
            "body": body2,
        },
    ]
    return write_corpus(tmp_path, docs)


def test_passages_carry_issue_and_effective_date(fia_three_issues):
    ps = parse_pdfs(fia_three_issues)
    assert ps and all(p.article and p.issue and p.effective_date for p in ps)
    p = next(p for p in ps if p.article == "12.1" and p.issue == 2)
    assert (
        p.effective_date == datetime(2023, 3, 1, tzinfo=UTC)
        and p.season == 2023
        and p.event is None
        and p.page >= 1
    )
    assert p.doc == REG


def test_headers_and_footers_removed(fia_three_issues):
    for p in parse_pdfs(fia_three_issues):
        assert "Copyright FIA" not in p.text and REG not in p.text


def test_unchanged_articles_are_kept_once(fia_three_issues):
    versions = version_articles(parse_pdfs(fia_three_issues))
    art_12 = [v for v in versions if v.article == "12.1"]
    assert len(art_12) == 1 and art_12[0].issues == [1, 2, 3] and art_12[0].valid_to is None
    assert art_12[0].valid_from == datetime(2023, 1, 10, tzinfo=UTC)
    assert art_12[0].issue_dates[3] == datetime(2023, 6, 15, tzinfo=UTC)
    v30 = sorted((v for v in versions if v.article == "30.5"), key=lambda v: v.valid_from)
    assert len(v30) == 2
    assert v30[0].valid_to == v30[1].valid_from == datetime(2023, 6, 15, tzinfo=UTC) and v30[
        0
    ].issues == [1, 2]


def test_same_day_versions_are_ordered_by_time(tmp_path):
    versions = version_articles(parse_pdfs(event_notes(tmp_path)))
    tyre = [v for v in versions if v.article == "24"]
    assert len(tyre) == 1 and tyre[0].issues == [4]
    assert tyre[0].valid_from == datetime(2023, 10, 7, 16, 21, tzinfo=UTC)  # 19:21+03:00
    flags = [v for v in versions if v.article == "1.1"]
    assert len(flags) == 1 and flags[0].issues == [1, 2, 3, 4]


def test_order_uses_datetime_not_issue_label(tmp_path):
    body = ["1) FLAGS", "1.1 Observe yellow flags."]
    docs = [
        {
            "title": "N",
            "season": 2023,
            "event": "e",
            "issue": 9,
            "effective_date": "2023-10-07T08:00+00:00",
            "body": body,
        },
        {
            "title": "N",
            "season": 2023,
            "event": "e",
            "issue": 2,
            "effective_date": "2023-10-07T17:00+00:00",
            "body": [*body, "2) PIT", "2.1 Pit lane limit applies."],
        },
    ]
    versions = version_articles(parse_pdfs(write_corpus(tmp_path, docs)))
    v = next(v for v in versions if v.article == "2.1")
    assert v.issues == [2] and v.valid_from == datetime(2023, 10, 7, 17, tzinfo=UTC)
    assert next(v for v in versions if v.article == "1.1").issues == [9, 2]


def test_removed_article_ends_its_last_version(tmp_path):
    b1 = reg_body("Two compounds.")
    b2 = [ln for ln in b1 if not ln.startswith("12.2")]
    versions = version_articles(parse_pdfs(_two_issue(tmp_path, b1, b2)))
    v = next(v for v in versions if v.article == "12.2")
    assert v.issues == [1] and v.valid_to == datetime(2023, 3, 1, tzinfo=UTC)


def test_renumbered_article_ends_old_number_and_starts_new(tmp_path):
    b1 = reg_body("Two compounds.")
    b2 = [ln.replace("30.5", "30.6").replace("30.4", "30.5") for ln in b1]
    versions = version_articles(parse_pdfs(_two_issue(tmp_path, b1, b2)))
    old = [v for v in versions if v.article == "30.4"]
    assert len(old) == 1 and old[0].valid_to == datetime(2023, 3, 1, tzinfo=UTC)
    assert {v.article for v in versions if v.valid_to is None} >= {"30.5", "30.6"}


def test_whitespace_only_change_is_not_a_new_version(tmp_path):
    b1 = reg_body("Two different compounds must be used.")
    b2 = reg_body("Two  different  compounds must  be used.")
    versions = version_articles(parse_pdfs(_two_issue(tmp_path, b1, b2)))
    assert [v.issues for v in versions if v.article == "30.5"] == [[1, 2]]


def _event_doc(tmp_path, cover_line, effective_date):
    body = [*([cover_line] if cover_line else []), "1) FLAGS", "1.1 Observe yellow flags."]
    return write_corpus(
        tmp_path,
        [
            {
                "title": "Cover Notes",
                "season": 2023,
                "event": "cover_fx",
                "issue": 1,
                "effective_date": effective_date,
                "body": body,
            }
        ],
    )


@pytest.mark.parametrize(
    "cover", ["Time 19:21", "Time: 19:21", "Time  :  19:21", "Time:19:21", "Time   19:21"]
)
@pytest.mark.parametrize("manifest_date", ["2023-10-07", date(2023, 10, 7)])
def test_event_cover_time_without_an_offset_is_an_error(tmp_path, cover, manifest_date):
    # M8: the cover time is local and carries no offset, so it cannot fix an instant.
    root = _event_doc(tmp_path, cover, manifest_date)
    with pytest.raises(ValueError, match=r"Cover_Notes_1\.pdf.*cover shows Time 19:21.*no offset"):
        parse_pdfs(root)


@pytest.mark.parametrize("manifest_date", ["2023-10-07", date(2023, 10, 7)])
def test_event_document_without_a_resolvable_time_is_an_error(tmp_path, manifest_date):
    root = _event_doc(tmp_path, None, manifest_date)
    with pytest.raises(ValueError, match=r"Cover_Notes_1\.pdf"):
        parse_pdfs(root)


@pytest.mark.parametrize(
    "manifest_value", ["2023-10-07T08:15", datetime(2023, 10, 7, 8, 15), "2023-10-07 08:15:00"]
)
def test_event_date_time_without_an_offset_is_an_error(tmp_path, manifest_value):
    root = _event_doc(tmp_path, "Time 19:21", manifest_value)
    with pytest.raises(ValueError, match=r"Cover_Notes_1\.pdf.*offset"):
        parse_pdfs(root)


@pytest.mark.parametrize(
    "manifest_value",
    [
        "2023-10-07T10:15+02:00",
        "2023-10-07T08:15Z",
        datetime(2023, 10, 7, 10, 15, tzinfo=timezone(timedelta(hours=2))),
    ],
)
def test_event_manifest_offset_is_applied(tmp_path, manifest_value):
    # 10:15+02:00 is 08:15Z; the cover time is not looked at when the manifest has an offset.
    ps = parse_pdfs(_event_doc(tmp_path, "Time 19:21", manifest_value))
    assert ps
    for p in ps:
        assert p.effective_date == datetime(2023, 10, 7, 8, 15, tzinfo=UTC)
        assert p.effective_date.utcoffset() == timedelta(0)


def test_issue_order_uses_the_instant_not_the_local_wall_time(tmp_path):
    # Issue 1 at 19:00+03:00 (16:00Z) is earlier than issue 2 at 17:00+00:00 (17:00Z), although
    # its wall time is later: ordering by wall time would put issue 2 first.
    body = ["1) FLAGS", "1.1 Observe yellow flags."]
    docs = [
        {
            "title": "N",
            "season": 2023,
            "event": "e",
            "issue": 1,
            "effective_date": "2023-10-07T19:00+03:00",
            "body": body,
        },
        {
            "title": "N",
            "season": 2023,
            "event": "e",
            "issue": 2,
            "effective_date": "2023-10-07T17:00+00:00",
            "body": ["1) FLAGS", "1.1 Observe yellow and blue flags."],
        },
    ]
    versions = sorted(
        (
            v
            for v in version_articles(parse_pdfs(write_corpus(tmp_path, docs)))
            if v.article == "1.1"
        ),
        key=lambda v: v.valid_from,
    )
    assert [v.issues for v in versions] == [[1], [2]]
    assert versions[0].valid_from == datetime(2023, 10, 7, 16, tzinfo=UTC)
    assert versions[0].valid_to == versions[1].valid_from == datetime(2023, 10, 7, 17, tzinfo=UTC)


@pytest.mark.parametrize("manifest_date", ["2023-01-10", date(2023, 1, 10)])
def test_regulations_date_only_is_start_of_day_utc(tmp_path, manifest_date):
    docs = [
        {
            "title": REG,
            "season": 2023,
            "event": None,
            "issue": 1,
            "effective_date": manifest_date,
            "body": ["Time 19:21", *reg_body("Two compounds.")],
        }
    ]
    ps = parse_pdfs(write_corpus(tmp_path, docs))
    assert ps
    for p in ps:
        assert p.effective_date == datetime(2023, 1, 10, 0, 0, tzinfo=UTC)
        assert p.effective_date.utcoffset() == timedelta(0)


@pytest.mark.parametrize("manifest_value", ["2023-01-10T08:00", datetime(2023, 1, 10, 8)])
def test_regulations_naive_date_time_is_an_error(tmp_path, manifest_value):
    docs = [
        {
            "title": REG,
            "season": 2023,
            "event": None,
            "issue": 1,
            "effective_date": manifest_value,
            "body": reg_body("Two compounds."),
        }
    ]
    with pytest.raises(ValueError, match="offset"):
        parse_pdfs(write_corpus(tmp_path, docs))


def test_repeated_sub_article_lines_are_not_stripped(tmp_path):
    # Reviewer probe (M6): "1.5 Not used." to "1.11 Not used." are one line after digit
    # normalisation and sit on most pages; they are articles, not headers.
    pages = [
        ["Doc 1/4", "1) GENERAL", "1.1 Real text one.", "1.2 Real text two.", "Ftr p 1"],
        ["Doc 2/4", "1.3 Real text three.", "1.4 Not used.", "1.5 Not used.", "Ftr p 2"],
        ["Doc 3/4", "1.6 Not used.", "1.7 Not used.", "1.8 Not used.", "Ftr p 3"],
        ["Doc 4/4", "1.9 Not used.", "1.10 Not used.", "1.11 Not used.", "Ftr p 4"],
    ]
    write_pdf(tmp_path / "a.pdf", pages)
    write_manifest(
        tmp_path,
        [
            {
                "file": "a.pdf",
                "title": "D",
                "season": 2023,
                "event": None,
                "issue": 1,
                "effective_date": "2023-01-01",
            }
        ],
    )
    ps = parse_pdfs(tmp_path)
    assert {p.article for p in ps} >= {f"1.{i}" for i in range(1, 12)}
    assert not any("Doc " in p.text or "Ftr" in p.text for p in ps)


def test_short_documents_keep_repeated_body_lines(tmp_path):
    # Two pages: the frequency rule is not used; only header/footer positions can be dropped.
    pages = [
        ["Hdr 1/2", "1) GENERAL", "1.1 Teams must comply,", "as set out in the Code.", "Ftr 1"],
        ["Hdr 2/2", "1.2 Drivers must comply,", "as set out in the Code.", "1.3 End.", "Ftr 2"],
    ]
    write_pdf(tmp_path / "a.pdf", pages)
    write_manifest(
        tmp_path,
        [
            {
                "file": "a.pdf",
                "title": "D",
                "season": 2023,
                "event": None,
                "issue": 1,
                "effective_date": "2023-01-01",
            }
        ],
    )
    ps = {p.article: p.text for p in parse_pdfs(tmp_path)}
    assert "as set out in the Code." in ps["1.1"] and "as set out in the Code." in ps["1.2"]
    assert not any("Hdr" in t or "Ftr" in t for t in ps.values())


def test_one_page_document_is_kept_whole(tmp_path):
    write_pdf(tmp_path / "a.pdf", [["1) GENERAL", "1.1 Text.", "1.2 Text."]])
    write_manifest(
        tmp_path,
        [
            {
                "file": "a.pdf",
                "title": "D",
                "season": 2023,
                "event": None,
                "issue": 1,
                "effective_date": "2023-01-01",
            }
        ],
    )
    assert {p.article for p in parse_pdfs(tmp_path)} == {"1.1", "1.2"}


def test_rewrapped_article_is_not_a_new_version(tmp_path):
    # Same words, different line breaks between issues: _page_lines keeps the lines apart, the
    # comparison key must not.
    b1 = [*reg_body("Two different compounds must be used"), "in the race."]
    b2 = [*reg_body("Two different compounds"), "must be used in the race."]
    versions = version_articles(parse_pdfs(_two_issue(tmp_path, b1, b2)))
    v = [v for v in versions if v.article == "30.5"]
    assert len(v) == 1 and v[0].issues == [1, 2]


def test_page_break_hyphen_is_joined(tmp_path):
    pages = [
        ["Hdr 1/3", "1) FLAGS", "1.1 The marshals must display the yel-", "Ftr"],
        ["Hdr 2/3", "low flag at once.", "Ftr"],
        ["Hdr 3/3", "1.2 Next sub-article.", "Ftr"],
    ]
    write_pdf(tmp_path / "a.pdf", pages)
    write_manifest(
        tmp_path,
        [
            {
                "file": "a.pdf",
                "title": "D",
                "season": 2023,
                "event": None,
                "issue": 1,
                "effective_date": "2023-01-01",
            }
        ],
    )
    ps = parse_pdfs(tmp_path)
    p = next(p for p in ps if p.article == "1.1")
    assert "yellow flag" in p.text and "Hdr" not in p.text and "Ftr" not in p.text and p.page == 1


# --- struck-through (deleted) text ----------------------------------------------------------------


def _struck_body(*, struck: bool = True, colour=RED) -> list:
    keep = "One point will be awarded for the fastest lap."
    return [
        "6) POINTS",
        "6.1 Points are awarded to the first ten drivers.",
        [("6.2 Kept words.", None, False), (keep, colour, struck)],
        "6.3 Ties are decided by the number of wins.",
    ]


def _marked_docs(body, issue=1, date="2025-01-10"):
    return {
        "title": REG,
        "season": 2025,
        "event": None,
        "issue": issue,
        "effective_date": date,
        "body": body,
    }


def _marked_two(tmp_path, body1, body2):
    return write_corpus_marked(
        tmp_path, [_marked_docs(body1), _marked_docs(body2, 2, "2025-03-01")]
    )


@pytest.mark.parametrize("bar_style", ["re", "path"])
@pytest.mark.parametrize("colour", [RED, PINK, BLUE])
def test_struck_text_is_dropped_before_splitting(tmp_path, colour, bar_style):
    root = write_corpus_marked(
        tmp_path, [_marked_docs(_struck_body(colour=colour))], bar_style=bar_style
    )
    ps = {p.article: p.text for p in parse_pdfs(root)}
    assert "fastest lap" not in " ".join(ps.values())
    assert "Points are awarded" in ps["6.1"] and "Ties are decided" in ps["6.3"]
    assert ps["6.2"].strip() == "6.2 Kept words."  # black text before the strike is kept


def test_coloured_text_without_a_strike_is_kept(tmp_path):
    body = [
        "6) POINTS",
        [("6.1 ", None, False), ("Inserted red text stays.", RED, False)],
        [("6.2 ", None, False), ("Pink inserted text stays.", PINK, False)],
        [("6.3 ", None, False), ("a link", BLUE, False)],
    ]
    ps = {
        p.article: p.text for p in parse_pdfs(write_corpus_marked(tmp_path, [_marked_docs(body)]))
    }
    assert "Inserted red text stays." in ps["6.1"]
    assert "Pink inserted text stays." in ps["6.2"] and "a link" in ps["6.3"]


def test_black_rectangle_does_not_strike(tmp_path):
    # A black strike-shaped rectangle is a rule, not a deletion marker.
    body = ["6) POINTS", [("6.1 ", None, False), ("Black text with a rule.", None, True)]]
    ps = {
        p.article: p.text for p in parse_pdfs(write_corpus_marked(tmp_path, [_marked_docs(body)]))
    }
    assert "Black text with a rule." in ps["6.1"]


def test_struck_deletion_then_gone_is_not_a_new_version(tmp_path):
    # Issue 1 shows the deletion struck; issue 2 no longer prints it. The in-force text is the same.
    b1 = _struck_body(struck=True)
    b2 = _struck_body()
    b2[2] = "6.2 Kept words."  # issue 2 no longer prints the deleted words
    versions = version_articles(parse_pdfs(_marked_two(tmp_path, b1, b2)))
    v62 = [v for v in versions if v.article == "6.2"]
    assert len(v62) == 1 and v62[0].issues == [1, 2] and "fastest lap" not in v62[0].text


def test_a_deletion_only_change_creates_a_new_version_with_the_shorter_text(tmp_path):
    b1 = _struck_body(struck=False)  # issue 1: the rule is in force (coloured, not struck)
    b2 = _struck_body(struck=True)  # issue 2: the same words, now struck
    all_versions = version_articles(parse_pdfs(_marked_two(tmp_path, b1, b2)))
    versions = sorted((v for v in all_versions if v.article == "6.2"), key=lambda v: v.valid_from)
    assert [v.issues for v in versions] == [[1], [2]]
    assert "fastest lap" in versions[0].text and "fastest lap" not in versions[1].text
    assert versions[0].valid_to == versions[1].valid_from == datetime(2025, 3, 1, tzinfo=UTC)


# 2026 Section B: a table of contents, articles with sub-articles at up to three levels, and an
# appendix of approved changes for later years that repeats some article numbers.
def _section_b(tmp_path, pages):
    write_pdf(tmp_path / "b.pdf", pages)
    write_manifest(
        tmp_path,
        [
            {
                "file": "b.pdf",
                "title": "Sec B",
                "season": 2026,
                "event": None,
                "issue": 1,
                "effective_date": "2026-01-01",
            }
        ],
    )
    return parse_pdfs(tmp_path)


_SECB_TOC = [
    ["CONTENTS:", "ARTICLE B1: ORGANISATION 2", "B1.6 Pit Lane 2", "B1.7 Drivers 3"],
    ["ARTICLE B8: CAR LIMITATIONS 3", "B8.1 Car 3", "B8.2 Power Unit Limitations & Usage 3"],
]
_SECB_BODY = [
    [
        "ARTICLE B1: ORGANISATION",
        "B1.6 Pit Lane",
        "B1.6.3 Driving in the Pit Lane",
        "a. A speed limit of 80km/h will be imposed in the Pit Lane.",
        "B1.7 Drivers",
        "B1.7.1 Drivers must be fit to drive.",
    ],
    [
        "ARTICLE B8: CAR LIMITATIONS",
        "Governance: F1 Commission",
        "B8.2 Power Unit Limitations & Usage",
        "B8.2.1 Only a homologated Power Unit may be used.",
        "B8.2.2 Each driver may use no more than:",
        "a. 3 engines (ICE).",
        "APPENDIX B1: DEFINITIONS",
        "Definition of a Power Unit.",
    ],
    [
        "APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS",
        "Changes for 2027",
        "ARTICLE B8: CAR LIMITATIONS",
        "B8.2 Power Unit Limitations & Usage",
        "B8.2.2 Each driver may use no more than:",
        "a. 2 engines (ICE) in 2027.",
    ],
]


def test_section_b_sub_articles_come_from_the_body_not_the_contents(tmp_path):
    ps = _section_b(tmp_path, _SECB_TOC + _SECB_BODY)
    by = {p.article: p for p in ps}
    assert "80km/h" in by["B1.6.3"].text
    assert "3 engines" in by["B8.2.2"].text
    assert "homologated" in by["B8.2.1"].text
    assert by["B1.7.1"].text.startswith("B1.7.1")
    # contents lines are never passages or text of one
    assert not any(p.text.rstrip().endswith((" 2", " 3")) for p in ps)
    assert "B8.2" not in by or "Power Unit Limitations" in by["B8.2"].text


def test_section_b_ids_are_unique_and_appendix_changes_are_dropped(tmp_path):
    ps = _section_b(tmp_path, _SECB_TOC + _SECB_BODY)
    ids = [p.article for p in ps]
    assert len(ids) == len(set(ids))
    assert "2027" not in " ".join(p.text for p in ps)
    by = {p.article: p for p in ps}
    assert "3 engines" in by["B8.2.2"].text
    # B2: the definitions appendix is kept, as its own passage
    assert "Definition of a Power Unit" in by["APPENDIX B1"].text
    assert by["APPENDIX B1"].heading == "DEFINITIONS"


def test_section_b_last_article_does_not_swallow_the_appendices(tmp_path):
    ps = _section_b(tmp_path, _SECB_TOC + _SECB_BODY)
    assert "APPENDIX" not in {p.article: p for p in ps}["B8.2.2"].text


def test_section_b_wrapped_cross_reference_is_not_a_sub_article(tmp_path):
    body = [
        "ARTICLE B5: PROCEDURES",
        "B5.7 Start",
        "B5.7.1 The start procedure in",
        "B5.9 will be followed.",
        "B5.7.2 When the cars return to the grid they stop.",
        "B5.9 Later article",
        "Its own text.",
    ]
    ps = _section_b(tmp_path, [body])
    by = {p.article: p for p in ps}
    assert "B5.9 will be followed." in by["B5.7.1"].text
    assert "B5.7.2" in by
    assert by["B5.9"].text.startswith("B5.9 Later article")


# --- per-glyph strike decisions (B1, M2, M3) -------------------------------------------------------


def _texts(root) -> dict[str, str]:
    return {p.article: p.text for p in parse_pdfs(root)}


def _bar(x0: float, x1: float, row: int, frac: float, rg: str = "1 0 0 rg", h: float = 0.5) -> str:
    """A filled rectangle from x0 to x1 whose centre is `frac` of the font size above line `row`."""
    yc = line_y(row) + frac * FONT_SIZE
    return f"{rg} {x0} {yc - h / 2} {x1 - x0} {h} re f"


def _gx(i: int) -> float:
    """Left edge of glyph i of a line written from X0 in one segment."""
    return X0 + GLYPH_W * i


@pytest.mark.parametrize("bar_style", ["re", "path"])
@pytest.mark.parametrize(
    ("span", "expected"),
    [((8, 13), "6.1 ten laps"), ((4, 7), "6.1 forty laps"), ((14, 18), "6.1 ten forty")],
)
def test_a_bar_over_part_of_a_run_drops_only_the_glyphs_under_it(
    tmp_path, bar_style, span, expected
):
    # "6.1 ten forty laps": one Tj; the bar covers one word. The run's start is never under it.
    lines = ["6) POINTS", [("6.1 ten forty laps", RED, span)]]
    ps = _texts(one_page_marked(tmp_path, lines, bar_style=bar_style))
    assert ps["6.1"] == expected


def test_a_struck_old_digit_inside_an_article_number_is_dropped(tmp_path):
    # Renumbering shown in place: "6.54" with the old "5" struck is article 6.4, not 6.54.
    lines = ["6) POINTS", [("6.54 Points are awarded.", PINK, (2, 3))]]
    ps = _texts(one_page_marked(tmp_path, lines))
    assert set(ps) == {"6.4"} and ps["6.4"] == "6.4 Points are awarded."


def test_the_run_right_after_a_bar_is_kept(tmp_path):
    # M3: the next run starts exactly where the bar ends.
    lines = ["6) POINTS", [("6.1 ", None, False), ("old", RED, True), ("new words", None, False)]]
    ps = _texts(one_page_marked(tmp_path, lines, seg_gap=0.0))
    assert "new words" in ps["6.1"] and "old" not in ps["6.1"]


def test_glyph_positions_use_tc_tw_and_tj_adjustments(tmp_path):
    # Text starts at x = 0. 2 Tc and 3 Tw: each glyph advances 5 + 2 pt, the space 5 + 2 + 3.
    # "6.1 ab" ends at 45; the TJ adjustment -1000 adds 10, so "c" spans 55 to 60 (centre 57.5)
    # and "d" 62 to 67. Without Tw, "c" would be centred at 54.5; without Tc at 42.5; without the
    # adjustment at 47.5: outside the bar each time.
    y = line_y(1)
    raw = [
        f"BT /F1 10 Tf 2 Tc 3 Tw 1 0 0 1 0 {y} Tm [(6.1 ab) -1000 (cd)] TJ ET",
        _bar(55.0, 60.0, 1, 0.25),
    ]
    ps = _texts(one_page_marked(tmp_path, ["6) POINTS"], extra_ops={0: raw}))
    assert "c" not in ps["6.1"] and ps["6.1"].replace(" ", "") == "6.1abd"


def test_glyph_positions_use_tz_and_the_text_matrix(tmp_path):
    # 5 pt font, text matrix scale 2, 50 Tz: each glyph is 0.5 * 5 * 0.5 * 2 = 2.5 pt wide and the
    # font size on the page is 10. "6.1 abcd": "c" spans 15 to 17.5 (centre 16.25).
    y = line_y(1)
    raw = [
        f"BT /F1 5 Tf 50 Tz 2 0 0 2 0 {y} Tm (6.1 abcd) Tj ET",
        _bar(15.0, 17.5, 1, 0.25),
    ]
    ps = _texts(one_page_marked(tmp_path, ["6) POINTS"], extra_ops={0: raw}))
    assert ps["6.1"] == "6.1 abd"


_PLAIN = ["6) POINTS", [("6.1 Monza 80 km/h applies.", None, False)]]
_KEEP = "6.1 Monza 80 km/h applies."


def test_a_tall_coloured_highlight_is_not_a_strike(tmp_path):
    # Height cap: a 10 pt yellow highlight whose centre is in the strike band.
    raw = [_bar(_gx(0), _gx(26), 1, 0.3, rg="1 1 0 rg", h=10.0)]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_a_narrow_coloured_mark_is_not_a_strike(tmp_path):
    # Width floor: a 1 pt wide red mark over the centre of the "M".
    cx = _gx(4) + GLYPH_W / 2
    raw = [_bar(cx - 0.5, cx + 0.5, 1, 0.25)]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_a_coloured_underline_below_the_baseline_is_not_a_strike(tmp_path):
    raw = [_bar(_gx(0), _gx(26), 1, -0.12)]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_a_bar_just_above_the_baseline_below_the_band_is_not_a_strike(tmp_path):
    raw = [_bar(_gx(0), _gx(26), 1, 0.04)]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_the_underline_of_the_line_above_is_not_a_strike(tmp_path):
    # A red underline under row 1 sits 1.4 font sizes above row 2's baseline.
    lines = [*_PLAIN, "6.2 Second line stays."]
    raw = [_bar(_gx(0), _gx(26), 1, -0.12), _bar(_gx(0), _gx(26), 2, 1.28)]
    ps = _texts(one_page_marked(tmp_path, lines, extra_ops={0: raw}))
    assert ps["6.1"] == _KEEP and ps["6.2"] == "6.2 Second line stays."


def test_a_bar_beside_the_text_is_not_a_strike(tmp_path):
    raw = [_bar(300.0, 400.0, 1, 0.25)]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_a_thin_curved_shape_is_not_a_strike(tmp_path):
    yc = line_y(1) + 2.5
    x0, x1 = _gx(0), _gx(26)
    raw = [
        f"1 0 0 rg {x0} {yc - 0.25} m {x1} {yc - 0.25} l {x1} {yc} {x1} {yc} {x1} {yc + 0.25} c "
        f"{x0} {yc + 0.25} l h f"
    ]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_q_restores_the_fill_colour(tmp_path):
    # Red is set inside q ... Q; the bar after Q is filled in the restored black.
    raw = ["0 g q 1 0 0 rg Q " + _bar(_gx(0), _gx(26), 1, 0.25, rg="")]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == _KEEP


def test_the_lower_strike_bar_alone_strikes(tmp_path):
    # The real lower bar sits at 0.09 to 0.13 of the font size (2025 Iss 4); on its own it strikes.
    raw = [_bar(_gx(4), _gx(17), 1, 0.10)]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == "6.1 applies."


def test_a_thin_coloured_rule_through_the_letters_is_taken_as_a_strike(tmp_path):
    # Documented limit: a pink 0.5 pt rule at 0.25 of the font size through "Monza 80 km/h" cannot
    # be told from a deletion, so it is dropped. The FIA files draw no such rules.
    raw = [_bar(_gx(4), _gx(17), 1, 0.25, rg="1 0 1 rg")]
    assert _texts(one_page_marked(tmp_path, _PLAIN, extra_ops={0: raw}))["6.1"] == "6.1 applies."


# --- Section B contents pages and appendices (M1, B2) ----------------------------------------------


def test_body_lines_ending_in_a_number_after_the_contents_are_kept(tmp_path):
    body_b1 = [
        "ARTICLE B1: ORGANISATION",
        "B1.1 General",
        "B1.1.1 The pit lane speed limit is 80",
    ]
    body_b5 = [
        "ARTICLE B5: PROCEDURES",
        "B5.3 Start",
        "B5.3.3 The cars will be held on the grid for 90",
        "B5.3.4 The formation lap is followed by a wait of 30",
        "B5.3.5 The start signal is given after 10",
    ]
    by = {p.article: p.text for p in _section_b(tmp_path, [*_SECB_TOC, body_b1, body_b5])}
    assert by["B1.1.1"].endswith("80")
    assert {"B5.3.3", "B5.3.4", "B5.3.5"} <= set(by) and by["B5.3.3"].endswith("90")


def _appendices(podium: str, changes: str) -> list[list[str]]:
    return [
        [
            "ARTICLE B1: ORGANISATION",
            "B1.6 Pit Lane",
            "B1.6.3 A speed limit of 80km/h will be imposed.",
            "APPENDIX B2: PARC FERME PERMITTED WORKS",
            "Governance: F1 Commission",
            "1. BRAKES",
            "1.1 Brake friction material may be removed.",
            "7. REPAIR OF GENUINE ACCIDENT DAMAGE",
            "7.1 Damage sustained as a result of contact with a barrier.",
        ],
        [
            f"APPENDIX {podium}: PODIUM CEREMONY",
            "1. MASTER OF CEREMONIES",
            "A master of ceremonies will be appointed.",
        ],
        [
            f"APPENDIX {changes}: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS",
            "Changes for 2027",
            "ARTICLE B12: NEW RULES",
            "B12.1 A brand new article for 2027.",
            "B1.6.3 A speed limit of 60km/h will be imposed.",
            "APPENDIX B1: DEFINITIONS",
            "Definition changed for 2027.",
        ],
    ]


@pytest.mark.parametrize(("podium", "changes"), [("B5", "B6"), ("B4", "B5")])
def test_only_the_approved_changes_appendix_is_cut(tmp_path, podium, changes):
    by = {p.article: p for p in _section_b(tmp_path, _appendices(podium, changes))}
    assert "80km/h" in by["B1.6.3"].text and "60km/h" not in by["B1.6.3"].text
    assert not any(a.startswith(("B12", "APPENDIX B1")) for a in by)
    assert "2027" not in " ".join(p.text for p in by.values())
    # kept appendices: distinct ids that never collide with article numbers
    assert by["APPENDIX B2:1.1"].text.startswith("1.1 Brake friction")
    assert "barrier" in by["APPENDIX B2:7.1"].text and "7.1" not in by
    assert by["APPENDIX B2:7.1"].heading == "PARC FERME PERMITTED WORKS"
    assert "master of ceremonies will be appointed" in by[f"APPENDIX {podium}:1"].text


def test_a_document_with_no_passages_is_an_error(tmp_path):
    write_pdf(tmp_path / "a.pdf", [["A cover page and nothing else."]])
    write_manifest(
        tmp_path,
        [
            {
                "file": "a.pdf",
                "title": "D",
                "season": 2023,
                "event": None,
                "issue": 1,
                "effective_date": "2023-01-01",
            }
        ],
    )
    with pytest.raises(ValueError, match=r"a\.pdf.*no article passages"):
        parse_pdfs(tmp_path)


# --- ligatures (H1) and the manifest hash (M5) -----------------------------------------------------


def test_ligatures_are_folded_into_letters(tmp_path, monkeypatch):
    monkeypatch.setattr(pdfs, "_page_text", lambda page, reader: "1) X\n1.1 speci\ufb01cation")
    write_pdf(tmp_path / "a.pdf", [["placeholder"]])
    write_manifest(
        tmp_path,
        [
            {
                "file": "a.pdf",
                "title": "D",
                "season": 2023,
                "event": None,
                "issue": 1,
                "effective_date": "2023-01-01",
            }
        ],
    )
    assert {p.article: p.text for p in parse_pdfs(tmp_path)}["1.1"] == "1.1 specification"


def test_issues_differing_only_by_a_ligature_are_one_version():
    def passage(issue: int, text: str) -> Passage:
        return Passage(
            doc="D",
            article="1.1",
            issue=issue,
            effective_date=datetime(2023, issue, 1, tzinfo=UTC),
            season=2023,
            event=None,
            page=1,
            text=text,
        )

    vs = version_articles(
        [passage(1, "1.1 The \ufb02ag is shown."), passage(2, "1.1 The flag is shown.")]
    )
    assert [v.issues for v in vs] == [[1, 2]]


def _hashed(tmp_path, digest: str | None) -> Path:
    write_pdf(tmp_path / "a.pdf", [["1) GENERAL", "1.1 Text."]])
    entry = {
        "file": "a.pdf",
        "title": "D",
        "season": 2023,
        "event": None,
        "issue": 1,
        "effective_date": "2023-01-01",
    }
    if digest is not None:
        entry["sha256"] = digest
    write_manifest(tmp_path, [entry])
    return tmp_path


def test_a_pdf_whose_hash_differs_from_the_manifest_is_an_error(tmp_path):
    with pytest.raises(ValueError, match=r"a\.pdf: sha256"):
        parse_pdfs(_hashed(tmp_path, "0" * 64))


def test_a_matching_or_absent_hash_is_accepted(tmp_path):
    import hashlib

    write_pdf(tmp_path / "a.pdf", [["1) GENERAL", "1.1 Text."]])
    good = hashlib.sha256((tmp_path / "a.pdf").read_bytes()).hexdigest()
    assert parse_pdfs(_hashed(tmp_path, good)) and parse_pdfs(_hashed(tmp_path, None))

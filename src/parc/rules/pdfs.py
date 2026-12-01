"""Parse FIA PDFs into article passages and fold issues into article versions (Task A3).

Unit choice. A passage is the finest numbered unit the regulations are cited by:
a sub-article `N.M` (its lettered clauses `a)`, `b)` and deeper numbering stay inside its text), or a
top-level article `N)` that has no numbered sub-articles (the event notes use these) or has introductory
text before its first sub-article. This is what the plan's tests imply ("12.1", "30.5" and "24").

Time (M8): every date-time here is timezone-aware and held in UTC; `parse_pdfs` rejects a manifest
value that would be naive (see `_as_datetime`).
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NamedTuple

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict
from pypdf import PageObject, PdfReader
from pypdf.generic import ByteStringObject, ContentStream, NameObject

# pypdf's own font metrics (the class its text extraction uses); not re-exported by pypdf.generic.
from pypdf.generic._font import Font


class Passage(BaseModel):
    model_config = ConfigDict(frozen=True)

    doc: str
    article: str
    issue: int
    effective_date: AwareDatetime  # UTC (M8)
    season: int
    event: str | None
    page: int
    text: str
    heading: str = ""  # heading of the top-level article this passage sits under (may be empty)


class ArticleVersion(BaseModel):
    model_config = ConfigDict(frozen=True)

    doc: str
    article: str
    season: int
    event: str | None
    text: str
    valid_from: AwareDatetime  # UTC (M8)
    valid_to: AwareDatetime | None
    issues: list[int]
    issue_dates: dict[int, AwareDatetime]


_TOP = re.compile(r"^(\d{1,3})\)\s+(\S.*)$")  # "30) TYRES" (2022 to 2025 regulations, event notes)
_SUB = re.compile(r"^(\d{1,3})\.(\d{1,3})\s+\S")  # "30.5 Use of tyres"
_TOP_B = re.compile(
    r"^ARTICLE\s+([A-Z]\d{1,2})\s*:\s*(\S.*)$"
)  # "ARTICLE B1 : ..." (2026 Section B)
# "B1.1.4 A Competition ...". A lowercase word after the number is a wrapped cross-reference at the
# start of a line ("B5.9 will be followed."), not a new sub-article.
_SUB_B = re.compile(r"^([A-Z]\d{1,2}(?:\.\d{1,3}){1,3})\s+[^a-z\s]")
_APPENDIX = re.compile(
    r"^APPENDIX\s+(?:\S+\s*|[A-Z]\d+\s*:.*)$"
)  # "APPENDIX 1", "APPENDIX B5: ..."
# A contents line of the 2026 Section B: an article, sub-article, appendix or "Changes for 2027" line
# that ends in a page number.
_TOC_ENTRY = re.compile(
    r"^(?:ARTICLE\s+[A-Z]\d{1,2}\s*:|[A-Z]\d{1,2}(?:\.\d{1,3}){1,3}\s|APPENDIX\s+[A-Z]\d+\s*:"
    r"|Changes for \d{4}).*\s\d{1,3}$"
)
_COVER_TIME = re.compile(r"\bTime[\sÂ ï¿½]*:?[\sÂ ï¿½]*(\d{1,2}):(\d{2})\b")
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Contents pages come before the body: a page before the first body "ARTICLE B1" heading (one that
# is not itself a contents line) with any contents line is contents, and none of its lines is an
# article. From that heading on no page is contents, so a body line that happens to end in a number
# ("B5.3.3 ... 90") is kept.
_BODY_B1 = re.compile(r"^ARTICLE\s+B1\s*:")
# Section B appendices. "APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS" (B6 in Iss
# 4, B5 from Iss 6) repeats article numbers with the text for 2027 onwards: it and everything after
# it (it is the last appendix, and quotes other appendices) is cut. It is found by its title, not
# its number. Every other Section B appendix (definitions, parc ferme permitted works, podium
# ceremony, ...) is kept, its passages named "APPENDIX B2" (text before its first numbered item),
# "APPENDIX B2:7" (a numbered section "7. REPAIR ...") and "APPENDIX B2:7.1" (an item), so they
# never collide with article numbers (Appendix B2 numbers its items 1.1, 7.1, ...).
_APPENDIX_B = re.compile(r"^APPENDIX\s+([A-Z]\d+)\s*:\s*(\S.*)$")
_APPROVED_CHANGES = re.compile(
    r"APPROVED\s+CHANGES\s+TO\s+SECTION\s+[A-Z]\s+FOR\s+SUBSEQUENT\s+YEARS", re.IGNORECASE
)
_APX_TOP = re.compile(r"^(\d{1,2})\.\s+(\S.*)$")  # "7. REPAIR OF GENUINE ACCIDENT DAMAGE"
_APX_SUB = re.compile(r"^(\d{1,2})\.(\d{1,2})(?:\s|$)")  # "7.1 Damage ...", or "2.7" alone
_DIGITS = re.compile(r"\d+")
_SPACES = re.compile(r"[ \tÂ ï¿½]+")


def _as_datetime(value: object, cover_text: str, is_event: bool, file: str = "") -> datetime:
    """Manifest value to a timezone-aware UTC date-time (M8: naive date-times are rejected).

    Regulations: a date-only value (a YAML date or a quoted 'YYYY-MM-DD' string, handled the same
    way) is the start of that day in UTC, 00:00Z. The regulations carry no time of day. For a
    knowledge cut this is the least conservative choice, not the most: the issue is visible from
    00:00Z on its date, before it was in fact published that day (and, west of UTC, on the evening
    before, local time). A cut on the effective date itself may therefore see an issue that was not
    yet public. This is a known limit of date-only values, stated here, not changed.

    Event documents: the value must be a date-time with an offset (e.g. 2024-08-31T10:01+02:00),
    because the Race Director re-issues event notes within a day. A date-only value is an error,
    and so is a date-time without an offset. The cover's `Time hh:mm` is local time with no offset,
    so it cannot fix an instant; it is only looked for to make the error message precise.

    A date-time without an offset is rejected for every document. Values are returned in UTC.
    """
    if isinstance(value, str):
        text = value.strip()
        if _DATE_ONLY.match(text):
            value = date.fromisoformat(text)
        else:
            try:
                value = datetime.fromisoformat(text)
            except ValueError:
                raise ValueError(
                    f"{file}: effective_date {text!r} is not an ISO date-time"
                ) from None
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                f"{file}: effective_date {value.isoformat()} has no UTC offset; give a date-time "
                "with an offset, e.g. 2024-08-31T10:01+02:00 (naive date-times are rejected)"
            )
        return value.astimezone(UTC)
    if isinstance(value, date):
        if is_event:
            m = _COVER_TIME.search(cover_text)
            if m:
                raise ValueError(
                    f"{file}: event document has a date-only effective_date ({value}); the cover "
                    f"shows Time {int(m[1]):02d}:{m[2]} but the manifest gives no offset. Give the "
                    "date-time with its offset in the manifest, e.g. 2024-08-31T10:01+02:00"
                )
            raise ValueError(
                f"{file}: event document has a date-only effective_date ({value}) and no time; "
                "give the date-time with its offset in the manifest, e.g. 2024-08-31T10:01+02:00"
            )
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    raise ValueError(f"{file}: effective_date {value!r} is not a date or date-time")


# Struck-through (deleted) text.
#
# The FIA marks text deleted by an amendment as coloured text with a double strike through it. In
# the PDF the strike is not a font property: after each struck line the page draws thin filled
# bars across it, in a colour (red 0.753 0 0 in the 2025 regulations; pink 1 0 1 or dark red
# 0.75 0 0 in the 2022 to 2025 ones, whose covers explain the colours; light blue 0 0.69 0.94 in
# the 2024 event notes). A bar is either a `re` rectangle or a closed four-point path (`m l l l f`).
# Plain extraction keeps the struck words. A bar often covers only part of a text run (one Tj, TJ,
# ' or " operation): an old digit inside an article number, one word in a sentence. So the
# decision is made per glyph. Each glyph's position comes from the font's advance widths (pypdf's
# font metrics: /Widths, /W and /DW, or the standard-14 metrics) with the font size, character
# spacing Tc, word spacing Tw, horizontal scaling Tz, TJ adjustments and the text and current
# matrices. A glyph is *struck* when all hold:
#   1. a bar (height at most 1.5 pt, width at least 2 pt, in page space after the current
#      transformation matrix) is filled (f, f*, F, B, B*, b, b*) in a saturated colour: RGB
#      (rg, or sc/scn with three components) or CMYK (k, or sc/scn with four). Black, white, grey
#      and unset fills never strike (headings are underlined in black, table rules are black). A
#      path with a curve in it is a drawn shape, never a bar;
#   2. the glyph's horizontal centre lies within the bar's x-extent (exactly: no tolerance, so the
#      glyph just after a bar's end is never dropped);
#   3. the bar's centre lies between _STRIKE_Y_LO and _STRIKE_Y_HI of the glyph's font size above
#      its baseline, which is where the strike goes. An underline lies below the baseline, and an
#      underline of the line above lies more than one font size above, so neither is a strike. The
#      font size is the Tf size times the text and current matrix scales.
# Only struck glyphs are dropped; the rest of the run is kept. Coloured text with no bar through it
# (inserted or changed text, headings, links) is kept, and so is a bar that crosses no text. The two
# colour families of the 2026 documents (pink, and dark red or brown for notes) are handled by the
# same rule.
#
# Limit: the geometry cannot tell a deletion strike from any other thin saturated rule drawn
# through the middle of the letters (a pink 0.5 pt rule at 0.25 of the font size through
# "Monza 80 km/h" is dropped as struck). The FIA files draw no such rules: their coloured rules
# are underlines below the baseline (outside the band), and table and heading rules are black.
#
# The band. Measured over 13 corpus files (2023 to 2026 regulations and the 2024 Monza notes),
# every coloured thin bar over text sits at 0.11 to 0.18 (lower bar) or 0.28 to 0.39 (upper bar) of
# the font size above the baseline, or at -0.14 (a coloured underline). Nothing sits between 0.0
# and 0.11 or between 0.39 and 1.0. The old floor of 0.12 left lower bars at 0.11 to 0.12 to the
# upper bar alone; the floor is 0.08 so that either bar strikes on its own.
_STRIKE_MAX_HEIGHT = 1.5
_STRIKE_MIN_WIDTH = 2.0
_STRIKE_Y_LO = 0.08
_STRIKE_Y_HI = 0.45
_SHOW_OPS = {b"Tj", b"TJ", b"'", b'"'}
_FILL_OPS = {b"f", b"f*", b"F", b"B", b"B*", b"b", b"b*"}
_CURVE_OPS = {b"c", b"v", b"y"}
_POSITION_OPS = {b"BT", b"Td", b"TD", b"Tm", b"T*", b"'", b'"'}  # each sets the line start


def _is_strike_colour(c: object) -> bool:
    """A saturated fill: ('rgb', r, g, b) or ('cmyk', c, m, y, k). Never black, white or grey."""
    if not isinstance(c, tuple):
        return False
    if c[0] == "rgb":
        return max(c[1:]) >= 0.5 and max(c[1:]) - min(c[1:]) >= 0.4
    if c[0] == "cmyk":
        return max(c[1:4]) >= 0.5 and c[4] < 0.5
    return False


def _colour(args: list) -> object:
    try:
        v = tuple(float(a) for a in args)
    except (TypeError, ValueError):
        return None  # a pattern or named colour: never a strike
    return ("rgb", *v) if len(v) == 3 else ("cmyk", *v) if len(v) == 4 else None


class _Glyph(NamedTuple):
    show: int  # index into the scan's list of text-showing operations
    slot: int  # which string of the operation: the operand index (Tj, ', ") or the TJ array index
    offset: int  # byte offset of the glyph's code in that string
    nbytes: int
    cx: float  # page-space x of the glyph's horizontal centre
    y: float  # page-space y of its baseline
    size: float  # font size in page space
    run_x: float  # page-space x of the run's origin (kept for measurement scripts)


def _page_fonts(page: PageObject) -> dict[str, Font]:
    out: dict[str, Font] = {}
    try:
        fonts = page["/Resources"].get_object()["/Font"].get_object()
    except (KeyError, AttributeError, TypeError):
        return out
    for name, ref in fonts.items():
        try:
            out[str(name)] = Font.from_font_resource(ref.get_object())
        except Exception:  # noqa: BLE001 - an unreadable font only loses widths (default 500)
            continue
    return out


def _strike_scan(
    page: PageObject,
) -> tuple[list[tuple[float, float, float, float]], list[_Glyph], list[tuple[bytes, list]]]:
    """Run the page's content (already installed as /Contents) and return the strike-shaped bars
    (x0, x1, y0, y1), every shown glyph with its page position, and the shows (operator, operands)."""
    fonts = _page_fonts(page)
    gs: dict = {"fill": None, "font": None, "size": 0.0, "tc": 0.0, "tw": 0.0, "th": 1.0}
    stack: list[dict] = []
    adv = 0.0  # text-space advance since the line start (pypdf's tm is the line matrix)
    subpaths: list[list[tuple[float, float]]] = []  # points of the path being built, page space
    curved = False
    bars: list[tuple[float, float, float, float]] = []
    glyphs: list[_Glyph] = []
    shows: list[tuple[bytes, list]] = []

    def point(x: float, y: float, cm: list) -> tuple[float, float]:
        return (x * cm[0] + y * cm[2] + cm[4], x * cm[1] + y * cm[3] + cm[5])

    def show(op: bytes, args: list, cm: list, tm: list) -> None:
        nonlocal adv
        font: Font | None = gs["font"]
        tfs, th = gs["size"], gs["th"]
        nb = 2 if font is not None and font.sub_type == "Type0" else 1
        size = abs(tfs) * math.hypot(tm[2], tm[3]) * math.hypot(cm[2], cm[3])
        run_x = point(tm[4], tm[5], cm)[0]
        idx = len(shows)
        shows.append((op, args))
        if op == b"TJ":
            items = list(enumerate(args[0])) if args and isinstance(args[0], list) else []
        else:
            k = 2 if op == b'"' else 0
            items = [(k, args[k])] if len(args) > k else []
        widths = font.character_widths if font is not None else {}
        default = widths.get("default", 500) or 500
        for slot, item in items:
            if isinstance(item, bytes):
                for off in range(0, len(item) - nb + 1, nb):
                    code = int.from_bytes(item[off : off + nb], "big")
                    w0 = float(widths.get(chr(code), default)) / 1000.0
                    tx = adv + w0 * tfs * th / 2
                    cx, y = point(tx * tm[0] + tm[4], tx * tm[1] + tm[5], cm)
                    glyphs.append(_Glyph(idx, slot, off, nb, cx, y, size, run_x))
                    space = gs["tw"] if nb == 1 and code == 32 else 0.0
                    adv += (w0 * tfs + gs["tc"] + space) * th
            elif isinstance(item, (int, float)):
                adv -= float(item) / 1000.0 * tfs * th

    def visit(op: bytes, args: list, cm: list, tm: list) -> None:
        # Called after pypdf has applied the operation, so tm is already moved by T*, ' and ".
        nonlocal adv, subpaths, curved
        if op in _POSITION_OPS:
            adv = 0.0
        if op == b"q":
            stack.append(dict(gs))
        elif op == b"Q":
            if stack:
                gs.update(stack.pop())
        elif op in (b"rg", b"k", b"sc", b"scn"):
            gs["fill"] = _colour(args)
        elif op in (b"g", b"cs"):
            gs["fill"] = None  # grey, or a colour space chosen before its values: never a strike
        elif op == b"Tf":
            gs["font"] = fonts.get(str(args[0]))
            gs["size"] = float(args[1])
        elif op == b"Tc":
            gs["tc"] = float(args[0])
        elif op == b"Tw":
            gs["tw"] = float(args[0])
        elif op == b"Tz":
            gs["th"] = float(args[0]) / 100.0
        elif op == b"re":
            x, y, w, h = (float(a) for a in args)
            subpaths.append([point(x, y, cm), point(x + w, y + h, cm)])
        elif op == b"m":
            subpaths.append([point(float(args[0]), float(args[1]), cm)])
        elif op == b"l" and subpaths:
            subpaths[-1].append(point(float(args[0]), float(args[1]), cm))
        elif op in _CURVE_OPS:
            curved = True  # a drawn shape, not a bar
        elif op in _FILL_OPS:
            if _is_strike_colour(gs["fill"]) and not curved:
                for pts in subpaths:
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    if (
                        max(ys) - min(ys) <= _STRIKE_MAX_HEIGHT
                        and max(xs) - min(xs) >= _STRIKE_MIN_WIDTH
                    ):
                        bars.append((min(xs), max(xs), min(ys), max(ys)))
            subpaths, curved = [], False
        elif op in (b"n", b"S", b"s"):
            subpaths, curved = [], False
        if op == b'"' and len(args) >= 3:
            gs["tw"], gs["tc"] = float(args[0]), float(args[1])
        if op in _SHOW_OPS:
            show(op, args, cm, tm)

    page.extract_text(visitor_operand_after=visit)
    return bars, glyphs, shows


def _glyph_struck(g: _Glyph, bars: list[tuple[float, float, float, float]]) -> bool:
    return any(
        x0 <= g.cx <= x1 and _STRIKE_Y_LO * g.size <= (y0 + y1) / 2 - g.y <= _STRIKE_Y_HI * g.size
        for x0, x1, y0, y1 in bars
    )


def _page_text(page: PageObject, reader: PdfReader) -> str:
    """The page's text with struck (deleted) glyphs removed (rule above)."""
    contents = page.get_contents()
    if contents is not None:
        stream = ContentStream(contents, reader, "bytes")
        # A strike is a thin filled bar, so a page with no fill operation has none: skip the pass.
        if any(op in _FILL_OPS for _, op in stream.operations):
            page[NameObject("/Contents")] = stream  # extract_text then uses these very operands
            bars, glyphs, shows = _strike_scan(page)
            struck: dict[tuple[int, int], set[int]] = defaultdict(set)
            for g in glyphs:
                if bars and _glyph_struck(g, bars):
                    struck[(g.show, g.slot)].add(g.offset)
            if struck:
                _drop_glyphs(stream, glyphs, shows, struck)
    return page.extract_text() or ""


def _drop_glyphs(
    stream: ContentStream,
    glyphs: list[_Glyph],
    shows: list[tuple[bytes, list]],
    struck: dict[tuple[int, int], set[int]],
) -> None:
    """Remove struck glyph codes from their strings. A Tj or TJ left with no glyph is removed; a '
    or " keeps its (now empty) string, because it also moves to the next line."""
    nbytes = {(g.show, g.slot): g.nbytes for g in glyphs}
    emptied: set[int] = set()
    for idx in {s for s, _ in struck}:
        op, args = shows[idx]
        container = args[0] if op == b"TJ" else args
        for slot, item in enumerate(container):
            if not isinstance(item, bytes):
                continue
            drop = struck.get((idx, slot), set())
            if drop:
                nb = nbytes[(idx, slot)]
                container[slot] = ByteStringObject(
                    b"".join(item[i : i + nb] for i in range(0, len(item), nb) if i not in drop)
                )
        if op in (b"Tj", b"TJ") and not any(isinstance(it, bytes) and it for it in container):
            emptied.add(id(args))
    if emptied:
        stream.operations = [(a, o) for a, o in stream.operations if id(a) not in emptied]


def _page_lines(reader: PdfReader) -> list[list[str]]:
    """Each page's text lines: struck glyphs removed, compatibility characters folded (NFKC turns
    the ligatures U+FB00 to U+FB06 into their letters), runs of spaces made one."""
    pages = []
    for page in reader.pages:
        raw = unicodedata.normalize("NFKC", _page_text(page, reader))
        pages.append([_SPACES.sub(" ", ln).strip() for ln in raw.splitlines() if ln.strip()])
    return pages


def _is_structural(ln: str) -> bool:
    """An article number or a heading: never a header or footer, however often its shape repeats."""
    return any(r.match(ln) for r in (_TOP, _SUB, _TOP_B, _SUB_B, _APPENDIX))


def _strip_repeats(pages: list[list[str]]) -> list[list[str]]:
    """Drop lines whose digit-normalised form is on at least half the pages (headers, footers, page
    numbers). Never applied to an article-number or heading line ("1.5 Not used." to "1.11 Not
    used." share one form). Under three pages, 'half the pages' is one or two, so the frequency rule
    is not used: a single page is kept whole, and on two pages only a page's first or last line
    whose form is on both pages (the header or footer position) is dropped."""
    if len(pages) < 2:
        return pages

    def key(ln: str) -> str:
        return _DIGITS.sub("0", ln)

    if len(pages) == 2:
        edges = [{key(ln) for ln in (lines[:1] + lines[-1:])} for lines in pages]
        both = edges[0] & edges[1]
        return [
            [
                ln
                for j, ln in enumerate(lines)
                if _is_structural(ln) or not (j in (0, len(lines) - 1) and key(ln) in both)
            ]
            for lines in pages
        ]
    seen: dict[str, int] = defaultdict(int)
    for lines in pages:
        for k in {key(ln) for ln in lines}:
            seen[k] += 1
    limit = max(2, len(pages) / 2)
    return [[ln for ln in lines if _is_structural(ln) or seen[key(ln)] < limit] for lines in pages]


def _split_articles(pages: list[list[str]]) -> list[tuple[str, int, str, str]]:
    """Return (article id, first page, heading, text) in document order."""
    out: list[tuple[str, int, str, str]] = []
    top: str | None = None  # id of the current top-level article
    last_sub = 0
    seen: set[str] = set()
    heading = ""
    cur: dict | None = None
    apx: str | None = None  # the kept Section B appendix being read ("B2"); no article starts there
    apx_top = apx_sub = 0
    body = next(
        (
            i
            for i, lines in enumerate(pages)
            if any(_BODY_B1.match(ln) and not _TOC_ENTRY.match(ln) for ln in lines)
        ),
        0,
    )

    def close() -> None:
        nonlocal cur
        if cur is not None:
            text = "\n".join(cur["lines"]).strip()
            if text and (
                cur["sub"] or len(cur["lines"]) > 1
            ):  # a bare top-level heading has nothing to cite
                out.append((cur["id"], cur["page"], cur["heading"], text))
        cur = None

    def start(art: str, pno: int, ln: str, sub: bool) -> None:
        nonlocal cur
        close()
        seen.add(art)
        cur = {"id": art, "page": pno, "heading": heading, "lines": [ln], "sub": sub}

    def add(ln: str) -> None:
        if cur is None:
            return
        if cur.get("hyphen"):
            cur["lines"][-1] = cur["lines"][-1][:-1] + ln  # page-break hyphenation: "yel-" + "low"
            cur["hyphen"] = False
        else:
            cur["lines"].append(ln)

    for pno, lines in enumerate(pages, start=1):
        if pno - 1 < body and any(_TOC_ENTRY.match(ln) for ln in lines):
            close()  # a contents page (before the body)
            continue
        for ln in lines:
            m_apx = _APPENDIX_B.match(ln)
            if m_apx and _APPROVED_CHANGES.search(m_apx[2]):
                close()  # approved changes for later years, and everything after it: cut
                return out
            if m_apx and f"APPENDIX {m_apx[1]}" not in seen:
                apx, apx_top, apx_sub, heading = m_apx[1], 0, 0, m_apx[2].strip()
                start(f"APPENDIX {apx}", pno, ln, False)
                continue
            if apx is not None:
                m_at, m_as = _APX_TOP.match(ln), _APX_SUB.match(ln)
                if m_as and int(m_as[1]) == apx_top and int(m_as[2]) > apx_sub:
                    apx_sub = int(m_as[2])
                    start(f"APPENDIX {apx}:{apx_top}.{apx_sub}", pno, ln, True)
                elif m_at and int(m_at[1]) > apx_top:
                    apx_top, apx_sub = int(m_at[1]), 0
                    start(f"APPENDIX {apx}:{apx_top}", pno, ln, False)
                elif cur is not None:
                    add(ln)
                continue
            m_top, m_sub = _TOP.match(ln), _SUB.match(ln)
            m_topb, m_subb = _TOP_B.match(ln), _SUB_B.match(ln)
            if m_top and (top is None or not top[0].isalpha() and int(m_top[1]) > int(top)):
                top, last_sub, heading = m_top[1], 0, m_top[2].strip()
                start(top, pno, ln, False)
            elif m_topb and m_topb[1] not in seen:
                top, last_sub, heading = m_topb[1], 0, m_topb[2].strip()
                start(top, pno, ln, False)
            elif (
                m_sub
                and top
                and not top[0].isalpha()
                and int(m_sub[1]) == int(top)
                and int(m_sub[2]) > last_sub
            ):
                last_sub = int(m_sub[2])
                start(f"{top}.{last_sub}", pno, ln, True)
            elif (
                m_subb
                and top
                and top[0].isalpha()
                and m_subb[1].startswith(top + ".")
                and m_subb[1] not in seen
            ):
                start(m_subb[1], pno, ln, True)
            elif _APPENDIX.match(ln):
                close()  # appendices are not articles; do not let them run into the last article
            elif cur is not None:
                add(ln)
        # a page ending in "word-" followed by a page starting with a lowercase letter: join across the break
        if cur is not None:
            cur["hyphen"] = cur["lines"][-1].endswith("-") and _next_starts_lower(pages, pno)
    close()
    return out


def _next_starts_lower(pages: list[list[str]], pno: int) -> bool:
    for lines in pages[pno:]:
        if lines:
            return lines[0][:1].islower()
    return False


def parse_pdfs(root: Path) -> list[Passage]:
    root = Path(root)
    manifest = yaml.safe_load((root / "manifest.yaml").read_text(encoding="utf-8"))["documents"]
    passages: list[Passage] = []
    for entry in manifest:
        path = root / entry["file"]
        want = entry.get("sha256")  # optional: an entry without one is not checked
        if want:
            got = hashlib.sha256(path.read_bytes()).hexdigest()
            if got != str(want).lower():
                raise ValueError(
                    f"{entry['file']}: sha256 {got} does not match the manifest's {want}"
                )
        reader = PdfReader(path)
        pages = _page_lines(reader)
        cover = "\n".join(pages[0]) if pages else ""
        when = _as_datetime(
            entry["effective_date"], cover, bool(entry.get("event")), str(entry["file"])
        )
        pages = _strip_repeats(pages)
        found = _split_articles(pages)
        if not found:
            raise ValueError(
                f"{entry['file']}: no article passages found (an empty or unreadable document, or "
                "one whose numbering the parser does not know)"
            )
        for art, page, heading, text in found:
            passages.append(
                Passage(
                    doc=entry["title"],
                    article=art,
                    issue=int(entry["issue"]),
                    effective_date=when,
                    season=int(entry["season"]),
                    event=entry.get("event"),
                    page=page,
                    text=text,
                    heading=heading,
                )
            )
    return passages


_HYPHEN_WRAP = re.compile(r"(?<=[A-Za-z])-\s*(?=[a-z])")


def _norm(text: str) -> str:
    """Comparison key: NFKC-folded (as `_page_lines` does), wrap hyphenation and all whitespace
    removed (PDF extraction splits words at random)."""
    return "".join(_HYPHEN_WRAP.sub("", unicodedata.normalize("NFKC", text)).split())


def _fold_group(
    doc: str, season: int, event: str | None, ps: list[Passage]
) -> list[ArticleVersion]:
    issues: dict[int, datetime] = {}
    by_issue: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for p in ps:
        issues[p.issue] = p.effective_date
        by_issue[p.issue][p.article].append(p.text)
    order = sorted(
        issues, key=lambda i: (issues[i], i)
    )  # date-time first; the label only breaks exact ties
    open_: dict[str, dict] = {}
    done: list[ArticleVersion] = []

    def close(art: str, at: datetime | None) -> None:
        cur = open_.pop(art)
        done.append(
            ArticleVersion(
                doc=doc,
                article=art,
                season=season,
                event=event,
                text=cur["text"],
                valid_from=cur["from"],
                valid_to=at,
                issues=cur["issues"],
                issue_dates={i: issues[i] for i in cur["issues"]},
            )
        )

    for iss in order:
        now = by_issue[iss]
        for art in [a for a in open_ if a not in now]:
            close(art, issues[iss])  # removed in this issue
        for art, texts in now.items():
            text = "\n".join(texts)
            cur = open_.get(art)
            if cur is not None and cur["key"] == _norm(text):
                cur["issues"].append(iss)
                continue
            if cur is not None:
                close(art, issues[iss])  # changed in this issue
            open_[art] = {"text": text, "key": _norm(text), "from": issues[iss], "issues": [iss]}
    for art in list(open_):
        close(art, None)
    return done


def version_articles(passages: list[Passage]) -> list[ArticleVersion]:
    groups: dict[tuple[str, int, str | None], list[Passage]] = defaultdict(list)
    for p in passages:
        groups[(p.doc, p.season, p.event)].append(p)
    versions = [
        v
        for (doc, season, event), ps in groups.items()
        for v in _fold_group(doc, season, event, ps)
    ]
    return sorted(versions, key=lambda v: (v.doc, v.season, v.event or "", v.valid_from, v.article))

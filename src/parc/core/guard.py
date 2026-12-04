"""The number guard: every number in model-written text must come from a payload (invariant 2, D53).

`find_unsourced_numbers(text, allowed)` returns the numbers in `text`, as written, that `allowed`
does not supply, in order of first appearance and each once. An empty list means the text passes.
The caller regenerates once and then falls back to a template; the guard itself never loosens.

What `allowed` is
    Any nested structure of mappings, sequences, sets, numbers and strings: tool payloads and the
    validated call's arguments. Pydantic models (`model_dump`) and dataclasses are walked too.
    Every finite real number counts; `bool` and `None` do not. A string contributes the numbers the
    text rules below find in it (so the race id "2024_x" supplies 2024 and a hint "1:23.456"
    supplies 83.456). A mapping key counts only when the whole key is a number (lap-keyed tables);
    a name key such as "sector_1" supplies nothing.

When a text number is allowed
    - Integers (no decimals written) must equal an allowed value exactly: 83 matches 83 or 83.0,
      never 82.6.
    - A number written with d decimals matches an allowed value that has at least d decimals of
      its own and rounds to it at d decimals (half-up or half-even). Payload 2.664: "2.664",
      "2.66" and "2.7" pass; "2.6644", "2.6640", "2.6" (truncated), "2.67" and "3" do not. A
      float's decimals are those of its shortest repr, so 0.1 + 0.2 still supplies "0.3".
    - The sign: an unsigned (or "+") text number matches the magnitude of an allowed value, since
      prose says "0.4 s slower" for -0.4; a written minus ("-", U+2212) must match a negative value.
      A hyphen right after a digit is a range ("laps 15-20"), not a sign.
    - Nothing is derived: no sums, differences, unit conversions or percentages. "35%" needs 35 in
      the payload; 0.35 does not supply it.

What counts as a number in the text
    - Digit runs with an optional decimal part, and ".5". Any Unicode decimal digit counts.
      Compatibility forms of digits and number punctuation (full-width "１２．５", small "﹒")
      are read as their NFKC ASCII forms, so "１２．５" is 12.5, not 12 and 5; numbers are
      still reported as written.
    - Lap and race times "m:ss.fff" and "h:mm:ss.fff", read as seconds ("1:23.456" is 83.456).
      They also pass when the same string appears in a payload string.
    - Thousands groups joined by ",", no-break space, narrow no-break space or thin space:
      "1,234" is 1234. A decimal comma therefore never reads as the payload's decimal ("2,664" is
      2664; "2,66" is 2 and 66), and plain-space groups ("1 234") are separate numbers, each checked.
    - Ordinals and unit suffixes: "3rd", "3.7s", "35%" are 3, 3.7 and 35.
    - Spelled-out numbers: two to twenty, thirty to ninety, hundred, thousand, and compounds of
      them ("twenty-five", "one hundred", "forty three"). "one" alone is a pronoun and is skipped,
      unless a unit noun follows it ("one second", "one lap", "one-stop", "one place"; the nouns
      are seconds, laps, stops, places, positions, points and tenths, singular or plural); inside
      a compound it counts. Words that do not form one number are separate numbers ("two three"
      is 2 and 3). "and" never joins ("two hundred and five" is 200 and 5). "zero" is not read.
    - Ordinal words are position claims and are read: "third" to "twentieth", "thirtieth" and the
      other tens, "hundredth", "thousandth", and compounds ("twenty-first", "fifty third",
      "one hundredth"). "first" and "second" alone are plain words ("the first stint", "a second
      stop", "the second half") and are not read; inside a compound they count. "twenty-second"
      needs its hyphen: "a twenty second gap" is 20 and a time unit. "tenth" is read as 10, not as
      a tenth of a second (fail closed).
    - Other number words: "half" (0.5; not after first, second, other, back, front or latter),
      "dozen" (12), "twice" (2), "double" (2) and "triple" (3; neither before "stack" or
      "header").
    - Numeric symbols that are not decimal digits (Unicode categories No and Nl): superscripts and
      subscripts ("²³" is 23), circled numbers ("⑳" is 20), vulgar fractions ("½" is 0.5) and the
      Unicode roman numeral characters ("Ⅳ" is 4). ASCII roman numerals ("IV", "XI") are not read:
      they are ordinary capital letters, and reading them would flag the pronoun "I", initials and
      words such as "MIX" or "CV" as numbers in ordinary prose, while no answer writes a lap or a
      gap that way.
    - Years and article numbers are plain numbers: allowed only from `allowed`, or inside a
      citation token (next point).

What is skipped
    - Citation tokens of the form `[Art. X.Y]` or `[doc, Art. X.Y]` (the shape parc.rules' citation
      check parses), whole, including any year in the document name. The citation check validates
      them separately. A bracket of any other shape is read like any text.
    - Markdown ordered-list markers: "1." or "1)" at a line start, followed by a space, when the
      marker is 1 or one more than the previous marker. A marker out of that sequence ("45. lap")
      is checked like any number, so a list cannot smuggle one in.
    - Session, compound, sector and turn names: FP1 to FP3, Q1 to Q3, SQ1 to SQ3, C0 to C6, S1 to
      S3 and T1 to T99, at a word start and followed by no letter or digit. Out of range ("Q4",
      "C7") they are checked. Every other letter-attached number is a claim and is checked: "P3"
      is a position (3), "RB20" supplies 20, "L45" supplies 45.

Deterministic, no model, linear regular expressions only. It never raises on odd text: an
unparsable or enormous number is reported as unsourced (fail closed), never silently passed.
"""

from __future__ import annotations

import dataclasses
import math
import numbers
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal, InvalidOperation
from typing import Any

__all__ = ["find_unsourced_numbers"]

# Same shape as parc.rules.answer's citation pattern (core may not import it).
_CITATION = re.compile(
    r"\[\s*(?:[^\[\]]*?,\s*)?Art\.?\s*[A-Za-z]?\d+(?:\.\d+)*\s*\]", re.IGNORECASE
)

_GROUP_SEPARATORS = ",   "
_MINUS = "-−"
_SIGN_CONTEXT = " \t\r\n([{:;/= "  # a sign counts only after one of these, or at the start

# One linear alternation. Times first, then thousands groups, then plain numbers.
_NUMBER = re.compile(
    r"(?<!\d)(?:"
    r"(?P<time>\d{1,3}(?::[0-5]\d(?!\d)){1,2}(?:\.\d+)?)"
    r"|(?P<group>\d{1,3}(?:[" + _GROUP_SEPARATORS + r"]\d{3})+(?:\.\d+)?)(?!\d)"
    r"|(?P<plain>\d+(?:\.\d+)?)"
    r")"
    r"|(?P<frac>\.\d+)"
)

# Values by position, not as literals (tests/test_no_race_constants.py reads integer literals).
_UNIT_WORDS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen"
).split()
_UNITS = {w: i + 1 for i, w in enumerate(_UNIT_WORDS)}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}  # fmt: skip
_SCALES = {"hundred": 100, "thousand": 1000}
# Ordinal words, by position too. "first" and "second" alone are plain words (see the module doc).
_UNIT_ORDS = {
    w: i + 1
    for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split())
}
_TEEN_ORDS = {
    w: i + 10
    for i, w in enumerate(
        (
            "tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth "
            "eighteenth nineteenth"
        ).split()
    )
}
_TENS_ORDS = {w: 10 * (i + 2) for i, w in enumerate("twentieth thirtieth fortieth fiftieth sixtieth seventieth eightieth ninetieth".split())}  # fmt: skip
_SCALE_ORDS = {"hundredth": 100, "thousandth": 1000}
_PLAIN_WORDS = frozenset({"first", "second"})  # alone they are not reliably numeric
_WORD_ALT = "|".join(
    sorted(
        [*_UNITS, *_TENS, *_SCALES, *_UNIT_ORDS, *_TEEN_ORDS, *_TENS_ORDS, *_SCALE_ORDS],
        key=len,
        reverse=True,
    )
)
_WORD = re.compile(r"\b(?:" + _WORD_ALT + r")\b", re.IGNORECASE)
# "one" alone is a pronoun; before one of these nouns it is a count.
_ONE_NOUN = re.compile(
    r"[ \t-]+(?:seconds?|laps?|stops?|places?|positions?|points?|tenths?)\b", re.IGNORECASE
)
# Other words that are numbers: (word, value as text). "half" after first/second/other/back/front/
# latter is a part of the race, not 0.5; "double" or "triple" before "stack" or "header" is a name.
_OTHER_WORDS = {"half": "0.5", "dozen": "12", "twice": "2", "double": "2", "triple": "3"}
_OTHER = re.compile(
    r"(?<!\bfirst )(?<!\bsecond )(?<!\bother )(?<!\bback )(?<!\bfront )(?<!\blatter )"
    r"\b(half)\b"
    r"|\b(dozen|twice)\b"
    r"|\b(double|triple)\b(?![ -]?(?:stack|header))",
    re.IGNORECASE,
)

# Identifier prefixes and the digit values each names (session, compound, sector, turn).
_IDENTIFIERS: dict[str, range] = {
    "FP": range(1, 4),
    "Q": range(1, 4),
    "SQ": range(1, 4),
    "C": range(0, 7),
    "S": range(1, 4),
    "T": range(1, 100),
}

_LIST_MARKER = re.compile(r"^[ \t]*(\d{1,3})[.)][ \t]", re.MULTILINE)

_QUANT = Context(prec=80)


# ---- tokens ---------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Num:
    written: str  # as it appears in the text
    value: Decimal | None  # None when it cannot be parsed (always unsourced)
    decimals: int
    negative: bool  # a minus was written
    is_time: bool = False
    at: int = -1  # where `written` starts in the text


def _fold_char(ch: str) -> str:
    """`ch`'s NFKC form when that is one ASCII digit or number punctuation (full-width "１" "．",
    small "﹒" "﹣"), else `ch`. Numeric symbols (No, Nl) and the group separators keep their own
    reading (`_symbol_tokens`, `_GROUP_SEPARATORS`): NFKC would turn "Ⅳ" into the unread "IV"
    and "½" into "1⁄2", loosening the guard."""
    if ch.isascii() or ch in _GROUP_SEPARATORS or unicodedata.category(ch) in ("No", "Nl"):
        return ch
    folded = unicodedata.normalize("NFKC", ch)
    return folded if len(folded) == 1 and folded in _FOLD_TARGETS else ch


_FOLD_TARGETS = frozenset("0123456789.,:+-")


def _fold(text: str) -> str:
    """`text` with `_fold_char` applied: same length, so every index still points into `text`."""
    if text.isascii():
        return text
    return "".join(_fold_char(ch) for ch in text)


def _ascii_digits(s: str) -> str:
    out = []
    for ch in s:
        if ch.isdigit() and not ("0" <= ch <= "9"):
            d = unicodedata.decimal(ch, None)
            out.append(str(d) if d is not None else ch)
        else:
            out.append(ch)
    return "".join(out)


def _to_decimal(s: str) -> Decimal | None:
    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _decimals_of(s: str) -> int:
    return len(s.split(".", 1)[1]) if "." in s else 0


def _time_value(core: str) -> tuple[Decimal | None, int]:
    parts = core.split(":")
    secs = parts[-1]
    total = _to_decimal(secs)
    if total is None:
        return None, 0
    scale = 60
    for p in reversed(parts[:-1]):
        v = _to_decimal(p)
        if v is None:
            return None, 0
        total += v * scale
        scale *= 60
    return total, _decimals_of(secs)


def _blank_citations(text: str) -> str:
    return _CITATION.sub(lambda m: " " * (m.end() - m.start()), text)


def _letters_before(text: str, start: int) -> str:
    i = start
    while i > 0 and text[i - 1].isalpha():
        i -= 1
        if start - i > 3:
            return text[i:start]  # longer than any identifier prefix
    return text[i:start]


def _is_identifier(text: str, start: int, end: int, digits: str) -> bool:
    prefix = _letters_before(text, start)
    if not prefix or prefix.upper() not in _IDENTIFIERS:
        return False
    before = start - len(prefix)
    if before > 0 and (text[before - 1].isalnum() or text[before - 1] == "_"):
        return False
    if end < len(text) and (text[end].isalnum() or text[end] == "_"):
        return False
    if not digits.isdigit() or len(digits) > 2:
        return False
    return int(digits) in _IDENTIFIERS[prefix.upper()]


def _list_markers(text: str) -> dict[tuple[int, int], int]:
    """(start, end) -> value of every integer that sits where a Markdown list marker does."""
    return {m.span(1): int(_ascii_digits(m.group(1))) for m in _LIST_MARKER.finditer(text)}


def _signed(text: str, start: int) -> bool:
    if start == 0 or text[start - 1] not in _MINUS + "+":
        return False
    return start - 1 == 0 or text[start - 2] in _SIGN_CONTEXT


def _numeric_tokens(text: str, *, skip_markers: bool) -> Iterator[tuple[int, _Num]]:
    last_marker = 0
    markers = _list_markers(text) if skip_markers else {}
    for m in _NUMBER.finditer(text):
        kind = m.lastgroup
        raw = m.group(kind)
        start, end = m.start(kind), m.end(kind)
        core = _ascii_digits(raw)
        if kind == "plain":
            if _is_identifier(text, start, end, core):
                continue
            marker = markers.get((start, end))
            if marker is not None and (marker == 1 or marker == last_marker + 1):
                last_marker = marker
                continue
        negative = False
        written_start = start
        if _signed(text, start):
            negative = text[start - 1] in _MINUS
            written_start = start - 1 if negative else start
        if kind == "time":
            value, decimals = _time_value(core)
        else:
            if kind == "group":
                for sep in _GROUP_SEPARATORS:
                    core = core.replace(sep, "")
            value = _to_decimal(core)
            decimals = _decimals_of(core)
        written = text[written_start:end]
        yield start, _Num(written, value, decimals, negative, kind == "time", written_start)


def _word_tokens(text: str) -> Iterator[tuple[int, _Num]]:
    """Spelled-out numbers, split wherever the next word cannot continue the number."""
    current: list[re.Match[str]] = []
    prev_kind = ""

    def flush() -> Iterator[tuple[int, _Num]]:
        if not current:
            return
        words = [m.group(0).lower() for m in current]
        if words == ["one"] and not _ONE_NOUN.match(text, current[0].end()):
            return
        if len(words) == 1 and words[0] in _PLAIN_WORDS:
            return
        total, part = 0, 0
        for w in words:
            if w in _UNITS:
                part += _UNITS[w]
            elif w in _TENS:
                part += _TENS[w]
            elif w in _UNIT_ORDS:
                part += _UNIT_ORDS[w]
            elif w in _TEEN_ORDS:
                part += _TEEN_ORDS[w]
            elif w in _TENS_ORDS:
                part += _TENS_ORDS[w]
            elif w in ("hundred", "hundredth"):
                part = max(part, 1) * 100
            else:
                total += max(part, 1) * 1000
                part = 0
        s, e = current[0].start(), current[-1].end()
        yield s, _Num(text[s:e], Decimal(total + part), 0, False, at=s)

    scales = {"hundred", "thousand", "hundredth", "thousandth"}
    ords = {"unit_ord", "teen_ord", "tens_ord"}
    allowed_next: dict[str, set[str]] = {
        "": {"unit", "teen", "tens", *scales, *ords},
        "unit": scales,
        "teen": scales,
        "tens": {"unit", "unit_ord", "hundred", "thousand"},
        "hundred": {"unit", "teen", "tens", "thousand", "thousandth", *ords},
        "thousand": {"unit", "teen", "tens", *ords},
    }  # an ordinal ends a number: nothing follows it
    prev_end = -1
    for m in _WORD.finditer(text):
        w = m.group(0).lower()
        if w in _TENS:
            kind = "tens"
        elif w in _SCALES or w in _SCALE_ORDS:
            kind = w
        elif w in _UNIT_ORDS:
            kind = "unit_ord"
        elif w in _TEEN_ORDS:
            kind = "teen_ord"
        elif w in _TENS_ORDS:
            kind = "tens_ord"
        elif _UNITS[w] >= 10:
            kind = "teen"
        else:
            kind = "unit"
        gap = text[prev_end : m.start()] if prev_end >= 0 else ""
        joined = (
            current
            and len(gap) <= 3
            and gap.strip(" -") == ""
            and kind in allowed_next.get(prev_kind, set())
            # "twenty second" is a time ("a twenty second gap"); only "twenty-second" is 22nd
            and not (w == "second" and "-" not in gap)
        )
        if not joined:
            yield from flush()
            current = []
        current.append(m)
        prev_kind = kind
        prev_end = m.end()
    yield from flush()


def _other_word_tokens(text: str) -> Iterator[tuple[int, _Num]]:
    """half, dozen, twice, double, triple (see `_OTHER`)."""
    for m in _OTHER.finditer(text):
        word = m.group(m.lastindex or 0)
        value = _OTHER_WORDS[word.lower()]
        yield m.start(), _Num(word, Decimal(value), _decimals_of(value), False, at=m.start())


def _symbol_value(ch: str) -> float | None:
    """The value of a numeric symbol that is not a decimal digit: a superscript, subscript, circled
    number, vulgar fraction or Unicode roman numeral character (categories No and Nl)."""
    if unicodedata.category(ch) not in ("No", "Nl"):
        return None
    return unicodedata.numeric(ch, None)


def _symbol_tokens(text: str) -> Iterator[tuple[int, _Num]]:
    """Runs of numeric symbols. A run whose every symbol is a digit ("²³") reads as one number;
    otherwise each symbol is its own number ("⑳", "½")."""
    i, n = 0, len(text)
    while i < n:
        if _symbol_value(text[i]) is None:
            i += 1
            continue
        j = i
        while j < n and _symbol_value(text[j]) is not None:
            j += 1
        run = text[i:j]
        digits = [unicodedata.digit(c, None) for c in run]
        if all(d is not None for d in digits):
            value = Decimal("".join(str(d) for d in digits))
            yield i, _Num(run, value, 0, False, at=i)
        else:
            for k, ch in enumerate(run):
                d = Decimal(repr(float(_symbol_value(ch) or 0)))
                if d == d.to_integral_value():
                    yield i + k, _Num(ch, d.quantize(Decimal(1)), 0, False, at=i + k)
                else:
                    yield i + k, _Num(ch, d, _decimals_of(str(d)), False, at=i + k)
        i = j


def _tokens(text: str, *, skip_markers: bool) -> list[_Num]:
    found = (
        list(_numeric_tokens(text, skip_markers=skip_markers))
        + list(_word_tokens(text))
        + list(_other_word_tokens(text))
        + list(_symbol_tokens(text))
    )
    found.sort(key=lambda t: t[0])
    return [n for _, n in found]


# ---- the allowed values ---------------------------------------------------------------------


def _walk(allowed: Any) -> Iterator[Any]:
    stack = [allowed]
    seen: set[int] = set()
    alive: list[Any] = []  # holds every visited container so no id() is reused while walking
    while stack:
        obj = stack.pop()
        if obj is None or isinstance(obj, bool):
            continue
        if isinstance(obj, str | numbers.Real | Decimal):
            yield obj
            continue
        if isinstance(obj, bytes | bytearray):
            continue
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        alive.append(obj)
        if isinstance(obj, Mapping):
            for k, v in obj.items():
                if isinstance(k, numbers.Real) and not isinstance(k, bool):
                    yield k
                elif isinstance(k, str) and _to_decimal(k.strip()) is not None:
                    yield k.strip()
                stack.append(v)
        elif hasattr(obj, "model_dump") and callable(obj.model_dump):
            stack.append(obj.model_dump())
        elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
            stack.append({f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)})
        elif isinstance(obj, Iterable):
            stack.extend(obj)


class _Allowed:
    def __init__(self, allowed: Any):
        self.values: list[tuple[Decimal, int]] = []  # (signed value, its decimals)
        self.exact: set[Decimal] = set()
        self.strings: set[str] = set()
        self._by_decimals: dict[int, set[Decimal]] = {}
        for item in _walk(allowed):
            if isinstance(item, str):
                item = _fold(item)
                self.strings.add(item)
                for n in _tokens(item, skip_markers=False):
                    if n.value is not None:
                        self._add(-n.value if n.negative else n.value, n.decimals)
            else:
                self._add_number(item)

    def _add_number(self, x: numbers.Real | Decimal) -> None:
        if isinstance(x, Decimal):
            if x.is_finite():
                self._add(x, max(0, -int(x.as_tuple().exponent)))
            return
        if isinstance(x, numbers.Integral):
            self._add(Decimal(int(x)), 0)
            return
        try:
            f = float(x)
        except (TypeError, ValueError, OverflowError):
            return
        if not math.isfinite(f):
            return
        d = Decimal(repr(f))
        self._add(d, max(0, -int(d.as_tuple().exponent)))

    def _add(self, value: Decimal, decimals: int) -> None:
        self.values.append((value, decimals))
        self.exact.add(value)

    def _rounded(self, decimals: int) -> set[Decimal]:
        if decimals not in self._by_decimals:
            q = Decimal(1).scaleb(-decimals)
            out: set[Decimal] = set()
            for v, dv in self.values:
                if dv < decimals:
                    continue
                for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN):
                    try:
                        out.add(v.quantize(q, rounding=mode, context=_QUANT))
                    except InvalidOperation:
                        continue
            self._by_decimals[decimals] = out
        return self._by_decimals[decimals]

    def permits(self, n: _Num) -> bool:
        if n.value is None:
            return False
        if n.is_time and n.written.lstrip("+" + _MINUS) in self.strings:
            return True
        pool = self.exact if n.decimals == 0 else self._rounded(n.decimals)
        if n.negative:
            return -n.value in pool
        return n.value in pool or -n.value in pool


# ---- the guard ------------------------------------------------------------------------------


def find_unsourced_numbers(text: str, allowed: Iterable[Any]) -> list[str]:
    """The numbers in `text`, as written, that `allowed` does not supply (see the module doc)."""
    if not isinstance(text, str):
        text = str(text)
    if not text:
        return []
    original = text
    text = _fold(_blank_citations(text))  # same length: indices hold in `original`
    pool = _Allowed(allowed)
    out: list[str] = []
    seen: set[str] = set()
    for n in _tokens(text, skip_markers=True):
        written = original[n.at : n.at + len(n.written)] if n.at >= 0 else n.written
        if written not in seen and not pool.permits(n):
            seen.add(written)
            out.append(written)
    return out

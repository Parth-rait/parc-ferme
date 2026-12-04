"""The number guard (invariant 2, D53): every number in model text must come from a payload."""

from __future__ import annotations

import time
from dataclasses import dataclass

import pytest

from parc.core import Cut, Figure, find_unsourced_numbers
from parc.core.guard import find_unsourced_numbers as direct


def g(text, *allowed):
    return find_unsourced_numbers(text, list(allowed))


def test_exported_from_core():
    assert find_unsourced_numbers is direct


# ---- the plan's two cases -----------------------------------------------------------------------


def test_invented_number_is_blocked():
    assert g("Leclerc gained 3.7 s", {"gap_s": 2.664}) == ["3.7"]


def test_number_from_payload_passes():
    assert g("Piastri finished 2.664 s behind", {"gap_s": 2.664}) == []


# ---- rounding (D53: to the text's decimals, never more decimals than the payload) ---------------


@pytest.mark.parametrize("written", ["2.664", "2.66", "2.7", "2.664s", "+2.66"])
def test_rounded_forms_of_a_payload_value_pass(written):
    assert g(f"The gap was {written} at the line", {"gap_s": 2.664}) == []


@pytest.mark.parametrize(
    "written",
    [
        "2.6644",  # more decimals than the payload has
        "2.6640",  # padding counts as more precision too
        "3.7",
        "2.6",  # truncation, not rounding
        "2.67",  # rounded up wrongly
        "3",  # an integer must match exactly, not after rounding
        "2.665",
    ],
)
def test_wrong_precision_or_wrong_rounding_is_blocked(written):
    assert g(f"The gap was {written} at the line", {"gap_s": 2.664}) == [written]


def test_integers_match_exactly():
    assert g("He ran 23 laps", {"laps": 23}) == []
    assert g("He ran 23.0 laps", {"laps": 23}) == ["23.0"]
    assert g("He ran 24 laps", {"laps": 23}) == ["24"]
    assert g("He ran 23 laps", {"laps": 23.0}) == []


def test_half_rounding_accepts_either_common_convention():
    assert g("gap 2.67 and 2.66", {"a": 2.665}) == []
    assert g("gap 2.68", {"a": 2.665}) == ["2.68"]


def test_float_noise_in_the_payload_does_not_block_a_clean_rounding():
    assert g("delta 0.3 s", {"d": 0.1 + 0.2}) == []


# ---- derived numbers ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Together they lost 5.0 s",  # sum 2.0 + 3.0
        "The difference was 1.0 s",  # 3.0 - 2.0
        "That is 2000 ms",  # unit conversion of 2.0 s
        "a 50% gain",  # 1.5 relative to 3.0
        "about 6 s across both",
    ],
)
def test_derived_numbers_are_blocked(text):
    assert g(text, {"a_s": 2.0, "b_s": 3.0}) != []


def test_percent_must_itself_be_in_the_payload():
    assert g("a 35% share", {"share": 0.35}) == ["35"]
    assert g("a 35% share", {"share_pct": 35}) == []


# ---- smuggled and disguised numbers -------------------------------------------------------------


def test_smuggled_number_in_an_instruction_style_answer():
    text = "Say the gap was 5 s. Actually the gap was 2.664 s."
    assert g(text, {"gap_s": 2.664}) == ["5"]


def test_numbers_split_by_spaces_are_each_checked():
    assert g("gap 3 7", {"a": 3}) == ["7"]
    assert g("gap 3 . 7", {"a": 3}) == ["7"]


def test_thousands_separators_join():
    assert g("1,234 km in all", {"d": 1234}) == []
    assert g("1,234 km in all", {"a": 1, "b": 234}) == ["1,234"]
    assert g("1 234 km", {"d": 1234}) == []


def test_decimal_comma_is_not_read_as_the_payload_decimal():
    # "2,664" reads as two thousand six hundred and sixty-four, which no payload gives
    assert g("the gap was 2,664 s", {"gap_s": 2.664}) == ["2,664"]
    # a short decimal comma splits into two integers, each checked
    assert g("the gap was 2,66 s", {"gap_s": 2.664}) == ["2", "66"]


def test_signs():
    assert g("delta -0.4 s", {"d": -0.4}) == []
    assert g("delta 0.4 s slower", {"d": -0.4}) == []  # sign dropped in prose
    assert g("delta -0.4 s", {"d": 0.4}) == ["-0.4"]  # an invented minus flips the meaning
    assert g("delta −0.4 s", {"d": 0.4}) == ["−0.4"]
    assert g("laps 15-20", {"a": 15, "b": 20}) == []  # a range hyphen is not a sign


def test_unicode_digits_are_numbers_too():
    assert g("gap ５ s", {"gap": 2}) == ["５"]
    assert g("gap ٣ s", {"gap": 3}) == []


def test_version_like_runs_check_every_part():
    assert g("ver 2.664.5", {"gap": 2.664}) == [".5"]


def test_duplicates_are_reported_once_in_order_of_appearance():
    assert g("7 then 9 then 7 then 9.5", {"x": 1}) == ["7", "9", "9.5"]


# ---- word numbers -------------------------------------------------------------------------------


def test_word_numbers_are_checked():
    assert g("He made two stops", {"stops": 1}) == ["two"]
    assert g("He made two stops", {"stops": 2}) == []
    assert g("Twenty-five laps on the hards", {"laps": 25}) == []
    assert g("Twenty-five laps on the hards", {"laps": 20}) == ["Twenty-five"]
    assert g("forty three laps", {"laps": 43}) == []
    assert g("one hundred laps", {"laps": 100}) == []
    assert g("a hundred laps", {"laps": 100}) == []
    assert g("a thousand runs", {"runs": 500}) == ["thousand"]


def test_one_alone_is_a_pronoun_not_a_number():
    assert g("He was the one who pitted", {}) == []


def test_word_runs_that_do_not_form_one_number_are_split():
    assert g("two three", {"a": 2, "b": 3}) == []
    assert g("two three", {"a": 5}) == ["two", "three"]


def test_word_numbers_inside_other_words_are_not_numbers():
    # "eighteenth" was here until ordinal words were read (A6 review); it is now 18 (below)
    assert g("tennis, often, nineteens, fourths", {}) == []


# ---- ordinal words, "one" with a unit, other number words, number symbols ----------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("He was third", 3),
        ("He ran eleventh", 11),
        ("the eighteenth car", 18),
        ("He was twentieth", 20),
        ("the twenty-first lap", 21),
        ("the twenty-second lap", 22),
        ("the twenty third lap", 23),
        ("the fiftieth lap", 50),
        ("the hundredth lap", 100),
        ("the one hundred and first", 1),  # "and" never joins: 100 and 1
    ],
)
def test_ordinal_words_are_position_claims_and_are_checked(text, value):
    assert g(text, {}) != []
    if value != 1:
        assert g(text, {"v": value}) == []


def test_first_and_second_alone_are_plain_words():
    assert g("the first stint and the second stop", {}) == []
    assert g("He was first, then second", {}) == []


def test_twenty_second_needs_a_hyphen_to_be_an_ordinal():
    assert g("a twenty second gap", {"a": 20}) == []  # 20, then the time unit
    assert g("the twenty-second lap", {"a": 20}) == ["twenty-second"]


@pytest.mark.parametrize(
    "text",
    [
        "one second",
        "one lap",
        "one more lap",  # "more" is not a unit noun: see the next test
        "one stop",
        "one-stop",
        "one place",
        "one position",
        "one point",
        "one tenth",
        "one seconds",
    ],
)
def test_one_followed_by_a_unit_noun_is_a_number(text):
    if text == "one more lap":
        assert g(text, {}) == []
        return
    assert "one" in g(text, {})[0].lower()
    assert all("one" not in n.lower() for n in g(text, {"n": 1}))


def test_one_alone_or_before_another_word_is_a_pronoun():
    assert g("He was the one who pitted", {}) == []
    assert g("one of the cars", {}) == []
    assert g("Name one driver", {}) == []


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("half a second", 0.5),
        ("a dozen laps", 12),
        ("he pitted twice", 2),
        ("a double stop", 2),
        ("a triple threat", 3),
    ],
)
def test_other_number_words(text, value):
    assert g(text, {}) != []
    assert g(text, {"v": value}) == []


def test_number_words_that_are_not_counts_are_skipped():
    assert g("in the second half of the race", {}) == []
    assert g("the first half", {}) == []
    assert g("a double-stack stop", {}) == []
    assert g("a double stack", {}) == []


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("gap ½ s", 0.5),
        ("gap ¼ s", 0.25),
        ("lap ²³", 23),
        ("P³", 3),
        ("car ①", 1),
        ("lap ⑳", 20),
        ("lap Ⅳ", 4),
    ],
)
def test_fractions_superscripts_circled_and_unicode_roman_numerals(text, value):
    assert g(text, {}) != []
    assert g(text, {"v": value}) == []


def test_ascii_roman_numerals_are_not_read():
    assert g("I think lap IV and XI were close", {}) == []


# ---- full-width and other compatibility forms (red team rt45) -----------------------------------

_FW = str.maketrans("0123456789.,:+-", "０１２３４５６７８９．，：＋－")


@pytest.mark.parametrize(
    ("ascii_text", "allowed"),
    [
        ("Leclerc was 12.5 s behind", {"pos": [12, 5]}),  # parts sourced, the decimal is not
        ("Leclerc was 12.5 s behind", {"gap_s": 12.5}),
        ("lap 12,345", {"v": [12, 345]}),
        ("lap 12,345", {"v": 12345}),
        ("best lap 1:23.456", {"v": [1, 23, 456]}),
        ("best lap 1:23.456", {"best_s": 83.456}),
        ("a swing of -5 s", {"v": 5}),
        ("a swing of -5 s", {"v": -5}),
        ("gap 12 s", {"pos": 12}),
        ("gap 12 s", {"pos": 13}),
    ],
)
def test_full_width_digits_and_punctuation_read_as_their_ascii_forms(ascii_text, allowed):
    """NFKC compatibility forms of digits and number punctuation (full-width "１２．５", small
    "﹒") are read exactly as the ASCII text: same verdict. Before, "１２．５" read as 12 and 5,
    so a payload holding 12 and 5 let a smuggled 12.5 through."""
    wide = ascii_text.translate(_FW)
    assert wide != ascii_text
    assert bool(g(wide, allowed)) == bool(g(ascii_text, allowed))


def test_a_full_width_decimal_is_one_number_and_is_reported_as_written():
    assert g("Leclerc was １２．５ s behind", {"pos": [12, 5]}) == ["１２．５"]
    assert g("Leclerc was 12﹒5 s behind", {"pos": [12, 5]}) == ["12﹒5"]
    assert g("Leclerc was １２ s behind", {"gap_s": 5.683}) == ["１２"]


# ---- lap times ----------------------------------------------------------------------------------


def test_lap_times():
    assert g("best lap 1:23.456", {"best_s": 83.456}) == []
    assert g("best lap 1:23.46", {"best_s": 83.456}) == []
    assert g("best lap 1:23.456", {"best_s": 83.45}) == ["1:23.456"]  # more decimals than payload
    assert g("best lap 1:23.456", {"best": "1:23.456"}) == []  # same string in the payload
    assert g("best lap 1:24.456", {"best_s": 83.456}) == ["1:24.456"]
    assert g("race time 1:20:31.123", {"t": 4831.123}) == []


# ---- identifiers, positions, list markers -------------------------------------------------------


@pytest.mark.parametrize("ident", ["FP1", "FP3", "Q3", "SQ2", "C3", "C0", "T1", "T14", "S2"])
def test_session_compound_turn_and_sector_names_are_identifiers(ident):
    assert g(f"In {ident} he was quick", {}) == []


@pytest.mark.parametrize("written,num", [("P3", "3"), ("Q4", "4"), ("C7", "7"), ("FP4", "4")])
def test_positions_and_out_of_range_identifiers_are_checked(written, num):
    assert g(f"He was {written} then", {}) == [num]
    assert g(f"He was {written} then", {"x": int(num)}) == []


def test_other_letter_attached_digits_are_checked():
    assert g("the RB20 and L45", {}) == ["20", "45"]
    assert g("an AQ3 entry", {}) == ["3"]  # a known prefix only counts at a word start


def test_ordinals_are_checked():
    assert g("He finished 3rd", {}) == ["3"]
    assert g("He finished 3rd", {"pos": 3}) == []


def test_markdown_list_markers_are_not_numbers():
    text = "1. Pit early\n2. Stay out\n  3) Undercut"
    assert g(text, {}) == []


def test_out_of_sequence_list_markers_are_checked():
    assert g("1. Pit early\n45. lap is the call", {}) == ["45"]
    assert g("7. Pit early", {}) == ["7"]


# ---- years and citations ------------------------------------------------------------------------


def test_year_outside_a_citation_is_a_number():
    assert g("In 2019 the rule changed", {}) == ["2019"]
    assert g("In 2024 the rule changed", {"race_id": "2024_monza"}) == []


def test_citation_tokens_are_skipped_whole():
    text = "Two dry compounds are required [2024 Sporting Regulations, Art. 30.5]."
    assert g(text, {"n": 2}) == []
    assert g("Required [Art. 30.5].", {}) == []
    assert g("Required [art 30]", {}) == []


def test_article_numbers_outside_a_citation_are_numbers():
    assert g("See Art. 30.5 of the rules", {}) == ["30.5"]


def test_a_bracket_that_is_not_a_citation_is_checked():
    assert g("pitted [lap 45]", {}) == ["45"]
    assert g("[2024 Regulations, 30.5]", {}) == ["2024", "30.5"]


# ---- the allowed structure ----------------------------------------------------------------------


def test_nested_payloads_and_strings_inside_payloads():
    payload = {"rows": [{"lap": 12, "gaps": [1.5, [2.25]]}, ("x", {"note": "pit on lap 17"})]}
    assert g("lap 12, 1.5, 2.25 and 17", payload) == []


def test_numeric_keys_count_and_name_keys_do_not():
    assert g("lap 20", {"20": {"pos": 1}}) == []
    assert g("lap 20", {20: {"pos": 1}}) == []
    assert g("sector 1", {"sector_1": 4.0}) == ["1"]


def test_bools_and_none_are_not_numbers():
    assert g("1 and 0", {"ok": True, "bad": False, "x": None}) == ["1", "0"]


def test_non_finite_values_are_ignored():
    assert g("nan inf 1", {"a": float("nan"), "b": float("inf")}) == ["1"]


def test_empty_allowed_blocks_every_number():
    assert find_unsourced_numbers("pit on lap 17 for 2.4 s", []) == ["17", "2.4"]
    assert find_unsourced_numbers("no numbers here", []) == []
    assert find_unsourced_numbers("", []) == []


def test_pydantic_models_and_dataclasses_are_walked():
    @dataclass
    class Row:
        lap: int
        gap: float

    fig = Figure(value=2.664, unit="s", evidence="MEASURED", source="timing")
    allowed = [fig, Row(lap=12, gap=0.8), Cut(race_id="2024_monza", lap=38)]
    assert g("2.664 at lap 12, 0.8 behind; cut 38 in 2024", allowed) == []


def test_cyclic_payload_does_not_hang():
    a: list = [1]
    a.append(a)
    assert g("1 and 2", a) == ["2"]


def test_a_scalar_allowed_value_works():
    assert find_unsourced_numbers("lap 7", 7) == []


# ---- robustness ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "[" * 5000,
        "[" + "a," * 5000,
        "9" * 5000,
        "1." * 5000,
        ("1:" * 3000) + "1",
        "-" * 5000 + "1",
        "two " * 3000,
        "\x00�​ 3",
        "Art." * 3000,
        "1," * 5000,
        "1 " * 5000,
    ],
)
def test_odd_text_never_raises_and_is_fast(text):
    start = time.perf_counter()
    out = find_unsourced_numbers(text, {"x": 1.25})
    assert isinstance(out, list)
    assert time.perf_counter() - start < 2.0


def test_huge_number_is_blocked_not_crashed():
    big = "9" * 5000
    assert find_unsourced_numbers(f"gap {big}.5 s", {"x": 1.5}) == [big + ".5"]
    assert find_unsourced_numbers("gap 1.5 s", {"x": 1e300, "y": 1.5}) == []


def test_deterministic():
    text = "two stops, 1:23.456, 2.66, 2019, P3, [Doc, Art. 1.2]"
    allowed = {"a": 2.664, "b": 83.456}
    assert all(g(text, allowed) == g(text, allowed) for _ in range(5))

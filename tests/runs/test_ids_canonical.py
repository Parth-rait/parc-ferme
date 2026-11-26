import math
import re
import time

import pytest

from parc.runs.canonical import canonical_json, content_hash
from parc.runs.ids import new_run_id


def test_canonical_json_key_order_independent():
    a = {"b": 1, "a": {"y": [1, 2], "x": "é"}}
    b = {"a": {"x": "é", "y": [1, 2]}, "b": 1}
    assert canonical_json(a) == canonical_json(b)
    assert canonical_json(a) == '{"a":{"x":"é","y":[1,2]},"b":1}'.encode()


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_canonical_json_refuses_non_finite(bad):
    with pytest.raises(ValueError):
        canonical_json({"v": bad})


def test_content_hash_format():
    h = content_hash(b"abc")
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", h)
    assert h == "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_run_ids_are_26_chars_and_sortable():
    first = new_run_id()
    time.sleep(0.01)
    second = new_run_id()
    time.sleep(0.01)
    third = new_run_id()
    assert all(len(i) == 26 for i in (first, second, third))
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", first)
    assert first < second < third
    assert len({new_run_id() for _ in range(100)}) == 100

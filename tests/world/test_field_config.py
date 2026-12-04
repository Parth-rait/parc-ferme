"""The 2026 field YAML, its pinned World JSON and the gate pit plan mapped onto it."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

from parc.world import field_config as F
from parc.world.tyre_legality import TyreRules, check_usage, inventory

ROOT = Path(__file__).resolve().parents[2]
YAML = ROOT / "config/world/field_2026.yaml"
JSON = ROOT / "config/world/field_2026.json"
PLAN2026 = ROOT / "config/world/w3_gate_pit_plan_field2026.json"
PLAN_OLD = ROOT / "config/world/w3_gate_pit_plan.json"


def raw():
    return yaml.safe_load(YAML.read_text())


def check(tmp_path, edit, match):
    doc = raw()
    edit(doc)
    p = tmp_path / "f.yaml"
    p.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match=match):
        F.load_field(p)


def test_the_field_is_six_teams_of_two_in_grid_order_with_unique_codes():
    f = F.load_field()
    assert len(f["teams"]) == 6 and len(f["drivers"]) == 12
    codes = [d["display_code"] for d in f["drivers"]]
    assert len(set(codes)) == 12 and not set(codes) & F.UPSTREAM_CODES
    paces = [d["final_pace"] for d in f["drivers"]]
    assert paces == sorted(paces, reverse=True)


def test_the_committed_json_is_the_canonical_json_of_the_yaml():
    assert JSON.read_text(encoding="utf-8") == F.canonical_json(YAML)
    doc = json.loads(JSON.read_text(encoding="utf-8"))
    assert doc["field_sha256"] == "sha256:" + hashlib.sha256(YAML.read_bytes()).hexdigest()
    assert all("CITED" in v or "ASSUMED" in v for v in doc["labels"].values())
    d0 = doc["drivers"][0]
    assert set(d0) == {
        "code",
        "name",
        "team",
        "teamColorHex",
        "pace",
        "aggression",
        "consistencyBias",
    }
    assert d0["aggression"] == 0 and d0["pace"] == raw()["drivers"][0]["final_pace"]


def test_the_real_inspirations_never_reach_the_json_the_world_reads():
    text = JSON.read_text(encoding="utf-8")
    r = raw()
    for t in r["teams"]:
        assert t["inspiration"].lower() not in text.lower(), t["inspiration"]
    for d in r["drivers"]:
        assert not re.search(rf"\b{d['inspiration']}\b", text), d["inspiration"]
    assert "inspiration" not in text.lower()


def test_planted_errors_in_the_yaml_are_refused(tmp_path):
    check(tmp_path, lambda d: d["drivers"].pop(), "exactly 12 drivers")
    check(tmp_path, lambda d: d["teams"].pop(), "exactly 6 teams")
    check(tmp_path, lambda d: d["drivers"][0].update(display_code="KIG"), "clash")
    check(tmp_path, lambda d: d["drivers"][0].update(display_code="vrs"), "3 uppercase")
    check(tmp_path, lambda d: d["drivers"][1].update(display_code="VRS"), "unique")
    check(tmp_path, lambda d: d["drivers"][1].update(team="Red Bull"), "exactly 2 drivers")
    check(tmp_path, lambda d: d["drivers"][0].update(consistency_bias=0.11), "outside")
    check(tmp_path, lambda d: d["drivers"][0].update(final_pace=0.9700), "final_pace")
    check(tmp_path, lambda d: d["drivers"][0].update(rating=1700), "driver_pace")
    check(tmp_path, lambda d: d["teams"][0].update(car_level=0.99), "car_level")


def test_the_field_pit_plan_is_the_old_pattern_on_the_new_codes_and_is_legal():
    f, old, new = F.load_field(), json.loads(PLAN_OLD.read_text()), json.loads(PLAN2026.read_text())
    codes = [d["display_code"] for d in f["drivers"]]
    assert new["schema"] == old["schema"] == "parc.pit-plan/1"
    assert list(new["cars"]) == codes
    assert [new["cars"][c] for c in codes] == list(old["cars"].values())
    inv = inventory(TyreRules())
    laps = []
    for car, p in new["cars"].items():
        sets = [p["start"], *[s["set"] for s in p["stops"]]]
        assert not [x for x in check_usage(TyreRules(), sets, True) if x[1] == "violation"], car
        assert len({inv[s] for s in sets}) >= 2, car
        laps += [s["lap"] for s in p["stops"]]
    assert len(laps) == len(set(laps))


# ---- W3C variants: the same 12 drivers with a wider car-level gap and/or fixed driver styles (never the owner-accepted baseline)
VARIANTS = ["racecraft", "spread", "spread_wide", "spread45"]


def variant_yaml(name):
    return ROOT / f"config/world/field_2026_{name}.yaml"


def variant_raw(name):
    return yaml.safe_load(variant_yaml(name).read_text())


def variant_check(tmp_path, name, edit, match):
    doc = variant_raw(name)
    edit(doc)
    p = tmp_path / "f.yaml"
    p.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match=match):
        F.load_field(p)


def spread_of(paces):
    return (max(paces) - min(paces)) / max(paces)


@pytest.mark.parametrize("name", VARIANTS)
def test_each_variant_loads_and_its_json_is_canonical_and_proposed(name):
    f = F.load_field(variant_yaml(name))
    assert len(f["drivers"]) == 12 and f["variant"]["of"] == "field_2026.yaml"
    path = ROOT / f"config/world/field_2026_{name}.json"
    assert path.read_text(encoding="utf-8") == F.canonical_json(variant_yaml(name))
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["decided_by"] == "owner" or "PROPOSED" in doc["status"]
    assert (
        doc["field_sha256"]
        == "sha256:" + hashlib.sha256(variant_yaml(name).read_bytes()).hexdigest()
    )
    assert all("CITED" in v or "ASSUMED" in v for v in doc["labels"].values())
    assert "-0.4..+0.4" in doc["labels"]["aggression"]
    assert set(doc["drivers"][0]) == set(json.loads(JSON.read_text())["drivers"][0])
    # the baseline stays byte for byte what the owner accepted
    assert JSON.read_text(encoding="utf-8") == F.canonical_json(YAML)


@pytest.mark.parametrize("name", VARIANTS)
def test_a_variant_changes_only_the_car_level_and_the_styles(name):
    base, var = raw(), variant_raw(name)
    key = lambda d: d["display_code"]  # noqa: E731
    b = {key(d): d for d in base["drivers"]}
    v = {key(d): d for d in var["drivers"]}
    assert set(b) == set(v)
    for code in b:
        for field in (
            "display_name",
            "team",
            "driver_pace",
            "consistency_bias",
            "rating",
            "inspiration",
        ):
            assert b[code][field] == v[code][field], (code, field)
    bt = {t["inspiration"]: t for t in base["teams"]}
    vt = {t["inspiration"]: t for t in var["teams"]}
    for k in bt:
        for field in ("points", "display_name", "display_colour"):
            assert bt[k][field] == vt[k][field]
    paces = [d["final_pace"] for d in var["drivers"]]
    assert paces == sorted(paces, reverse=True)
    if name == "racecraft":  # baseline spread: only the styles are new
        assert [d["final_pace"] for d in var["drivers"]] == [
            d["final_pace"] for d in base["drivers"]
        ]
    # mean final pace preserved (4-decimal storage): within 1e-4 of the baseline
    assert abs(sum(paces) / 12 - sum(d["final_pace"] for d in base["drivers"]) / 12) < 1e-4


def test_the_spread_options_are_the_numbers_reported():
    base = [d["final_pace"] for d in raw()["drivers"]]
    s = {n: [d["final_pace"] for d in variant_raw(n)["drivers"]] for n in VARIANTS}
    assert (
        round(spread_of(base) * 100, 2) == 3.42
        and round(spread_of(s["racecraft"]) * 100, 2) == 3.42
    )
    # option (i), driver order kept: the widest gap before ALN / HDJ would swap
    assert round(spread_of(s["spread"]) * 100, 2) == 3.47
    order = [d["display_code"] for d in F.load_field(variant_yaml("spread"))["drivers"]]
    assert order == [d["display_code"] for d in F.load_field()["drivers"]]
    # option (i), the clamp-limited maximum: 4.0%, but the driver order is not kept
    assert round(spread_of(s["spread_wide"]) * 100, 2) == 4.00
    assert max(s["spread_wide"]) <= F.PACE_CLAMP[1] and min(s["spread_wide"]) >= F.PACE_CLAMP[0]
    # option (ii): 4.5% needs a lowered floor, the order is kept
    assert round(spread_of(s["spread45"]) * 100, 2) == 4.50
    assert variant_raw("spread45")["variant"]["pace_clamp"][0] < F.PACE_CLAMP[0]
    assert [d["display_code"] for d in F.load_field(variant_yaml("spread45"))["drivers"]] == order


def test_the_styles_come_from_the_fictional_code_alone():
    codes = [d["display_code"] for d in F.load_field()["drivers"]]
    want = F.style_aggression(codes)
    assert F.style_aggression(list(reversed(codes))) == want  # no dependence on grid order
    assert sorted(want.values()) == sorted({round(-0.4 + 0.8 / 11 * i, 2) for i in range(12)})
    assert all(-F.STYLE_MAX <= x <= F.STYLE_MAX for x in want.values())
    # the real inspiration and the pace play no part: the scheme never sees them
    import inspect

    assert list(inspect.signature(F.style_aggression).parameters) == ["codes"]
    for name in VARIANTS:
        got = {d["display_code"]: d["aggression"] for d in variant_raw(name)["drivers"]}
        assert got == want
    # the baseline stays at 0 for everyone, and shows no style label
    assert {d["aggression"] for d in json.loads(JSON.read_text())["drivers"]} == {0}
    # the hash order is not the grid order (a fixed spread by grid index would be)
    by_grid = [want[c] for c in codes]
    assert by_grid != sorted(by_grid) and by_grid != sorted(by_grid, reverse=True)


def test_planted_errors_in_a_variant_are_refused(tmp_path):
    variant_check(
        tmp_path,
        "spread",
        lambda d: d["drivers"][0].update(aggression=0.4),
        "not the sha256_code_rank_v1",
    )
    variant_check(tmp_path, "spread", lambda d: d["variant"].pop("styles"), "no variant styles")
    variant_check(tmp_path, "spread", lambda d: d["teams"][0].update(car_level=0.99), "car_level")
    variant_check(tmp_path, "spread", lambda d: d["variant"].update(car_gap=0.04), "car_level")
    variant_check(
        tmp_path, "spread", lambda d: d["variant"]["styles"].update(status="CITED"), "ASSUMED"
    )
    variant_check(
        tmp_path, "spread", lambda d: d["variant"].update(pace_clamp=[0.9, 1.2]), "pace_clamp"
    )
    variant_check(tmp_path, "spread", lambda d: d.update(decided_by="somebody"), "decided_by")
    # a baseline (no variant block) can be neither `proposed` nor styled
    check(tmp_path, lambda d: d.update(decided_by="proposed"), "decided_by")
    check(tmp_path, lambda d: d["drivers"][0].update(aggression=0.2), "no variant styles")

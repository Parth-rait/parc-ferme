"""Unit tests of the protocol's result models, the strategy config and the points table."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml
from pydantic import ValidationError

from parc.core import Figure, RefusalCode
from parc.strategy import (
    Action,
    DecisionAuditResult,
    RaceModelState,
    StrategyBackend,
    TracePoint,
    WhatIfResult,
    classify_verdict,
)
from parc.strategy.config import (
    DEFAULT_PATH,
    default_rule_config,
    load_strategy_config,
)
from parc.strategy.points import expected_points, points_for_position, points_of

BACKEND = "toy_v1"
CAVEAT = "modelled by a toy"


def fig(value: float = 1.0, mode: str | None = "ex_ante", evidence: str = "MODELLED", **kw):
    kw.setdefault("source", f"{BACKEND}:test")
    return Figure(value=value, unit="pts", evidence=evidence, caveat=CAVEAT, mode=mode, **kw)


def what_if_ok(**over) -> dict:
    d = dict(
        baseline_action=Action(pit_laps=[30], compounds=["HARD"]),
        alt_action=Action(pit_laps=[], compounds=[]),
        baseline_exp_pts=fig(10.0),
        alt_exp_pts=fig(11.0),
        delta_pts=fig(1.0),
        ci_90=(fig(0.2), fig(1.8)),
        p_alt_better=fig(0.9),
        distinguishable=True,
        position_dist_baseline={1: fig(0.4), 2: fig(0.6)},
        position_dist_alt={1: fig(0.5), 2: fig(0.5)},
        projected_lap_trace=[
            TracePoint(lap=21, scenario="baseline", gap_to_leader_s=fig(2.0), position=fig(2))
        ],
        mc_se=fig(0.05),
        param_se=fig(0.1),
        priors_dominant=[],
        prior_sources={"pit_loss": "default"},
        inventory_unverified=False,
        backend_name=BACKEND,
        status="ok",
        caveats=[CAVEAT],
    )
    d.update(over)
    return d


_WHAT_IF_CORE = [
    "baseline_action",
    "alt_action",
    "baseline_exp_pts",
    "alt_exp_pts",
    "delta_pts",
    "ci_90",
    "p_alt_better",
    "distinguishable",
    "position_dist_baseline",
    "position_dist_alt",
    "projected_lap_trace",
    "mc_se",
    "param_se",
]


def audit_ok(**over) -> dict:
    d = dict(
        race_id="toy",
        driver="AAA",
        decision_lap=15,
        verdict="good_call",
        threshold_verdicts={"0.5": "good_call", "1": "good_call", "2": "good_call"},
        ex_ante_regret_pts=fig(0.1),
        ex_post_regret_pts=fig(0.2, mode="ex_post"),
        p_poor_ex_ante=fig(0.05),
        p_poor_ex_post=fig(0.1, mode="ex_post"),
        ci_90=(fig(0.0), fig(0.4)),
        recommended_action=Action(pit_laps=[15], compounds=["HARD"]),
        actual_action=Action(pit_laps=[15], compounds=["HARD"]),
        priors_dominant=[],
        prior_sources={},
        inventory_unverified=False,
        backend_name=BACKEND,
        status="ok",
        caveats=[CAVEAT],
    )
    d.update(over)
    return d


# ---- Action ---------------------------------------------------------------------------------


def test_action_lengths_must_match():
    with pytest.raises(ValidationError):
        Action(pit_laps=[10, 20], compounds=["HARD"])


def test_action_laps_strictly_increase():
    with pytest.raises(ValidationError):
        Action(pit_laps=[20, 20], compounds=["HARD", "MEDIUM"])


def test_action_is_frozen():
    a = Action(pit_laps=[10], compounds=["HARD"])
    with pytest.raises(ValidationError):
        a.pit_laps = [11]


# ---- WhatIfResult ---------------------------------------------------------------------------


def test_what_if_ok_validates():
    assert WhatIfResult(**what_if_ok()).status == "ok"


def test_what_if_rejects_a_non_modelled_figure():
    with pytest.raises(ValidationError, match="MODELLED"):
        WhatIfResult(**what_if_ok(delta_pts=fig(1.0, evidence="ASSUMED")))


def test_what_if_rejects_a_non_modelled_figure_deep_in_a_trace():
    bad = TracePoint(
        lap=21, scenario="alt", gap_to_leader_s=fig(2.0, evidence="INFERRED"), position=fig(1)
    )
    with pytest.raises(ValidationError, match="MODELLED"):
        WhatIfResult(**what_if_ok(projected_lap_trace=[bad]))


def test_what_if_rejects_a_figure_without_mode():
    with pytest.raises(ValidationError, match="mode"):
        WhatIfResult(**what_if_ok(position_dist_alt={1: fig(1.0, mode=None)}))


def test_what_if_rejects_a_source_not_from_the_backend():
    with pytest.raises(ValidationError, match="backend name"):
        WhatIfResult(**what_if_ok(mc_se=fig(0.05, source="somewhere_else")))


def test_what_if_ok_needs_its_core_fields():
    with pytest.raises(ValidationError, match="needs"):
        WhatIfResult(**what_if_ok(delta_pts=None))


def test_unavailable_what_if_with_none_fields_is_valid():
    r = WhatIfResult(
        **what_if_ok(
            **dict.fromkeys(_WHAT_IF_CORE),
            status="unavailable",
            refusal=RefusalCode.UNSUPPORTED_RACE_CONDITION,
        )
    )
    assert r.status == "unavailable" and r.delta_pts is None and r.alt_action is None


def test_unavailable_what_if_needs_a_refusal_or_reason():
    with pytest.raises(ValidationError, match="refusal or a reason"):
        WhatIfResult(**what_if_ok(**dict.fromkeys(_WHAT_IF_CORE), status="unavailable"))


def test_unavailable_what_if_carries_no_numbers():
    core = dict.fromkeys(_WHAT_IF_CORE)
    core["delta_pts"] = fig(1.0)
    with pytest.raises(ValidationError, match="has no"):
        WhatIfResult(**what_if_ok(**core, status="unavailable", reason="budget overrun"))


# ---- DecisionAuditResult --------------------------------------------------------------------


def test_audit_ok_validates():
    assert DecisionAuditResult(**audit_ok()).verdict == "good_call"


def test_audit_pending_hindsight_has_no_ex_post():
    pending = dict.fromkeys(["0.5", "1", "2"], "pending_hindsight")
    r = DecisionAuditResult(
        **audit_ok(
            verdict="pending_hindsight",
            threshold_verdicts=pending,
            ex_post_regret_pts=None,
            p_poor_ex_post=None,
        )
    )
    assert r.ex_post_regret_pts is None
    with pytest.raises(ValidationError):
        DecisionAuditResult(**audit_ok(verdict="pending_hindsight", threshold_verdicts=pending))


def test_audit_modes_match_their_fields():
    with pytest.raises(ValidationError, match="ex_post"):
        DecisionAuditResult(**audit_ok(ex_post_regret_pts=fig(0.2, mode="ex_ante")))


def test_audit_actual_action_is_one_stop_at_most():
    with pytest.raises(ValidationError, match="decision lap"):
        DecisionAuditResult(
            **audit_ok(actual_action=Action(pit_laps=[15, 30], compounds=["HARD", "MEDIUM"]))
        )


def test_audit_actual_action_is_at_the_decision_lap():
    with pytest.raises(ValidationError, match="decision lap"):
        DecisionAuditResult(**audit_ok(actual_action=Action(pit_laps=[16], compounds=["HARD"])))
    stayed_out = Action(pit_laps=[], compounds=[])
    assert DecisionAuditResult(**audit_ok(actual_action=stayed_out)).actual_action == stayed_out


def test_unavailable_audit_with_none_fields_is_valid():
    r = DecisionAuditResult(
        **audit_ok(
            verdict=None,
            threshold_verdicts=None,
            ex_ante_regret_pts=None,
            ex_post_regret_pts=None,
            p_poor_ex_ante=None,
            p_poor_ex_post=None,
            ci_90=None,
            recommended_action=None,
            actual_action=None,
            status="unavailable",
            refusal=RefusalCode.INSUFFICIENT_DATA,
        )
    )
    assert r.recommended_action is None and r.refusal == "INSUFFICIENT_DATA"


def test_audit_rejects_a_bad_threshold_key():
    with pytest.raises(ValidationError, match="threshold key"):
        DecisionAuditResult(**audit_ok(threshold_verdicts={"one": "good_call"}))


# ---- RaceModelState -------------------------------------------------------------------------


def test_race_model_state_keeps_true_labels_but_needs_modes():
    assumed = Figure(
        value=22.0, unit="s", evidence="ASSUMED", source="default", caveat="c", mode="ex_ante"
    )
    s = RaceModelState(
        race_id="toy",
        cut_lap=4,
        backend_name=BACKEND,
        params={"f": assumed},
        prior_sources={"pit_loss": "default"},
        prior_influence={"f": fig(0.9)},
        priors_dominant=["f"],
        pit_loss_s=assumed,
        sc_hazard=fig(0.01),
    )
    assert s.pit_loss_s.evidence == "ASSUMED"
    with pytest.raises(ValidationError, match="mode"):
        RaceModelState(**{**s.model_dump(), "prior_influence": {"f": fig(0.9, mode=None)}})


# ---- verdict mapping and protocol -----------------------------------------------------------


@pytest.mark.parametrize(
    ("ante", "post", "want"),
    [
        (0.1, 0.1, "good_call"),
        (0.1, 0.9, "unlucky"),
        (0.9, 0.1, "lucky"),
        (0.9, 0.9, "mistake"),
        (0.5, 0.1, "too_close_to_call"),
        (0.1, 0.5, "too_close_to_call"),
        (0.9, None, "pending_hindsight"),
    ],
)
def test_classify_verdict(ante, post, want):
    assert classify_verdict(ante, post, poor=0.8, sound=0.2) == want


def test_protocol_is_runtime_checkable():
    class Toy:
        name = BACKEND

        def fit_at_cut(self, race_id, cut_lap): ...

        def evaluate_decision(self, race_id, driver, decision_lap, view_lap=None): ...

        def run_what_if(self, race_id, driver, cut_lap, alt_pit_lap, alt_compound, **kw): ...

    assert isinstance(Toy(), StrategyBackend)
    assert not isinstance(object(), StrategyBackend)


# ---- config and points ----------------------------------------------------------------------


def test_config_loads_with_every_era_season():
    cfg = load_strategy_config()
    assert cfg.era.seasons == [2022, 2023, 2024, 2025]
    assert set(cfg.era.seasons) <= set(cfg.points.tables)
    assert cfg.compounds.reference in cfg.compounds.dry
    assert cfg.weekend_prior == "off"


def test_config_refuses_a_missing_season(tmp_path: Path):
    data = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))
    del data["points"]["tables"][2025]
    p = tmp_path / "strategy.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValidationError, match="points table"):
        load_strategy_config(p)


def test_default_rule_is_two_compounds_assumed():
    r = default_rule_config(2024)
    assert r.min_distinct_dry_compounds == 2 and r.evidence == "ASSUMED"
    with pytest.raises(ValueError):
        default_rule_config(2026)


def test_points_from_the_table():
    cfg = load_strategy_config()
    assert points_for_position(2024, 1, cfg) == 25
    assert points_for_position(2024, 10, cfg) == 1
    assert points_for_position(2024, 11, cfg) == 0
    assert points_of(np.array([[1, 2], [3, 20]]), 2023, cfg).tolist() == [[25, 18], [15, 0]]
    assert expected_points([1, 2], 2022, cfg) == pytest.approx(21.5)
    assert expected_points(np.array([[1, 1], [2, 11]]), 2022, cfg).tolist() == [25, 9]
    with pytest.raises(ValueError):
        points_for_position(2021, 1, cfg)
    with pytest.raises(ValueError):
        points_for_position(2024, 0, cfg)

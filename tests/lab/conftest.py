from pathlib import Path

import numpy as np
import pytest

from parc.lab.assumptions import load_lab_assumptions
from parc.lab.envelope import GGVEnvelope
from parc.lab.qss import TrackLine
from parc.lab.rules import RuleSet, load_dry_tyre_rules

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def rules_path():
    return ROOT / "config" / "rules" / "2026" / "fia-section-c-issue-21.yaml"


@pytest.fixture
def rules(rules_path):
    return RuleSet.from_yaml(rules_path)


@pytest.fixture
def assumptions():
    return load_lab_assumptions(ROOT / "config" / "lab" / "model_assumptions.yaml")


@pytest.fixture
def race_parameters(assumptions):
    tyre_rules = load_dry_tyre_rules(
        ROOT / "config" / "rules" / "2026" / "fia-section-b-issue-09-dry-tyres.yaml"
    )

    def make(total_laps):
        return assumptions.race_parameters(total_laps=total_laps, tyre_rules=tyre_rules)

    return make


@pytest.fixture
def envelope():
    speed = np.array([0.0, 20.0, 40.0, 60.0, 80.0, 100.0])
    fractions = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
    ay = np.array([18.0, 18.5, 18.0, 17.0, 15.5, 14.0])
    drive0 = np.array([11.0, 10.0, 8.5, 6.5, 4.2, 2.0])
    brake0 = np.array([14.0, 14.0, 13.5, 12.5, 11.0, 9.0])
    factors = np.sqrt(1 - fractions**2)
    return GGVEnvelope(
        speed,
        fractions,
        ay,
        drive0[:, None] * factors[None, :],
        brake0[:, None] * factors[None, :],
        source="synthetic-test",
        world_commit="test-only",
    )


@pytest.fixture
def test_track():
    n = 240
    length = 4800.0
    ds = np.full(n, length / n)
    kappa = np.zeros(n)
    kappa[30:42] = 0.010
    kappa[85:97] = -0.014
    kappa[145:158] = 0.008
    kappa[205:216] = -0.012
    return TrackLine(ds, kappa, name="synthetic test loop")


@pytest.fixture
def w5_study():
    """The registered (not yet frozen) W5 study; tests read tolerances from it, never hard-code them."""
    import json

    return json.loads((ROOT / "config" / "lab" / "w5_study.json").read_text())


@pytest.fixture
def capability_path():
    return ROOT / "tests" / "world" / "fixtures" / "ggv" / "ggv_capability.json"

"""Track A's protocol conformance suite, run unchanged against ParcStrategyBackend (W9).

The suite file is star-imported, and only the `backend` fixture is redefined (the suite's own
fixture lists only "baseline_v1"). Nothing in tests/strategy/ is edited. The fixture builds the
backend through the registration factory (`make_backend(store, strategy, ...)`) and passes
`refusal_of` from each race's own eligibility.json, so the refusal-path tests see the same
eligibility that Track A's store reports (the refusal is per race, never frozen across races).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from parc.bridge.parc_backend import make_backend as track_b_factory  # noqa: E402
from parc.core import RefusalCode  # noqa: E402
from parc.data.models import RaceNotEligible  # noqa: E402  (tests may import Track A; src may not)
from parc.data.store import RaceStore  # noqa: E402
from tests.strategy.test_protocol_conformance import *  # noqa: E402,F401,F403


def _refusal_of(root: Path):
    def refusal_of(race_id: str) -> RefusalCode | None:
        try:
            code = RaceStore(root / race_id).eligibility
        except (OSError, ValueError, KeyError):
            return None  # no such race folder: nothing to refuse
        return None if code == "ok" else RefusalCode(code)

    return refusal_of


@pytest.fixture(params=["advanced_ecm_v1"])
def backend(request, strategy_clean_root, strategy_cfg):
    store = RaceStore(strategy_clean_root / "2024_monza")
    return track_b_factory(
        store,
        strategy_cfg,
        not_eligible=RaceNotEligible,
        refusal_of=_refusal_of(strategy_clean_root),
    )

"""PLUG POINTS ONLY (EXPERIMENTAL, MODELLED / ASSUMED). No networking, no live feed, no dashboard.

The real-time source (OpenF1 or a live feed) and the dashboard come later (W8/W9). Until then the only source is
ReplayTelemetrySource, which replays a recorded World race as if it were live. Its outputs are simulated data:
MODELLED, never measured, and the suggestions come from a learned agent trained on the simplified Lab toy model.

Mapping caveats: a World race is 58 laps and the learning environment is 30; lap numbers are rescaled by fraction.
World tyre_age_laps counts the current lap from 1, so the env's "completed laps on set" is tyre_age_laps - 1 (ASSUMED).
Gaps are not in the replay mapping and are None.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from parc.learn.env_pit import COMPOUNDS, STAY, PitParams, Realised, legal_moves, optimal_from

CAVEAT = (
    "EXPERIMENTAL. Suggestions come from a learning agent and a hindsight-free exact oracle on the simplified Lab "
    "toy race model with ASSUMED coefficients, not the World and not a real strategy call. Replay of a World race: "
    "MODELLED. The real-time source and dashboard come in W8/W9. A person makes the call."
)


@dataclass(frozen=True)
class LiveRaceState:
    lap: int
    total_laps: int | None
    tyre_age: int  # completed laps on the current set
    compound: str  # S, M, H, I, W or "?"
    sc: bool  # SC or VSC deployed on this lap
    gap_ahead_s: float | None = None
    gap_behind_s: float | None = None
    energy_mj: float | None = None  # ESTIMATED battery energy, MODELLED
    source: str = "replay"


class LiveTelemetrySource(Protocol):
    def snapshot(self) -> LiveRaceState | None:
        """Current state. None when no more data."""
        ...


class ReplayTelemetrySource:
    """Replays one car's laps from a recorded World race, one lap per snapshot() call (read-only inputs)."""

    def __init__(self, race_json: Path, laps_json: Path | None = None, driver: str | None = None):
        race_json = Path(race_json)
        laps_json = Path(laps_json) if laps_json else race_json.with_name("laps.json")
        race = json.loads(race_json.read_text())
        laps = json.loads(laps_json.read_text())
        self.total_laps = int(race.get("inputs", {}).get("laps", 0)) or None
        self.driver = driver or (race.get("final_order") or [None])[0]
        rows = sorted(
            (r for r in laps if r.get("driver_id") == self.driver),
            key=lambda r: r["lap_number"],
        )
        if not rows:
            raise ValueError(f"no laps for driver {self.driver!r} in {laps_json}")
        self._rows = rows
        self._i = 0

    def reset(self) -> None:
        self._i = 0

    def snapshot(self) -> LiveRaceState | None:
        if self._i >= len(self._rows):
            return None
        r = self._rows[self._i]
        self._i += 1
        compound = r.get("compound_id") or "?"
        compound = compound.upper()[:1] if compound else "?"
        energy = r.get("energy_end_mj")
        return LiveRaceState(
            lap=int(r["lap_number"]),
            total_laps=self.total_laps,
            tyre_age=max(int(r.get("tyre_age_laps", 1)) - 1, 0),
            compound=compound,
            sc=r.get("track_state", "green") != "green",
            energy_mj=float(energy) if energy is not None else None,
        )


@dataclass(frozen=True)
class Suggestion:
    policy_action: int
    policy_label: str
    oracle_action: int
    oracle_label: str
    oracle_plan_first_pit_lap: int | None
    env_lap: int
    caveat: str


def _label(a: int) -> str:
    return "stay out" if a == STAY else f"pit to {COMPOUNDS[a - 1]}"


class SimulationMapper:
    """Maps a LiveRaceState into the env state; returns the policy's and the oracle's suggestion."""

    def __init__(self, agent, env_params: dict | None = None):
        self.agent = agent
        self.p = PitParams(**(env_params or {}))
        self._seen: list[str] = []
        self._stops = 0

    def to_env_obs(self, live: LiveRaceState) -> dict:
        n = self.p.laps
        total = live.total_laps or n
        env_lap = max(1, min(n, round(live.lap / total * n)))
        comp = live.compound if live.compound in COMPOUNDS else COMPOUNDS[self.p.start_compound]
        if not self._seen:
            self._seen.append(comp)
        elif comp != self._seen[-1]:
            self._seen.append(comp)
            self._stops += 1
        used = sorted(set(self._seen), key=COMPOUNDS.index)
        mask = sum(1 << COMPOUNDS.index(c) for c in used)
        ci = COMPOUNDS.index(comp)
        legal = legal_moves(self.p, env_lap, mask, min(self._stops, self.p.max_stops))
        return {
            "lap": env_lap,
            "laps_left": n - env_lap + 1,
            "tyre_age": min(live.tyre_age, n),
            "compound": comp,
            "compound_index": ci,
            "compounds_used": used,
            "mask": mask,
            "rule_met": len(used) >= self.p.two_compound_min,
            "stops": min(self._stops, self.p.max_stops),
            "sc": live.sc,
            "legal_actions": legal,
        }

    def suggest(self, live: LiveRaceState) -> Suggestion:
        obs = self.to_env_obs(live)
        policy_a = self.agent.act(obs, explore=False)
        p = self.p
        # Oracle from the current state with the mean hidden draw and SC known only for the current lap.
        real = Realised(
            deg_mult=1.0,
            pit_loss_s=sum(p.pit_loss_range) / 2,
            sc=tuple(obs["sc"] if i == obs["lap"] - 1 else False for i in range(p.laps)),
        )
        cost, plan = optimal_from(p, real, obs["lap"], obs["compound_index"], obs["tyre_age"], obs["mask"], obs["stops"])
        oracle_a = plan[0]
        first_pit = None
        for k, a in enumerate(plan):
            if a != STAY:
                first_pit = obs["lap"] + k
                break
        return Suggestion(
            policy_action=policy_a,
            policy_label=_label(policy_a),
            oracle_action=oracle_a,
            oracle_label=_label(oracle_a),
            oracle_plan_first_pit_lap=first_pit,
            env_lap=obs["lap"],
            caveat=CAVEAT,
        )


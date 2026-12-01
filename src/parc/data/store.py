"""The cut-safe reader of one race's clean tables.

Every read takes a Cut. The knowledge cut is a time cut (CLAUDE.md invariant 3; docs/DECISIONS.md):
the cut moment `cut_moment_s(cut)` is the session time at which the first car (the leader)
completes lap `cut.lap`, the least `lap_end_s` of the race lap rows numbered `cut.lap`. Cut 0 is
before the race start and shows no race rows. `table(name, cut)` returns only what had happened at
or before the cut moment:

- a table with `lap_end_s` (laps, features): the rows whose lap ended at or before the cut moment.
  A rival's lap `cut.lap` that ends after the leader's is hidden; a lapped car's earlier laps are
  shown once they have ended. In `laps`, an in-lap's `pit_lane_s` (pit exit minus pit entry, an
  event of the next lap) is shown only once the out-lap has ended too;
- a table with `session_time_s` (positions): the samples at or before the cut moment;
- a table with `time_s` (race_control, weather): the rows at or before the cut moment; their `lap`
  column stays the label of the leader's lap in progress;
- a table keyed by `driver` and `lap` only (car_data_clean, quality_counts): the rows of a driver
  lap whose lap row is shown;
- `results` only when `cut.lap == total_laps`; `track_outline` (the leader's lap 1) from cut 1;
- `zones` (circuit facts) at every cut.

`features.parquet` (feature_view at the last lap, written by the DVC features stage) is cut by its
`lap_end_s` with the same rule; since no feature row reads anything after its own lap end, the
result equals `feature_view(store, cut)` (tests/test_features.py checks it).

`weekend_table` returns the weekend sessions, which end before the race starts and so are visible
at every cut. Neither returns a row of the other kind.

Layout of data/clean/<race_id>/: <name>.parquet per table, eligibility.json, manifest.json
(with `total_laps`). Tables with a `role` column mix race and weekend rows: role == "race" rows are
race rows, the others weekend rows.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from parc.core import Cut, RefusalCode
from parc.data.models import RaceNotEligible

RESULTS = "results"
OUTLINE = "track_outline"
LAPS = "laps"
STATIC_TABLES = {"zones"}  # circuit facts, not race rows
WEEKEND_ONLY = {"weekend_laps", "long_runs"}  # never contain a race row


class RaceStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._elig = json.loads((self.root / "eligibility.json").read_text(encoding="utf-8"))
        self._manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))

    # --- facts about the race that are not rows ---
    @property
    def race_id(self) -> str:
        return self._manifest.get("race_id", self.root.name)

    @property
    def eligibility(self) -> str:
        return self._elig["race"]

    @property
    def total_laps(self) -> int:
        return int(self._manifest["total_laps"])

    def _require_eligible(self) -> None:
        if self.eligibility != "ok":
            raise RaceNotEligible(RefusalCode(self.eligibility))

    def _read(self, name: str) -> pd.DataFrame:
        path = self.root / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"table {name!r} is not in {self.root}")
        return pd.read_parquet(path)

    def _race_rows(self, name: str) -> pd.DataFrame:
        df = self._read(name)
        if "role" in df.columns:
            df = df[df["role"] == "race"]
        return df

    def _check_cut(self, cut: Cut) -> None:
        if cut.race_id != self.race_id:
            raise ValueError(f"cut is for {cut.race_id!r}, this store holds {self.race_id!r}")
        if cut.lap > self.total_laps:
            raise ValueError(f"cut at lap {cut.lap}, but the race has {self.total_laps} laps")

    # --- the cut moment ---
    def cut_moment_s(self, cut: Cut) -> float | None:
        """Session time at which the leader completes lap `cut.lap`; None at cut 0 (before the
        start, when no race row is visible). When the leader's own lap row has no time, it is the
        earliest lap-end time among the rows numbered `cut.lap` that have one; when no row of that
        number has a time, a ValueError names the lap."""
        self._require_eligible()
        self._check_cut(cut)
        if cut.lap == 0:
            return None
        laps = self._race_rows(LAPS)
        ends = laps.loc[laps["lap"] == cut.lap, "lap_end_s"].dropna()
        if ends.empty:
            raise ValueError(
                f"lap {cut.lap} has no timed lap in the race (no car has a lap-end time for that "
                "lap number), so there is no cut moment for it"
            )
        return float(ends.min())

    def _visible_laps(self, t_cut: float | None) -> pd.DataFrame:
        laps = self._race_rows(LAPS)
        if t_cut is None:
            return laps.iloc[0:0]
        return laps[laps["lap_end_s"] <= t_cut]

    # --- reads ---
    def table(self, name: str, cut: Cut) -> pd.DataFrame:
        """Race rows visible at the cut (see the module docstring)."""
        self._require_eligible()
        self._check_cut(cut)
        if name in WEEKEND_ONLY:
            raise ValueError(f"{name!r} is a weekend table; use weekend_table")
        df = self._read(name)
        if name in STATIC_TABLES:
            return df
        if "role" in df.columns:
            df = df[df["role"] == "race"]
        if name == RESULTS:
            return df if cut.lap >= self.total_laps else df.iloc[0:0]
        if name == OUTLINE:
            return df if cut.lap >= 1 else df.iloc[0:0]
        t_cut = self.cut_moment_s(cut)
        if t_cut is None:
            return df.iloc[0:0].reset_index(drop=True)
        if "lap_end_s" in df.columns:
            out = df[df["lap_end_s"] <= t_cut]
            if name == LAPS:
                out = _hide_unfinished_pit_lane(out)
        elif "session_time_s" in df.columns:
            out = df[df["session_time_s"] <= t_cut]
        elif "time_s" in df.columns:
            out = df[df["time_s"] <= t_cut]
        elif {"driver", "lap"} <= set(df.columns):
            shown = self._visible_laps(t_cut)
            keys = pd.MultiIndex.from_frame(df[["driver", "lap"]].astype({"lap": "int64"}))
            seen = pd.MultiIndex.from_frame(shown[["driver", "lap"]].astype({"lap": "int64"}))
            out = df[np.asarray(keys.isin(seen))]
        else:
            raise ValueError(f"race table {name!r} has no time or lap key, so it cannot be cut")
        return out.reset_index(drop=True)

    def weekend_table(self, name: str, cut: Cut) -> pd.DataFrame:
        """Weekend-session rows, visible at every cut. Never a race row."""
        self._require_eligible()
        self._check_cut(cut)
        df = self._read(name)
        if "role" in df.columns:
            df = df[df["role"] != "race"]
        elif name not in WEEKEND_ONLY:
            raise ValueError(f"{name!r} has no role column, so it holds no weekend rows")
        return df.reset_index(drop=True)


def _hide_unfinished_pit_lane(laps: pd.DataFrame) -> pd.DataFrame:
    """Blank an in-lap's pit_lane_s until the driver's next lap (the out-lap) is shown too: the pit
    exit happens during the out-lap, after the in-lap's end."""
    if "pit_lane_s" not in laps.columns or laps.empty:
        return laps
    shown = set(zip(laps["driver"], laps["lap"].astype(int), strict=True))
    has_next = np.array(
        [(d, int(n) + 1) in shown for d, n in zip(laps["driver"], laps["lap"], strict=True)]
    )
    return laps.assign(pit_lane_s=laps["pit_lane_s"].where(has_next))

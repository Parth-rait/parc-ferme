"""The cut-safe views behind two of the A4 MCP tools (PLAN_TRACK_A.md Task A4): `race_state` for
`get_race_state` and `compare_laps` for `compare_laps`. The server (`parc.mcp.server`) only parses
arguments and maps errors; every read and every number is made here, in code.

What the views read. Every race read goes through `RaceStore.table(name, cut)`, so nothing after the
cut moment (the session time at which the leader completes lap `cut.lap`) reaches them; the weekend
sessions come through `RaceStore.weekend_table`, which never holds a race row. Feature columns (lap
time, gaps, tyre age, coasting) come from `parc.features.feature_view`, the one served feature
function, so the A1 skew test repeats through MCP. Car positions come from
`parc.features.positions_at_cut`.

Dashboard additions to `race_state` (A5): `gap_trace` (gap to leader per lap), `pace_by_tyre_age`
(clean-lap time against tyre age per stint), `track_outline` (the store's outline, hidden before cut
1, with the cars of the positions block) and `not_yet_timed` (cars seen in the position samples
with no lap row visible yet). All are built from the same cut-filtered reads as the rest of the
view.

Figures. Every number a user sees is a `Figure` (invariant 1) inside a `{label, figure}` pair. Every
figure here is known at its cut, so its mode is `ex_ante` and its label ends with `[ex_ante]`
(invariant 4). Timing values (lap and sector times, speed traps, gaps, lap numbers, positions,
weather samples, track status codes) are `MEASURED`; anything this module or the feature module
derives (an order, a count, a tyre age filled in a stint, a distance, a zone time, coasting %) is
`INFERRED` with a caveat. A missing value (NaN) is `None`, never a made-up number. Traces are tagged
series (`{label, unit, evidence, source, caveat, mode, values}`), one value per car-data sample.

Distance. A trace's distance is the clean table's `car_data_clean.distance_m`, which
`parc.data.clean` writes with `parc.data.distance.lap_distance_m` (the one definition of lap
distance; `parc.features.lap_distance` delegates to it too). It is not recomputed here: the store
does not hold the circuit's official length or sector bounds. Samples are not resampled or
interpolated; "distance-aligned" means each sample carries its distance, so the traces of different
laps share one x-axis.

Assumptions (`ASSUMED`, stated in the caveats): the order at the cut is laps completed, then the time
the last one ended; the qualifying classification at cut 0 is each driver's best timed lap in the
qualifying session, which is not the official knockout classification and not the starting grid.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from parc.core import Cut, Figure, RefusalCode
from parc.data.models import RaceNotEligible
from parc.data.quality import QualityReport, quality_report
from parc.data.store import RaceStore
from parc.features import LongRunParams, feature_view, long_runs, positions_at_cut, zones_of

MODE = "ex_ante"
MIN_SELECTIONS, MAX_SELECTIONS = 2, 4

TRACK_STATUS_MEANING = {
    "1": "green",
    "2": "yellow",
    "3": "unknown code 3",
    "4": "safety car",
    "5": "red flag",
    "6": "virtual safety car deployed",
    "7": "virtual safety car ending",
}

CAVEAT_ORDER = (
    "Order at the cut moment, inferred from laps completed and then the time the last one ended; "
    "this ordering rule is assumed."
)
CAVEAT_TYRE_AGE = (
    "FastF1's tyre life; a missing value is filled from the stint by parc.features.tyre_age."
)
CAVEAT_COUNT = "Counted in code from the lap rows visible at the cut."
CAVEAT_QUALI_ORDER = (
    "Ranked by each driver's best timed lap in the qualifying session. This is not the official "
    "knockout classification and not the starting grid: grid penalties and deleted laps are not "
    "in the data."
)
CAVEAT_DISTANCE = (
    "Distance along the lap, integrated from speed and rescaled to the official lap length "
    "(parc.data.distance); not a measured position."
)
CAVEAT_ZONE_TIME = (
    "Time in the zone, summed from the car-data sample intervals (each interval counted in the zone "
    "of the sample that ends it); resolution is one sample."
)
CAVEAT_COASTING = (
    "Share of samples with throttle below 95, brake off and speed above 180 km/h "
    "(parc.features.coasting_pct; the thresholds are assumed)."
)
CAVEAT_CLEAN_LAPS = (
    "Clean laps only (parc.features.is_clean_lap: green, dry compound, no pit in or out, not lap 1, "
    "gap ahead above 1.5 s; the thresholds are assumed)."
)
CAVEAT_OUTLINE = (
    "The leader's own lap 1 position samples, drawn as the circuit outline; not an official map."
)
CAVEAT_LONG_RUNS = (
    "Stints with enough representative laps (parc.features.long_runs; the thresholds are assumed)."
)


class LapNotVisible(ValueError):
    """A selected lap had not ended at the cut moment (or was never run): refused, never shown."""


# ---- small helpers ------------------------------------------------------------------------


def _clean(value):
    """A JSON-able Python scalar, or None for a missing value."""
    if value is None:
        return None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer, int)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        v = float(value)
        return None if math.isnan(v) or math.isinf(v) else v
    if value is pd.NA or value is pd.NaT:
        return None
    return value


def _label(text: str) -> str:
    return f"{text} [{MODE}]"


def _fig(
    value,
    unit: str,
    evidence: str,
    source: str,
    label: str,
    caveat: str | None = None,
) -> dict | None:
    """A `{label, figure}` pair, or None when the value is missing."""
    v = _clean(value)
    if v is None:
        return None
    if isinstance(v, bool):
        v = "yes" if v else "no"
    fig = Figure(value=v, unit=unit, evidence=evidence, source=source, caveat=caveat, mode=MODE)
    return {"label": _label(label), "figure": fig.model_dump(mode="json")}


def _series(values, unit: str, evidence: str, source: str, label: str, caveat=None) -> dict:
    return {
        "label": _label(label),
        "unit": unit,
        "evidence": evidence,
        "source": source,
        "caveat": caveat,
        "mode": MODE,
        "values": [_clean(v) for v in values],
    }


def _require_eligible(store: RaceStore) -> None:
    if store.eligibility != "ok":
        raise RaceNotEligible(RefusalCode(store.eligibility))


def _jsonable(obj: dict) -> dict:
    """Fail loudly on anything that is not plain JSON (a NaN, a numpy scalar)."""
    json.dumps(obj, allow_nan=False)
    return obj


# ---- race_state ---------------------------------------------------------------------------


def race_state(
    store: RaceStore,
    cut: Cut,
    *,
    weekend_prior_on: bool,
    long_runs_params: LongRunParams | None = None,
) -> dict:
    """The race at the cut: timing tower, gaps, stints, track status, weather and car positions, the
    race's eligibility and, when the weekend prior is on, its weekend coverage. At cut 0 the race
    has not started: the tower shows the qualifying classification, labelled as such, and there
    are no positions. `long_runs_params` are the weekend prior's long-run thresholds (the caller's
    strategy config; the repository default when none). Raises RaceNotEligible for a refused race, ValueError for a bad cut."""
    t_cut = store.cut_moment_s(cut)  # checks eligibility and the cut first
    fv = feature_view(store, cut)
    laps = store.table("laps", cut)
    try:
        positions = store.table("positions", cut)
    except FileNotFoundError:
        positions = None
    pos = positions_at_cut(positions, laps, cut) if positions is not None else None
    retired = dict(pos.attrs.get("retired", {})) if pos is not None else {}

    out = {
        "race_id": store.race_id,
        "cut_lap": cut.lap,
        "race_laps": _fig(
            store.total_laps,
            "laps",
            "MEASURED",
            "manifest.total_laps (the race distance in force at the start)",
            "Race distance",
        ),
        "cut_moment_s": _fig(
            t_cut,
            "s",
            "MEASURED",
            "laps.lap_end_s (session time the leader completed the cut lap)",
            f"Cut moment, end of the leader's lap {cut.lap}",
        ),
        "eligibility": {"race": store.eligibility},
        "timing_tower": (
            _qualifying_tower(store, cut) if cut.lap == 0 else _race_tower(fv, cut, retired, pos)
        ),
        "stints": _stints(fv),
        "track_status": _track_status(fv, cut),
        "weather": _weather(store, cut),
        "positions": _positions(pos, cut, positions is not None),
        "weekend_coverage": _weekend_coverage(store, cut, long_runs_params)
        if weekend_prior_on
        else None,
    }
    # A5 dashboard additions: built from the same cut-filtered reads (fv, pos) and the store's
    # cut-gated outline, never from a full-race read.
    out["gap_trace"] = _gap_trace(fv)
    out["pace_by_tyre_age"] = _pace_by_tyre_age(fv)
    out["track_outline"] = _track_outline(store, cut, out["positions"])
    out["not_yet_timed"] = _not_yet_timed(fv, pos, retired, cut)
    return _jsonable(out)


def _race_tower(fv: pd.DataFrame, cut: Cut, retired: dict, pos) -> dict:
    last = fv.sort_values(["driver", "lap"], kind="stable").groupby("driver").tail(1)
    last = last.sort_values(["lap", "lap_end_s", "driver"], ascending=[False, True, True])
    pits = fv.groupby("driver")["pit_in"].apply(lambda s: int(s.fillna(False).astype(bool).sum()))
    rows = []
    for order, r in enumerate(last.itertuples(index=False), start=1):
        d = str(r.driver)
        if pos is None:
            status = "unknown (no position data)"
        else:
            status = "retired" if d in retired else "running"
        rows.append(
            {
                "driver": d,
                "status": status,
                "order": _fig(order, "place", "INFERRED", "parc.mcp.views", "Order", CAVEAT_ORDER),
                "position": _fig(
                    r.position, "place", "MEASURED", "laps.position", "Position at last lap end"
                ),
                "lap": _fig(r.lap, "lap", "MEASURED", "laps.lap", "Laps completed"),
                "last_lap_time": _fig(
                    r.lap_time_s, "s", "MEASURED", "feature_view.lap_time_s", "Last lap time"
                ),
                "gap_to_leader": _fig(
                    r.gap_leader_s, "s", "MEASURED", "feature_view.gap_leader_s", "Gap to leader"
                ),
                "gap_ahead": _fig(
                    r.gap_ahead_s,
                    "s",
                    "MEASURED",
                    "feature_view.gap_ahead_s (lap-end session times, same lap number)",
                    "Gap to the car ahead on the road at the line",
                ),
                "compound": _fig(r.compound, "compound", "MEASURED", "laps.compound", "Compound"),
                "stint": _fig(r.stint, "stint", "MEASURED", "laps.stint", "Stint"),
                "tyre_age": _fig(
                    r.tyre_age,
                    "laps",
                    "INFERRED",
                    "feature_view.tyre_age",
                    "Tyre age",
                    CAVEAT_TYRE_AGE,
                ),
                "pit_stops": _fig(
                    pits.get(d, 0), "stops", "INFERRED", "laps.pit_in", "Pit stops", CAVEAT_COUNT
                ),
            }
        )
    return {
        "kind": "race",
        "label": _label(f"Timing tower at the end of the leader's lap {cut.lap}"),
        "rows": rows,
    }


def _qualifying_tower(store: RaceStore, cut: Cut) -> dict:
    label = _label(
        "Qualifying classification by best qualifying lap time (not the starting grid); "
        "the race has not started"
    )
    wl = store.weekend_table("weekend_laps", cut)
    q = wl[(wl["role"] == "qualifying") & wl["lap_time_s"].notna()] if len(wl) else wl
    if q.empty:
        return {
            "kind": "qualifying_classification",
            "label": label,
            "rows": [],
            "note": "no qualifying laps in the weekend tables (session missing or excluded)",
        }
    best = (
        q.sort_values(["lap_time_s", "driver"], kind="stable")
        .groupby("driver", sort=False)
        .head(1)
        .sort_values(["lap_time_s", "driver"], kind="stable")
    )
    rows = []
    for order, r in enumerate(best.itertuples(index=False), start=1):
        rows.append(
            {
                "driver": str(r.driver),
                "order": _fig(
                    order,
                    "place",
                    "INFERRED",
                    "parc.mcp.views",
                    "Qualifying order",
                    CAVEAT_QUALI_ORDER,
                ),
                "best_lap_time": _fig(
                    r.lap_time_s,
                    "s",
                    "MEASURED",
                    f"weekend_laps.lap_time_s ({r.session})",
                    "Best qualifying lap time",
                ),
                "session": str(r.session),
            }
        )
    return {"kind": "qualifying_classification", "label": label, "rows": rows}


def _stints(fv: pd.DataFrame) -> list[dict]:
    out = []
    for d, g in fv.groupby("driver", sort=True):
        stints = []
        for s, h in g.sort_values("lap").groupby("stint", sort=True):
            stints.append(
                {
                    "stint": _fig(s, "stint", "MEASURED", "laps.stint", "Stint"),
                    "compound": _fig(
                        h["compound"].iloc[0], "compound", "MEASURED", "laps.compound", "Compound"
                    ),
                    "fresh_tyre": _fig(
                        h["fresh_tyre"].iloc[0],
                        "flag",
                        "MEASURED",
                        "laps.fresh_tyre",
                        "Fresh set at stint start",
                    ),
                    "first_lap": _fig(
                        h["lap"].min(), "lap", "MEASURED", "laps.lap", "First lap of stint"
                    ),
                    "last_lap_at_cut": _fig(
                        h["lap"].max(), "lap", "MEASURED", "laps.lap", "Last lap of stint so far"
                    ),
                    "laps_at_cut": _fig(
                        len(h), "laps", "INFERRED", "laps.lap", "Laps in stint so far", CAVEAT_COUNT
                    ),
                }
            )
        out.append({"driver": str(d), "stints": stints})
    return out


def _track_status(fv: pd.DataFrame, cut: Cut) -> dict | None:
    if cut.lap == 0 or fv.empty:
        return {"note": "the race has not started", "code": None, "meaning": [], "history": []}
    fv = fv[fv["lap"] <= cut.lap]  # explicit: nothing after the cut reaches the history
    lead = fv[fv["lap"] == cut.lap].sort_values("lap_end_s", kind="stable").iloc[0]
    code = lead["track_status"]
    code = None if pd.isna(code) else str(code)
    meaning = sorted({TRACK_STATUS_MEANING.get(c, f"code {c}") for c in (code or "")})
    history = []
    for n, g in fv.sort_values(["lap", "lap_end_s"], kind="stable").groupby("lap", sort=True):
        c = g.iloc[0]["track_status"]  # the leader's lap: the earliest lap_end_s row
        c = None if pd.isna(c) else str(c)
        history.append(
            {
                "lap": int(n),
                "code": c,
                "meaning": sorted({TRACK_STATUS_MEANING.get(x, f"code {x}") for x in (c or "")}),
            }
        )
    return {
        "history": history,
        "history_evidence": "MEASURED",
        "history_source": "laps.track_status (leader's lap)",
        "code": _fig(
            code,
            "status code",
            "MEASURED",
            "laps.track_status (codes seen during the leader's lap)",
            f"Track status on the leader's lap {cut.lap}",
        ),
        "meaning": meaning,
    }


_WEATHER = [
    ("air_temp_c", "degC", "Air temperature"),
    ("track_temp_c", "degC", "Track temperature"),
    ("humidity", "%", "Humidity"),
    ("pressure", "mbar", "Air pressure"),
    ("wind_speed", "m/s", "Wind speed"),
    ("wind_direction", "deg", "Wind direction"),
    ("rainfall", "flag", "Rainfall recorded"),
]


def _weather(store: RaceStore, cut: Cut) -> dict:
    w = store.table("weather", cut)
    if w.empty:
        return {"note": "no race weather sample at or before the cut (the race has not started)"}
    r = w.sort_values("time_s", kind="stable").iloc[-1]
    out: dict = {
        "sample_time_s": _fig(
            r["time_s"], "s", "MEASURED", "weather.time_s", "Session time of the weather sample"
        )
    }
    for col, unit, text in _WEATHER:
        if col in w.columns:
            out[col] = _fig(r[col], unit, "MEASURED", f"weather.{col}", text)
    return out


def _positions(pos, cut: Cut, has_table: bool) -> dict:
    if cut.lap == 0:
        return {"cars": [], "retired": [], "note": "race not started"}
    if not has_table or pos is None:
        return {"cars": [], "retired": [], "note": "no position data for this race"}
    src = "positions (last sample at or before the cut moment; parc.features.positions_at_cut)"
    cars = []
    for r in pos.itertuples(index=False):
        cars.append(
            {
                "driver": str(r.driver),
                "lap": _fig(r.lap, "lap", "MEASURED", "positions.lap", "Lap of the sample"),
                "session_time_s": _fig(
                    r.session_time_s, "s", "MEASURED", src, "Session time of the sample"
                ),
                "x_m": _fig(r.x_m, "m", "MEASURED", src, "Map x"),
                "y_m": _fig(r.y_m, "m", "MEASURED", src, "Map y"),
                "z_m": _fig(r.z_m, "m", "MEASURED", src, "Map z"),
            }
        )
    retired = [
        {
            "driver": str(d),
            "last_lap": _fig(n, "lap", "MEASURED", "laps.lap", "Last lap completed"),
        }
        for d, n in sorted(pos.attrs.get("retired", {}).items())
    ]
    return {
        "cars": cars,
        "retired": retired,
        "no_position_yet": [str(d) for d in pos.attrs.get("no_position", [])],
        "note": None,
    }


def _gap_trace(fv: pd.DataFrame) -> list[dict]:
    """Gap to the leader per lap, from the lap rows visible at the cut (feature_view at the cut):
    one record per lap number, each listing the drivers whose lap of that number had ended. The
    last record is the cut lap; empty at cut 0."""
    out = []
    for n, g in fv.sort_values(["lap", "driver"], kind="stable").groupby("lap", sort=True):
        out.append(
            {
                "lap": int(n),
                "gaps": [
                    {
                        "driver": str(r.driver),
                        "gap_to_leader": _fig(
                            r.gap_leader_s,
                            "s",
                            "MEASURED",
                            "feature_view.gap_leader_s",
                            f"Gap to leader at the end of lap {int(n)}",
                        ),
                    }
                    for r in g.itertuples(index=False)
                ],
            }
        )
    return out


def _pace_by_tyre_age(fv: pd.DataFrame) -> list[dict]:
    """Lap time against tyre age per driver and stint, clean laps only (feature_view.is_clean_lap),
    from the lap rows visible at the cut."""
    clean = fv[fv["is_clean_lap"].fillna(False).astype(bool)] if len(fv) else fv
    out = []
    for d, g in clean.groupby("driver", sort=True):
        stints = []
        for s, h in g.sort_values("lap", kind="stable").groupby("stint", sort=True):
            points = [
                {
                    "lap": _fig(r.lap, "lap", "MEASURED", "laps.lap", "Lap"),
                    "tyre_age": _fig(
                        r.tyre_age,
                        "laps",
                        "INFERRED",
                        "feature_view.tyre_age",
                        "Tyre age",
                        CAVEAT_TYRE_AGE,
                    ),
                    "lap_time": _fig(
                        r.lap_time_s, "s", "MEASURED", "feature_view.lap_time_s", "Lap time"
                    ),
                }
                for r in h.itertuples(index=False)
            ]
            stints.append(
                {
                    "stint": _fig(s, "stint", "MEASURED", "laps.stint", "Stint"),
                    "compound": _fig(
                        h["compound"].iloc[0], "compound", "MEASURED", "laps.compound", "Compound"
                    ),
                    "points": points,
                }
            )
        out.append(
            {
                "driver": str(d),
                "label": _label(f"{d}: clean-lap time against tyre age, by stint"),
                "caveat": CAVEAT_CLEAN_LAPS,
                "stints": stints,
            }
        )
    return out


def _track_outline(store: RaceStore, cut: Cut, positions_block: dict) -> dict:
    """The circuit outline (the store's `track_outline`, hidden before cut 1) as one tagged series
    of [x, y, z] points (z is the height; [x, y] for a store built before D78), and the cars of the
    positions block."""
    cars = positions_block["cars"]
    message = positions_block.get("note")
    try:
        ol = store.table("track_outline", cut)
    except FileNotFoundError:
        ol = None
    columns = ["x_m", "y_m"]
    if ol is not None and "z_m" in ol.columns:
        columns.append("z_m")
    if ol is None or cut.lap == 0:
        points = []
    else:
        points = [[_clean(v) for v in row] for row in zip(*(ol[c] for c in columns), strict=True)]
        points = [p for p in points if None not in p]
    if ol is None and message is None:
        message = "no track outline for this race"
    sectors, pit_lane = None, None
    if ol is not None and cut.lap > 0 and points:
        sectors = _track_sectors(store, cut, len(ol), len(points))
        pit_lane = _track_pit_lane(store, cut, columns, points)
    return {
        "label": _label("Track map at the cut"),
        "outline": {
            "label": _label(
                "Track outline (map x, y, z)" if len(columns) == 3 else "Track outline (map x, y)"
            ),
            "unit": "m",
            "evidence": "MEASURED",
            "source": "track_outline (the leader's lap 1 position samples)",
            "caveat": CAVEAT_OUTLINE,
            "mode": MODE,
            "columns": columns,
            "values": points,
        },
        "sectors": sectors,
        "pit_lane": pit_lane,
        "cars": cars,
        "message": message,
    }


PIT_LANE_OFF_TRACK_M = (
    12.0  # a sample this far from every outline point is off the racing line; ASSUMED
)
PIT_LANE_MIN_POINTS = (
    10  # fewest consecutive off-line samples that make a clean pit-lane run; ASSUMED
)
CAVEAT_SECTORS = (
    "Where the timing sectors end on the outline: the leader's lap 1 sector times (measured) place "
    "two moments, and each is matched to the nearest position sample in time. Lap 1 sector 1 is "
    "untimed in the race, so its end is the lap end minus the sector 2 and 3 times."
)
CAVEAT_PIT_LANE = (
    "The pit lane as one car drove it: the first completed stop whose position samples, around the "
    f"end of the in-lap, leave the outline by more than {PIT_LANE_OFF_TRACK_M:g} m for at least "
    f"{PIT_LANE_MIN_POINTS} consecutive samples. The distance and count are assumed; not an "
    "official map."
)


def _track_sectors(store: RaceStore, cut: Cut, n_outline: int, n_points: int) -> dict | None:
    """Outline indices where sectors 1 and 2 end, from the outline lap (the leader's lap 1) and its
    samples' times, or None. Lap 1 is visible from cut 1 exactly as the outline is."""
    try:
        positions = store.table("positions", cut)
    except FileNotFoundError:
        return None
    laps = store.table("laps", cut)
    first = laps[laps["lap"] == 1].dropna(subset=["lap_end_s"]).sort_values("lap_end_s")
    if first.empty or n_outline != n_points:
        return None
    row = first.iloc[0]
    s2, s3, end = row.get("s2_s"), row.get("s3_s"), row["lap_end_s"]
    if pd.isna(s2) or pd.isna(s3):
        return None
    one = positions[(positions["driver"] == row["driver"]) & (positions["lap"] == 1)]
    if len(one) != n_outline:
        return None
    t = one["session_time_s"].to_numpy(float)
    t_s2_end = float(end) - float(s3)
    t_s1_end = t_s2_end - float(s2)
    i1, i2 = (int(np.argmin(np.abs(t - v))) for v in (t_s1_end, t_s2_end))
    if not 0 < i1 < i2 < n_outline - 1:
        return None
    return {
        "label": _label("Sector ends on the outline"),
        "evidence": "INFERRED",
        "source": "laps.s2_s, laps.s3_s, laps.lap_end_s (leader lap 1) and positions.session_time_s",
        "caveat": CAVEAT_SECTORS,
        "mode": MODE,
        "ends": [i1, i2],
    }


def _distance_to_polyline(xy: np.ndarray, line: np.ndarray) -> np.ndarray:
    """Distance from each point of `xy` to the nearest segment of the polyline `line`."""
    a, b = line[:-1], line[1:]
    ab = b - a
    denom = np.maximum((ab**2).sum(1), 1e-12)
    t = np.clip(((xy[:, None, :] - a) * ab).sum(-1) / denom, 0.0, 1.0)
    near = a + t[..., None] * ab
    return np.sqrt(((xy[:, None, :] - near) ** 2).sum(-1)).min(axis=1)


def _track_pit_lane(store: RaceStore, cut: Cut, columns: list[str], points: list) -> dict | None:
    """The first completed pit stop (by the end of its out-lap) whose samples around the in-lap end
    leave the outline for a clean run, as a time-ordered polyline, or None. A stop counts only once
    its out-lap row is visible at the cut."""
    try:
        positions = store.table("positions", cut)
    except FileNotFoundError:
        return None
    laps = store.table("laps", cut).dropna(subset=["lap_end_s"])
    if not set(columns) <= set(positions.columns):
        return None
    stops = laps[laps["pit_in"].fillna(False).astype(bool) & laps["pit_lane_s"].notna()]
    outs = laps[laps["pit_out"].fillna(False).astype(bool)].set_index(["driver", "lap"])[
        "lap_end_s"
    ]
    track = np.asarray(points, float)[:, :2]
    done = []
    for r in stops.itertuples(index=False):
        out_end = outs.get((r.driver, r.lap + 1))
        if out_end is not None:
            done.append(
                (float(out_end), str(r.driver), int(r.lap), float(r.lap_end_s), float(r.pit_lane_s))
            )
    for _, driver, lap, in_end, lane in sorted(done):
        mine = positions[(positions["driver"] == driver) & positions["lap"].isin([lap, lap + 1])]
        mine = mine[
            (mine["session_time_s"] >= in_end - lane) & (mine["session_time_s"] <= in_end + lane)
        ]
        mine = mine.sort_values("session_time_s", kind="stable")
        if len(mine) < PIT_LANE_MIN_POINTS:
            continue
        xy = mine[["x_m", "y_m"]].to_numpy(float)
        d = _distance_to_polyline(xy, track)
        best: tuple[int, int] = (0, 0)
        start = None
        for i, off in enumerate([*(d > PIT_LANE_OFF_TRACK_M), False]):
            if off and start is None:
                start = i
            elif not off and start is not None:
                best = max(best, (i - start, start))
                start = None
        n, a = best
        if n < PIT_LANE_MIN_POINTS:
            continue
        rows = mine.iloc[a : a + n]
        return {
            "label": _label(
                "Pit lane (map x, y, z)" if len(columns) == 3 else "Pit lane (map x, y)"
            ),
            "unit": "m",
            "evidence": "INFERRED",
            "source": "positions of one car around its in-lap end, off the track outline",
            "caveat": CAVEAT_PIT_LANE,
            "mode": MODE,
            "columns": columns,
            "values": [
                [_clean(v) for v in row] for row in zip(*(rows[c] for c in columns), strict=True)
            ],
        }
    return None


def _not_yet_timed(fv: pd.DataFrame, pos, retired: dict, cut: Cut) -> list[str]:
    """Running cars seen in the position samples at the cut that have no lap row visible yet (at
    cut 1, every car but the leader: they are on lap 1). Empty at cut 0 and with no position
    data."""
    if cut.lap == 0 or pos is None:
        return []
    seen = set(map(str, pos["driver"])) | set(map(str, pos.attrs.get("no_position", [])))
    timed = set(map(str, fv["driver"])) if len(fv) else set()
    return sorted(seen - timed - set(map(str, retired)))


# ---- position_samples (D69) ---------------------------------------------------------------

POSITION_MAX_SAMPLES = 150  # per driver per window; ASSUMED (payload cap, D69)
POSITION_GAP_S = 2.0  # a step between raw samples longer than this is a gap; ASSUMED (D69)
POSITION_COLUMNS = ["t_s", "x_m", "y_m"]
CAVEAT_POSITION_SAMPLES = (
    "Raw position samples, never interpolated: t_s is the sample's session time minus the window "
    "start (both measured), rounded to 1 ms; x_m and y_m are as recorded, rounded to 1 cm, in the "
    "frame of the track outline. When a driver has more than the cap, every k-th sample is kept "
    "(k = ceil(raw count / cap)), plus the last one and both samples around each gap; nothing is "
    "added. A display may draw a line only between adjacent samples, and never across a gap."
)
CAVEAT_POSITION_CAP = "Payload cap chosen for the dashboard (D69); assumed, not measured."
CAVEAT_POSITION_GAP = (
    "A step longer than this between two raw samples is marked as a gap (the real feed's median "
    "step is about 0.24 s); the threshold is assumed (D69)."
)
CAVEAT_POSITION_COUNT = "Counted in code from the samples in the window."
CAVEAT_POSITION_START_LAP1 = (
    "For lap 1 the window starts at the first race position sample, which parc.data.clean writes "
    "from the race start."
)


def position_samples(store: RaceStore, cut: Cut) -> dict:
    """Every car's real position samples between the end of the leader's lap `cut.lap - 1` and the
    end of the leader's lap `cut.lap` (the cut moment), read at the cut (D69). The window is
    open at its start and closed at its end, so consecutive cuts never share a sample; for lap 1 it
    starts at the first race sample (the race start). Both bounds come from cut-filtered reads:
    the end is the store's cut moment, the start the least `lap_end_s` of the lap rows numbered
    `cut.lap - 1` that are visible at the cut. Per driver: an ordered list of `[t_s, x_m, y_m]`
    (`t_s` from the window start), downsampled only by dropping samples, and `gaps_before`, the
    indices `i` where the step from sample `i-1` to `i` is a gap in the raw feed. At cut 0 nothing
    is returned ("race not started"). Raises RaceNotEligible for a refused race and ValueError for a
    bad cut."""
    t_end = store.cut_moment_s(cut)  # checks eligibility and the cut first
    out: dict = {
        "race_id": store.race_id,
        "cut_lap": cut.lap,
        "lap": cut.lap,
        "from_lap": cut.lap - 1 if cut.lap >= 1 else None,
        "label": _label(
            f"Car positions from the end of the leader's lap {cut.lap - 1} to the end of lap "
            f"{cut.lap}"
            if cut.lap >= 1
            else "Car positions: the race has not started"
        ),
        "window_start_s": None,
        "window_end_s": None,
        "sampling": None,
        "drivers": [],
        "message": None,
    }
    if t_end is None:
        out["message"] = "race not started"
        return _jsonable(out)
    try:
        pos = store.table("positions", cut)  # samples at or before the cut moment only
    except FileNotFoundError:
        out["message"] = "no position data for this race"
        return _jsonable(out)
    if cut.lap == 1:
        t_start = float(pos["session_time_s"].min()) if len(pos) else t_end
        start_src = "positions.session_time_s (first race sample, the race start)"
        start_caveat = CAVEAT_POSITION_START_LAP1
        inside = pos["session_time_s"] >= t_start
    else:
        laps = store.table("laps", cut)
        prev = laps.loc[laps["lap"] == cut.lap - 1, "lap_end_s"].dropna()
        if prev.empty:
            raise ValueError(f"lap {cut.lap - 1} has no timed lap visible at the cut")
        t_start = float(prev.min())
        start_src = "laps.lap_end_s (session time the leader completed the previous lap)"
        start_caveat = None
        inside = pos["session_time_s"] > t_start
    win = pos[inside & (pos["session_time_s"] <= t_end)]
    out["window_start_s"] = _fig(
        t_start,
        "s",
        "MEASURED",
        start_src,
        f"Window start, end of the leader's lap {cut.lap - 1}",
        start_caveat,
    )
    out["window_end_s"] = _fig(
        t_end,
        "s",
        "MEASURED",
        "laps.lap_end_s (session time the leader completed the cut lap)",
        f"Window end, end of the leader's lap {cut.lap}",
    )
    cap = int(POSITION_MAX_SAMPLES)
    out["sampling"] = {
        "max_samples_per_driver": _fig(
            cap,
            "samples",
            "ASSUMED",
            "parc.mcp.views",
            "Sample cap per driver",
            CAVEAT_POSITION_CAP,
        ),
        "gap_threshold": _fig(
            POSITION_GAP_S,
            "s",
            "ASSUMED",
            "parc.mcp.views",
            "Gap threshold between samples",
            CAVEAT_POSITION_GAP,
        ),
    }
    for d, g in win.groupby("driver", sort=True):
        g = g.sort_values("session_time_s", kind="stable")
        g = g[g[["session_time_s", "x_m", "y_m"]].notna().all(axis=1)]
        g = g.drop_duplicates("session_time_s", keep="first")
        if g.empty:
            continue
        out["drivers"].append(_driver_samples(str(d), g, t_start, cap))
    return _jsonable(out)


def _driver_samples(driver: str, g: pd.DataFrame, t_start: float, cap: int) -> dict:
    t = g["session_time_s"].to_numpy(dtype=float)
    n = len(t)
    gap_at = np.flatnonzero(np.diff(t) > POSITION_GAP_S) + 1  # raw index after each gap
    stride = max(1, math.ceil(n / cap))
    keep = set(range(0, n, stride)) | {n - 1}
    for i in gap_at:  # keep both samples around a gap, so it stays marked at the same pair
        keep |= {int(i) - 1, int(i)}
    idx = np.array(sorted(keep), dtype=int)
    x = g["x_m"].to_numpy(dtype=float)[idx]
    y = g["y_m"].to_numpy(dtype=float)[idx]
    values = [
        [round(float(t[i] - t_start), 3), round(float(a), 2), round(float(b), 2)]
        for i, a, b in zip(idx, x, y, strict=True)
    ]
    pos_of = {int(r): k for k, r in enumerate(idx)}
    return {
        "driver": driver,
        "raw_count": _fig(
            n,
            "samples",
            "INFERRED",
            "positions",
            "Raw samples in the window",
            CAVEAT_POSITION_COUNT,
        ),
        "stride": _fig(
            stride,
            "samples",
            "INFERRED",
            "parc.mcp.views",
            "Every k-th raw sample kept",
            CAVEAT_POSITION_SAMPLES,
        ),
        "gaps_before": [pos_of[int(i)] for i in gap_at],
        "samples": {
            "label": _label(f"{driver}: position samples in the window"),
            "unit": "s, m, m",
            "evidence": "MEASURED",
            "source": "positions (session_time_s, x_m, y_m; samples at or before the cut moment)",
            "caveat": CAVEAT_POSITION_SAMPLES,
            "mode": MODE,
            "columns": POSITION_COLUMNS,
            "values": values,
        },
    }


def _weekend_coverage(store: RaceStore, cut: Cut, params: LongRunParams | None = None) -> dict:
    """Weekend sessions and their long runs per compound (visible at every cut). Sessions the
    eligibility step excluded are listed with their reason."""
    if params is None:
        from parc.strategy.config import load_strategy_config  # the prior's own thresholds

        params = load_strategy_config().weekend_params.long_runs
    wl = store.weekend_table("weekend_laps", cut)
    elig = json.loads((store.root / "eligibility.json").read_text(encoding="utf-8"))
    runs = long_runs(wl, params) if len(wl) else pd.DataFrame(columns=["session", "compound"])
    sessions = []
    present = set(wl["session"]) if len(wl) else set()
    for name, status in elig.get("sessions", {}).items():
        if status == "excluded":
            sessions.append(
                {
                    "session": name,
                    "role": None,
                    "status": "excluded",
                    "reason": elig.get("session_reasons", {}).get(name, "excluded"),
                }
            )
            continue
        if name not in present:
            continue  # the race itself, or a session with no laps
        g = wl[wl["session"] == name]
        r = runs[runs["session"] == name]
        per = {
            str(c): _fig(
                n,
                "runs",
                "INFERRED",
                "parc.features.long_runs",
                f"Long runs on {c}",
                CAVEAT_LONG_RUNS,
            )
            for c, n in r.groupby("compound").size().sort_index().items()
        }
        sessions.append(
            {
                "session": name,
                "role": str(g["role"].iloc[0]),
                "status": "ok",
                "reason": None,
                "timed_laps": _fig(
                    int(g["lap_time_s"].notna().sum()),
                    "laps",
                    "INFERRED",
                    "weekend_laps.lap_time_s",
                    "Timed laps",
                    CAVEAT_COUNT,
                ),
                "long_runs": per,
            }
        )
    return {"label": _label("Weekend coverage for the weekend prior"), "sessions": sessions}


# ---- compare_laps -------------------------------------------------------------------------

_SECTORS = [("s1", "s1_s", "Sector 1"), ("s2", "s2_s", "Sector 2"), ("s3", "s3_s", "Sector 3")]
_TRAPS = [
    ("speed_i1", "Speed trap, intermediate 1"),
    ("speed_i2", "Speed trap, intermediate 2"),
    ("speed_fl", "Speed at the finish line"),
    ("speed_st", "Speed trap"),
]
_TRACE_MEASURED = [
    ("t_lap_s", "s", "Time since lap start"),
    ("speed_kmh", "km/h", "Speed"),
    ("throttle", "%", "Throttle"),
    ("brake", "flag", "Brake"),
    ("gear", "gear", "Gear"),
    ("rpm", "rpm", "Engine speed"),
    ("drs", "code", "DRS"),
]


def _check_selections(selections) -> list[tuple[str, int]]:
    sels = list(selections)
    if not MIN_SELECTIONS <= len(sels) <= MAX_SELECTIONS:
        raise ValueError(
            f"compare_laps takes {MIN_SELECTIONS} to {MAX_SELECTIONS} selections of "
            f"(driver, lap); got {len(sels)}"
        )
    out = []
    for item in sels:
        try:
            d, n = item
        except (TypeError, ValueError):
            raise ValueError(f"a selection is (driver, lap); got {item!r}") from None
        if not isinstance(d, str) or not d:
            raise ValueError(f"a driver is a code such as 'LEC'; got {d!r}")
        if isinstance(n, bool) or not isinstance(n, (int, np.integer)):
            raise ValueError(f"a lap is a whole number; got {n!r}")
        out.append((d, int(n)))
    if len(set(out)) != len(out):
        raise ValueError(f"duplicate selection in {out}: each (driver, lap) may appear once")
    return out


def compare_cut_lap(selection_laps, total_laps: int) -> int:
    """The cut lap of `compare_laps` (owner decision, 3 Dec; a deviation from the plan's "the cut
    is the largest lap"): the largest selected lap plus one, capped at the race length. A rival's
    lap N has normally ended by the leader's end of lap N+1, so two cars on the same lap N can be
    compared. At the last lap of the race only the leader's lap is visible."""
    return min(max(int(n) for n in selection_laps) + 1, int(total_laps))


def compare_laps(
    store: RaceStore,
    selections: list[tuple[str, int]],
    quality: QualityReport | None = None,
) -> dict:
    """Compare 2 to 4 race laps, each (driver, lap). The cut is the largest selected lap plus one,
    capped at the race length (`compare_cut_lap`), and every read goes through it, so a selected
    lap must have ended by the cut moment (the leader's end of that lap): a lap that had not, such
    as a car two laps behind, is refused with `LapNotVisible`. At the last lap of the race only
    the leader's lap is visible. Per selection: sector times and speed traps (`MEASURED`), and, when
    `trace_usable` holds, the distance-aligned trace (`INFERRED` distance), a zone breakdown and
    coasting %; otherwise sectors only, with the reason.

    `quality` gives `trace_usable`; when None it is built with `quality_report` for this race (it
    reads the race's car data per lap, and only the selected laps, all visible, are asked about).
    Raises RaceNotEligible for a refused race and ValueError (LapNotVisible included) for bad
    selections."""
    sels = _check_selections(selections)
    _require_eligible(store)
    total = store.total_laps
    for _d, n in sels:
        if not 1 <= n <= total:
            raise ValueError(f"lap {n} is not a lap of this race (it has {total} laps)")
    cut = Cut(race_id=store.race_id, lap=compare_cut_lap([n for _, n in sels], total))
    laps = store.table("laps", cut)
    seen_drivers = set(laps["driver"])
    keys = set(zip(laps["driver"], laps["lap"].astype(int), strict=True))
    for d, n in sels:
        if d not in seen_drivers:
            raise ValueError(
                f"driver {d!r} is not in the race at the cut of lap {cut.lap}: no lap by "
                f"{d!r} is visible then"
            )
        if (d, n) not in keys:
            raise LapNotVisible(
                f"lap {n} of {d} had not ended at the cut moment (the leader's end of lap "
                f"{cut.lap}), so it is not shown"
            )
    fv = feature_view(store, cut)
    try:
        car = store.table("car_data_clean", cut)
    except FileNotFoundError:
        car = None
    zones = store.table("zones", cut)
    q_race = store.race_id
    if car is not None and quality is None:
        # quality_report keys a race by its folder name (data/clean/<race_id>/)
        q_race = store.root.name
        quality = quality_report(store.root.parent, [q_race])

    out = {
        "race_id": store.race_id,
        "cut_lap": cut.lap,
        "selections": [_selection(d, n, laps, fv, car, zones, quality, q_race) for d, n in sels],
    }
    return _jsonable(out)


def _selection(d, n, laps, fv, car, zones, quality, race_id) -> dict:
    row = laps[(laps["driver"] == d) & (laps["lap"] == n)].iloc[0]
    frow = fv[(fv["driver"] == d) & (fv["lap"] == n)].iloc[0]
    sectors = {
        key: _fig(row[col], "s", "MEASURED", f"laps.{col}", text) for key, col, text in _SECTORS
    }
    sectors["lap"] = _fig(row["lap_time_s"], "s", "MEASURED", "laps.lap_time_s", "Lap time")
    traps = {col: _fig(row[col], "km/h", "MEASURED", f"laps.{col}", text) for col, text in _TRAPS}
    sel = {
        "driver": d,
        "lap": n,
        "label": _label(f"{d}, lap {n}"),
        "compound": _fig(row["compound"], "compound", "MEASURED", "laps.compound", "Compound"),
        "tyre_age": _fig(
            frow["tyre_age"],
            "laps",
            "INFERRED",
            "feature_view.tyre_age",
            "Tyre age",
            CAVEAT_TYRE_AGE,
        ),
        "sectors": sectors,
        "speed_traps": traps,
        "trace_usable": False,
        "fallback_reason": None,
        "trace": None,
        "zones": None,
        "coasting_pct": None,
    }
    trace = None
    if car is None:
        sel["fallback_reason"] = "no car data for this race: sectors only"
    elif not quality.trace_usable(d, n, race_id=race_id):
        sel["fallback_reason"] = (
            "trace_usable is False for this lap (frozen and gap samples above the threshold in "
            "params.yaml, or no car data for the lap): sectors only, no trace is drawn"
        )
    else:
        trace = car[(car["driver"] == d) & (car["lap"] == n)].sort_values("t_lap_s", kind="stable")
        if trace.empty or trace["distance_m"].isna().all():
            sel["fallback_reason"] = "no usable car-data samples for this lap: sectors only"
            trace = None
    if trace is None:
        return sel

    sel["trace_usable"] = True
    series = {
        "distance_m": _series(
            trace["distance_m"],
            "m",
            "INFERRED",
            "car_data_clean.distance_m (parc.data.distance.lap_distance_m)",
            "Distance along the lap",
            CAVEAT_DISTANCE,
        )
    }
    for col, unit, text in _TRACE_MEASURED:
        if col in trace.columns:
            series[col] = _series(trace[col], unit, "MEASURED", f"car_data_clean.{col}", text)
    sel["trace"] = series
    sel["zones"], note = _zone_breakdown(trace, zones)
    if note:
        sel["zones_note"] = note
    sel["coasting_pct"] = _fig(
        frow["coasting_pct"],
        "%",
        "INFERRED",
        "feature_view.coasting_pct",
        "Coasting share of the lap",
        CAVEAT_COASTING,
    )
    return sel


def _zone_breakdown(trace: pd.DataFrame, zones: pd.DataFrame):
    if zones is None or zones.empty:
        return None, "no zones for this circuit"
    try:
        names = zones_of(trace["distance_m"].to_numpy(dtype=float), zones)
    except ValueError as e:
        return None, f"zone breakdown not shown: {e}"
    t = trace["t_lap_s"].to_numpy(dtype=float)
    dt = np.diff(np.concatenate([[0.0], t]))
    speed = trace["speed_kmh"].to_numpy(dtype=float)
    ordered = zones.sort_values("start_m", kind="stable")
    zone_col = "zone" if "zone" in ordered.columns else "name"
    rows = []
    for z in ordered[zone_col].astype(str):
        m = names == z
        if not m.any():
            rows.append({"zone": z, "time_s": None, "min_speed": None, "max_speed": None})
            continue
        v = speed[m]
        v = v[~np.isnan(v)]
        rows.append(
            {
                "zone": z,
                "time_s": _fig(
                    float(dt[m].sum()),
                    "s",
                    "INFERRED",
                    "car_data_clean.t_lap_s by zone (parc.features.zones_of)",
                    f"Time in {z}",
                    CAVEAT_ZONE_TIME,
                ),
                "min_speed": _fig(
                    v.min() if len(v) else None,
                    "km/h",
                    "MEASURED",
                    "car_data_clean.speed_kmh",
                    f"Lowest speed in {z}",
                ),
                "max_speed": _fig(
                    v.max() if len(v) else None,
                    "km/h",
                    "MEASURED",
                    "car_data_clean.speed_kmh",
                    f"Highest speed in {z}",
                ),
            }
        )
    return rows, None

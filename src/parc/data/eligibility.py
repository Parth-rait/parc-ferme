"""Eligibility: is a race, and each weekend session, usable? (D54: judged as a whole.)

Wet is defined by tyres, not rain. A refusal is a code, never an approximation.
All thresholds are ASSUMED and live in params.yaml.
"""

from __future__ import annotations

import pandas as pd

from parc.core import RefusalCode
from parc.data.models import Eligibility, EligibilityParams, RawSession, RawWeekend

RED_FLAG_STATUS = "5"


def without_generated(laps: pd.DataFrame) -> pd.DataFrame:
    """The laps FastF1 timed, without the ones it invented (`FastF1Generated`).

    FastF1 adds a "retired on track" lap for a car that stops and never completes another lap, but
    only when a later "Finished" status exists, and a lap 1 for a car with no timing laps at all.
    Neither is a lap that was run, and the first exists because of what happened after the car
    stopped, so every reader of raw laps drops them (D60).
    """
    if "FastF1Generated" not in laps.columns:
        return laps
    return laps[~laps["FastF1Generated"].fillna(False).astype(bool)]


def _compounds(laps: pd.DataFrame) -> set[str]:
    if "Compound" not in laps.columns:
        return set()
    return {str(c).upper() for c in laps["Compound"].dropna().unique()}


def _is_wet(s: RawSession, params: EligibilityParams) -> bool:
    """A wet tyre on a lap FastF1 timed. The laps it invented carry a tyre of their own (carried
    over, or the timing app's first one) that nobody ran, so they never make a race wet (D60)."""
    return bool(_compounds(without_generated(s.laps)) & {c.upper() for c in params.wet_compounds})


def _leader_finish(laps: pd.DataFrame) -> pd.Timedelta | None:
    """Session time at which the first car completed the race distance: the earliest end of the
    highest lap number any timed lap carries. Cars still running after it are being flagged home.

    Only when the race ended cleanly: the highest lap number FastF1 lists must also be a timed lap.
    Rows with no time beyond it (a final lap nobody completed) mean the race was stopped, and then
    there is no finish to end the racing span at, so None (the caller keeps the last car's end)."""
    if not len(laps) or not {"LapNumber", "Time"} <= set(laps.columns):
        return None
    numbered = laps.dropna(subset=["LapNumber"])
    done = numbered.dropna(subset=["Time"])
    if not len(done) or done["LapNumber"].max() != numbered["LapNumber"].max():
        return None
    return done.loc[done["LapNumber"] == done["LapNumber"].max(), "Time"].min()


def _racing_span(s: RawSession) -> tuple[pd.Timedelta, pd.Timedelta] | None:
    """(lights out, end) of a race, in session time: the first "Started" status (else the first lap
    start) to the end of the leader's last lap, or to the last car's last lap end when the race did
    not end on a timed lap. None when the laps carry no times."""
    laps = without_generated(s.laps)
    span = _session_span(laps)
    if span is None:
        return None
    start, end = span
    finish = _leader_finish(laps)
    if finish is not None:
        end = finish
    st = s.session_status
    if len(st) and {"Time", "Status"} <= set(st.columns):
        started = st.loc[st["Status"].astype(str) == "Started", "Time"]
        if len(started):
            start = started.min()
    return start, end


def _clock_zero(laps: pd.DataFrame) -> pd.Timestamp | None:
    """Wall-clock time of session time zero, from the laps' start dates and start times."""
    if not {"LapStartDate", "LapStartTime"} <= set(laps.columns):
        return None
    ok = laps["LapStartDate"].notna() & laps["LapStartTime"].notna()
    if not ok.any():
        return None
    diff = (laps.loc[ok, "LapStartDate"] - laps.loc[ok, "LapStartTime"]).sort_values()
    return pd.Timestamp(diff.iloc[len(diff) // 2])


def _red_flagged(s: RawSession) -> bool:
    """A red flag while the race was being run: track status 5 (or a track-wide RED flag message)
    between lights out and the leader's finish. One shown before the start, or after the finish, does
    not refuse the race. With no span (no timed laps) nothing is clipped."""
    span = _racing_span(s)
    ts = s.track_status
    if len(ts) and "Status" in ts.columns:
        ts = ts.sort_values("Time", kind="stable")
        times = ts["Time"].tolist()
        for i, status in enumerate(ts["Status"].astype(str).tolist()):
            if status != RED_FLAG_STATUS:
                continue
            if span is None:
                return True
            until = times[i + 1] if i + 1 < len(times) else pd.Timedelta.max
            if min(until, span[1]) > max(times[i], span[0]):
                return True
    rc = s.race_control
    if len(rc) and {"Flag"} <= set(rc.columns):
        flag = rc["Flag"].astype(str).str.upper()
        scope = rc["Scope"].astype(str).str.lower() if "Scope" in rc.columns else None
        hit = flag.eq("RED")
        if scope is not None:
            hit &= scope.isin(["track", "none", "nan"])
        t0 = _clock_zero(without_generated(s.laps)) if span is not None else None
        if t0 is not None and "Time" in rc.columns:
            at = pd.to_datetime(rc["Time"]) - t0
            hit &= (at > span[0]) & (at < span[1])
        return bool(hit.any())
    return False


def _session_span(laps: pd.DataFrame) -> tuple[pd.Timedelta, pd.Timedelta] | None:
    """(first lap start, last lap end) in session time, or None when the laps carry no times.

    The start is the earliest LapStartTime; without it, the first lap's end minus its lap time.
    """
    if not len(laps) or "Time" not in laps.columns:
        return None
    end = laps["Time"].max()
    if pd.isna(end):
        return None
    start = None
    if "LapStartTime" in laps.columns and laps["LapStartTime"].notna().any():
        start = laps["LapStartTime"].min()
    elif "LapTime" in laps.columns:
        first = laps.loc[laps["Time"].notna() & laps["LapTime"].notna()]
        if len(first):
            row = first.loc[first["Time"].idxmin()]
            start = row["Time"] - row["LapTime"]
    if start is None or pd.isna(start):
        start = pd.Timedelta(0)  # no start time anywhere: the old whole-stream behaviour
    return start, end


def _red_flag_share(s: RawSession) -> float:
    """Share of the session's span (first lap start to last lap end) spent under a red flag.

    Track status often starts long before the session, so only the red time inside the span counts
    and the share is taken over the span, not over the time since the stream began.
    """
    ts = s.track_status
    span = _session_span(without_generated(s.laps))
    if not len(ts) or span is None:
        return 0.0
    start, end = span
    total = (end - start).total_seconds()
    if total <= 0:
        return 0.0
    ts = ts.sort_values("Time", kind="stable")
    t = ts["Time"].tolist() + [end]
    red = 0.0
    for i, status in enumerate(ts["Status"].astype(str).tolist()):
        if status == RED_FLAG_STATUS:
            lo, hi = max(t[i], start), min(t[i + 1], end)
            red += max((hi - lo).total_seconds(), 0.0)
    return red / total


def _laps_run(laps: pd.DataFrame) -> int:
    """Laps the leader completed: the highest lap number with a time. A row with no time is a lap
    FastF1 lists, not one that was run."""
    if not len(laps):
        return 0
    if "Time" in laps.columns:
        laps = laps[laps["Time"].notna()]
    return int(laps["LapNumber"].max()) if len(laps) else 0


def _lap_coverage(laps: pd.DataFrame) -> float:
    """Timed laps over laps each car ran (1 to its last lap): a missing row or time counts as missing."""
    if not len(laps):
        return 0.0
    expected = int(laps.groupby("Driver")["LapNumber"].max().sum())
    timed = int(laps["LapTime"].notna().sum())
    return timed / expected if expected else 0.0


def _rain_recorded(s: RawSession) -> bool:
    w = s.weather
    return bool(len(w) and "Rainfall" in w.columns and w["Rainfall"].astype(bool).any())


def _race_distance_known(s: RawSession) -> int | None:
    return s.total_laps_at_start if s.total_laps_at_start is not None else s.scheduled_laps


def eligibility(raw: RawWeekend, params: EligibilityParams) -> Eligibility:
    race = raw.race
    race_laps = without_generated(race.laps)
    reasons: list[str] = []
    unsupported = False
    insufficient = False

    if _is_wet(race, params):
        unsupported = True
        reasons.append("wet_tyres_used")
    if _red_flagged(race):
        unsupported = True
        reasons.append("red_flag")
    distance = _race_distance_known(race)
    run = _laps_run(race_laps)
    if distance is not None and run < distance:
        unsupported = True
        reasons.append(f"shortened: ran {run} of {distance} laps in force at the start")
    if not unsupported and _rain_recorded(race):
        reasons.append("rain_on_slicks")

    if not unsupported:
        if distance is None:
            # Neither the lap count at the start nor the scheduled laps is known, so "shortened"
            # cannot be judged. Never read that as "not shortened".
            insufficient = True
            reasons.append("race_distance_unknown")
        cov = _lap_coverage(race_laps)
        if cov < params.min_lap_coverage:
            insufficient = True
            reasons.append(f"lap_coverage {cov:.2f} below {params.min_lap_coverage}")
        n_laps = int(race_laps.groupby("Driver")["LapNumber"].max().sum()) if len(race_laps) else 0
        mis = sum(race.misaligned.values())
        if n_laps and mis / n_laps > params.max_misaligned_pct:
            insufficient = True
            reasons.append(f"misaligned_laps {mis / n_laps:.2f} above {params.max_misaligned_pct}")
        finishers = (
            race_laps.loc[race_laps["Time"].notna(), "Driver"].nunique() if len(race_laps) else 0
        )
        if finishers < params.min_result_drivers:
            insufficient = True
            reasons.append(f"results reconstructable for {finishers} cars")

    verdict: RefusalCode | str
    if unsupported:
        verdict = RefusalCode.UNSUPPORTED_RACE_CONDITION
    elif insufficient:
        verdict = RefusalCode.INSUFFICIENT_DATA
    else:
        verdict = "ok"

    sessions: dict[str, str] = {}
    session_reasons: dict[str, str] = {}
    for name, s in raw.sessions.items():
        if s.role == "race":
            continue
        why = None
        laps = without_generated(s.laps)
        if not len(laps):
            why = "no_laps"
        elif _is_wet(s, params):
            why = "wet"
        elif _red_flag_share(s) > params.session_red_flag_share:
            why = "red_flagged"
        elif laps["Time"].notna().mean() < params.session_min_lap_coverage:
            why = "coverage"
        sessions[name] = "excluded" if why else "ok"
        if why:
            session_reasons[name] = why
    return Eligibility(
        race=verdict, reasons=reasons, sessions=sessions, session_reasons=session_reasons
    )

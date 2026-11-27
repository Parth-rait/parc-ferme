"""Eligibility, from the synthetic weekend generator (which never imports the engine)."""

import dataclasses

import pandas as pd

from parc.data.eligibility import eligibility
from parc.data.models import EligibilityParams

PARAMS = EligibilityParams()


def test_wet_and_red_flag_races_are_refused(synthetic_weekend):
    assert (
        eligibility(synthetic_weekend(wet_race_laps=3), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    )
    assert (
        eligibility(synthetic_weekend(red_flag=True), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    )
    assert (
        eligibility(synthetic_weekend(laps_run=40, laps_at_start=53), PARAMS).race
        == "UNSUPPORTED_RACE_CONDITION"
    )
    assert (
        eligibility(
            synthetic_weekend(laps_run=51, laps_scheduled=53, laps_at_start=51), PARAMS
        ).race
        == "ok"
    )
    assert eligibility(synthetic_weekend(missing_laps_pct=40), PARAMS).race == "INSUFFICIENT_DATA"


def test_rain_on_slicks_is_not_wet(synthetic_weekend):
    e = eligibility(synthetic_weekend(rain_laps=5, inter_laps=0), PARAMS)
    assert e.race == "ok" and "rain_on_slicks" in e.reasons


def test_wet_practice_is_excluded_without_blocking_the_race(synthetic_weekend):
    e = eligibility(synthetic_weekend(wet_session="Practice 3"), PARAMS)
    assert e.race == "ok" and e.sessions["Practice 3"] == "excluded"
    assert e.sessions["Practice 1"] == "ok"


def test_a_clean_weekend_is_ok_and_lists_every_non_race_session(synthetic_weekend):
    w = synthetic_weekend()
    e = eligibility(w, PARAMS)
    assert e.race == "ok" and e.reasons == []
    assert set(e.sessions) == {n for n, s in w.sessions.items() if s.role != "race"}


def test_laps_fastf1_invented_do_not_count_as_laps_run_coverage_or_finishers(synthetic_weekend):
    """A "retired on track" lap or a lap 1 for a car with no timing is not a lap: it does not lower
    lap coverage (it has no lap time) and does not make a car with no laps a finisher."""
    import synth

    strict = EligibilityParams(min_lap_coverage=1.0, min_result_drivers=20)
    opts = dict(retirements={"D20": 9}, n_teams=10)
    plain = synthetic_weekend(**opts)
    assert eligibility(plain, strict).race == "ok"  # every car timed on every lap, 20 cars

    stalled = synthetic_weekend(**opts)
    stalled.race.laps = synth.with_generated_retired_lap(stalled.race.laps, "D20")
    assert stalled.race.laps.FastF1Generated.sum() == 1
    assert eligibility(stalled, strict) == eligibility(plain, strict)

    # a lap past the race distance, invented for a car that stopped on the last lap
    beyond = synthetic_weekend(retirements={"D20": 16}, n_teams=10)
    beyond.race.laps = synth.with_generated_retired_lap(beyond.race.laps, "D20")
    assert beyond.race.laps.LapNumber.max() == 17
    assert eligibility(beyond, strict).race == "ok"  # not "ran 17 of 16" nor a coverage fall

    crashed = synthetic_weekend(**opts)
    keep = crashed.race.laps.Driver != "D07"
    crashed.race.laps = crashed.race.laps[keep]
    assert eligibility(crashed, strict).race == "INSUFFICIENT_DATA"  # 19 cars with laps
    drv = crashed.race.driver_info.set_index("Abbreviation").loc["D07"]
    crashed.race.laps = synth.with_generated_first_lap(
        crashed.race.laps, "D07", drv.DriverNumber, drv.TeamName, at_s=3540.0
    )
    e = eligibility(crashed, strict)
    assert e.race == "INSUFFICIENT_DATA" and "results reconstructable for 19 cars" in e.reasons


def test_wet_wins_over_missing_data(synthetic_weekend):
    e = eligibility(synthetic_weekend(wet_race_laps=3, missing_laps_pct=40), PARAMS)
    assert e.race == "UNSUPPORTED_RACE_CONDITION"


def test_eligibility_is_catalogue_level_a_late_red_flag_refuses_the_race(synthetic_weekend):
    assert (
        eligibility(synthetic_weekend(red_flag=True), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    )


def test_unknown_race_distance_is_insufficient_data_not_a_silent_skip(synthetic_weekend):
    w = synthetic_weekend()
    assert eligibility(w, PARAMS).race == "ok"
    blind = dataclasses.replace(w.race, total_laps_at_start=None, scheduled_laps=None)
    w.sessions[blind.name] = blind
    e = eligibility(w, PARAMS)
    assert e.race == "INSUFFICIENT_DATA"
    assert "race_distance_unknown" in e.reasons


def test_unknown_distance_does_not_hide_a_refusal(synthetic_weekend):
    w = synthetic_weekend(wet_race_laps=3)
    blind = dataclasses.replace(w.race, total_laps_at_start=None, scheduled_laps=None)
    w.sessions[blind.name] = blind
    e = eligibility(w, PARAMS)
    assert e.race == "UNSUPPORTED_RACE_CONDITION"
    assert "race_distance_unknown" not in e.reasons


def test_scheduled_laps_alone_is_enough_to_know_the_distance(synthetic_weekend):
    w = synthetic_weekend()
    s = dataclasses.replace(
        w.race, total_laps_at_start=None, scheduled_laps=w.race.laps.LapNumber.max()
    )
    w.sessions[s.name] = s
    assert eligibility(w, PARAMS).race == "ok"


def _practice_with_red_flag(synthetic_weekend, status_rows, lap_start_s, lap_end_s):
    """Practice 1 with 10 timed laps from lap_start_s to lap_end_s and the given track status."""
    w = synthetic_weekend()
    base = w.sessions["Practice 1"]
    n = 10
    step = (lap_end_s - lap_start_s) / n
    laps = pd.DataFrame(
        {
            "Driver": ["AAA"] * n,
            "LapNumber": [float(i + 1) for i in range(n)],
            "LapTime": [pd.Timedelta(seconds=step)] * n,
            "LapStartTime": [pd.Timedelta(seconds=lap_start_s + i * step) for i in range(n)],
            "Time": [pd.Timedelta(seconds=lap_start_s + (i + 1) * step) for i in range(n)],
        }
    )
    ts = pd.DataFrame(
        {
            "Time": [pd.Timedelta(seconds=t) for t, _ in status_rows],
            "Status": [st for _, st in status_rows],
            "Message": ["x"] * len(status_rows),
        }
    )
    w.sessions["Practice 1"] = dataclasses.replace(base, laps=laps, track_status=ts)
    return eligibility(w, PARAMS)


def test_red_flag_share_is_measured_over_the_laps_span_not_from_time_zero(synthetic_weekend):
    # Track status starts at t=0, laps run 3000 s to 4000 s; red from 3000 s to 3600 s is 60% of
    # the session but only 15% of 0..4000 s, so a share taken from time zero would let it through.
    e = _practice_with_red_flag(
        synthetic_weekend, [(0, "1"), (3000, "5"), (3600, "1")], 3000.0, 4000.0
    )
    assert e.sessions["Practice 1"] == "excluded"
    assert e.session_reasons["Practice 1"] == "red_flagged"


def test_red_flag_before_the_laps_span_does_not_count(synthetic_weekend):
    # Red from 0 to 2900 s ends before the first lap starts at 3000 s: none of it is in the session.
    e = _practice_with_red_flag(synthetic_weekend, [(0, "5"), (2900, "1")], 3000.0, 4000.0)
    assert e.sessions["Practice 1"] == "ok"


def test_red_flag_spanning_the_start_is_clipped_to_the_span(synthetic_weekend):
    # Red from 0 to 3200 s: only 200 s of the 1000 s span (20%), below the 50% threshold.
    e = _practice_with_red_flag(synthetic_weekend, [(0, "5"), (3200, "1")], 3000.0, 4000.0)
    assert e.sessions["Practice 1"] == "ok"


def test_a_wet_tyre_on_a_lap_fastf1_invented_does_not_make_the_race_or_a_session_wet(
    synthetic_weekend,
):
    """D60 literally: the lap FastF1 adds for a car with no timing carries a tyre nobody ran (the
    timing app's first), and the "retired on track" lap carries the last lap's; wet or not, only the
    laps that were timed say what the tyres were."""
    import synth

    opts = dict(retirements={"D12": 9}, n_teams=6)
    plain = synthetic_weekend(**opts)
    assert eligibility(plain, PARAMS).race == "ok"
    crashed = synthetic_weekend(**opts)
    keep = crashed.race.laps.Driver != "D07"
    crashed.race.laps = crashed.race.laps[keep]
    drv = crashed.race.driver_info.set_index("Abbreviation").loc["D07"]
    crashed.race.laps = synth.with_generated_first_lap(
        crashed.race.laps,
        "D07",
        drv.DriverNumber,
        drv.TeamName,
        at_s=3540.0,
        compound="INTERMEDIATE",
    )
    assert crashed.race.laps.FastF1Generated.sum() == 1
    assert eligibility(crashed, PARAMS).race == "ok"

    stalled = synthetic_weekend(**opts)
    stalled.race.laps = synth.with_generated_retired_lap(stalled.race.laps, "D12")
    gen = stalled.race.laps.FastF1Generated.astype(bool)
    stalled.race.laps.loc[gen, "Compound"] = "WET"
    assert eligibility(stalled, PARAMS).race == "ok"

    # a laps table that carries only an invented wet row is not a wet session either
    w = synthetic_weekend()
    base = w.sessions["Practice 1"]
    laps = synth.with_generated_retired_lap(base.laps, "D03")
    laps.loc[laps.FastF1Generated.astype(bool), "Compound"] = "INTERMEDIATE"
    w.sessions["Practice 1"] = dataclasses.replace(base, laps=laps)
    assert eligibility(w, PARAMS).sessions["Practice 1"] == "ok"


def _race_with_track_status(synthetic_weekend, rows):
    """The default race with `rows` [(seconds, status)] added to its track status."""
    w = synthetic_weekend()
    race = w.race
    extra = pd.DataFrame(
        {
            "Time": [pd.Timedelta(seconds=t) for t, _ in rows],
            "Status": [st for _, st in rows],
            "Message": ["x"] * len(rows),
        }
    )
    ts = pd.concat([race.track_status, extra], ignore_index=True).sort_values("Time", kind="stable")
    w.sessions[race.name] = dataclasses.replace(race, track_status=ts.reset_index(drop=True))
    return w


def test_a_red_flag_before_lights_out_does_not_refuse_the_race(synthetic_weekend):
    """Track status 5 at the start of the feed (a red flag in an earlier session, or while the grid
    forms) is not a red flag in the race: only red between lights out and the last lap end counts."""
    import synth

    before = synth.RACE_START_S - 300.0
    w = _race_with_track_status(synthetic_weekend, [(before, "5"), (before + 60.0, "1")])
    assert (w.race.track_status.Status.astype(str) == "5").any()
    assert eligibility(w, PARAMS).race == "ok"
    # red from before lights out to after it is red in the race
    w = _race_with_track_status(
        synthetic_weekend, [(synth.RACE_START_S - 30.0, "5"), (synth.RACE_START_S + 30.0, "1")]
    )
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    # red after the last lap end is no red flag of the race
    end = float(w.race.laps.Time.max().total_seconds())
    w = _race_with_track_status(synthetic_weekend, [(end + 10.0, "5")])
    assert eligibility(w, PARAMS).race == "ok"
    # and red inside the race still refuses it
    w = _race_with_track_status(synthetic_weekend, [(synth.RACE_START_S + 600.0, "5")])
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"


def test_a_red_flag_message_before_lights_out_does_not_refuse_the_race(synthetic_weekend):
    import synth

    def with_message(seconds):
        w = synthetic_weekend()
        rc = w.race.race_control
        row = {c: None for c in rc.columns}
        row.update(
            Time=synth.T0 + pd.Timedelta(seconds=seconds),
            Category="Flag",
            Message="RED FLAG",
            Flag="RED",
            Scope="Track",
        )
        rc = pd.concat([rc, pd.DataFrame([row])], ignore_index=True)
        w.sessions[w.race.name] = dataclasses.replace(w.race, race_control=rc)
        return w

    assert eligibility(with_message(synth.RACE_START_S - 300.0), PARAMS).race == "ok"
    assert (
        eligibility(with_message(synth.RACE_START_S + 600.0), PARAMS).race
        == "UNSUPPORTED_RACE_CONDITION"
    )


def test_same_instant_track_status_rows_keep_the_feeds_order(synthetic_weekend):
    """pandas' default sort is not stable above ~16 rows, so a '1' and a '5' stamped at the same
    instant could swap and a red flag be missed or invented. Compare the verdict with a plain
    reference (Python's sort is stable) on random feeds with many same-instant ties. A red counts
    when a '5' row is followed by a strictly later row (or none): '5' then '1' at one instant is
    zero-length."""
    import random

    import synth

    w0 = synthetic_weekend()
    race = w0.race
    end = _finishes(w0)[0]
    lo, hi = synth.RACE_START_S + 10.0, end - 10.0
    rng = random.Random(7)
    wrong = []
    for trial in range(300):
        n = rng.randint(20, 60)
        times = sorted(rng.choice([lo + (hi - lo) * k / 12 for k in range(13)]) for _ in range(n))
        rows = [(t, rng.choice("1245")) for t in times]
        ref = sorted(rows, key=lambda r: r[0])  # stable: keeps the feed's order within a time
        red = any(
            st == "5" and (i + 1 == len(ref) or ref[i + 1][0] > t) for i, (t, st) in enumerate(ref)
        )
        ts = pd.DataFrame(
            {
                "Time": [pd.Timedelta(seconds=t) for t, _ in rows],
                "Status": [st for _, st in rows],
                "Message": ["x"] * n,
            }
        )
        w0.sessions[race.name] = dataclasses.replace(race, track_status=ts)
        got = eligibility(w0, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
        if got != red:
            wrong.append((trial, "red missed" if red else "refused without cause"))
    assert wrong == []


def _finishes(w):
    """(leader's finish, last car's last lap end) of the default race, in session seconds."""
    laps = w.race.laps[~w.race.laps.FastF1Generated.astype(bool)]
    last = laps.LapNumber.max()
    leader = float(laps.loc[laps.LapNumber == last, "Time"].min().total_seconds())
    return leader, float(laps.Time.max().total_seconds())


def test_a_zero_length_red_inside_the_race_does_not_refuse_it(synthetic_weekend):
    """A '5' and a '1' stamped at one instant is a red of no length: not a red flag of the race."""
    import synth

    t = synth.RACE_START_S + 600.0
    w = _race_with_track_status(synthetic_weekend, [(t, "5"), (t, "1")])
    assert (w.race.track_status.Status.astype(str) == "5").any()
    assert eligibility(w, PARAMS).race == "ok"
    # the same red given any length, however short, refuses
    w = _race_with_track_status(synthetic_weekend, [(t, "5"), (t + 0.5, "1")])
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"


def test_a_red_ending_exactly_at_lights_out_does_not_refuse_the_race(synthetic_weekend):
    """The red and the race share only the instant lights go out: no red was shown while racing."""
    import synth

    w = _race_with_track_status(
        synthetic_weekend, [(synth.RACE_START_S - 120.0, "5"), (synth.RACE_START_S, "1")]
    )
    assert eligibility(w, PARAMS).race == "ok"
    w = _race_with_track_status(
        synthetic_weekend, [(synth.RACE_START_S - 120.0, "5"), (synth.RACE_START_S + 0.5, "1")]
    )
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"


def test_a_red_of_positive_length_inside_the_race_refuses_it(synthetic_weekend):
    import synth

    t = synth.RACE_START_S + 600.0
    w = _race_with_track_status(synthetic_weekend, [(t, "5"), (t + 60.0, "1")])
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"


def test_the_racing_span_ends_at_the_leaders_finish_not_the_last_cars(synthetic_weekend):
    """A red flag shown after the leader took the flag but before the last car finished is no red
    flag of the race (the cars still running were being flagged home); one before it refuses."""
    leader, last = _finishes(synthetic_weekend())
    assert last > leader + 2.0, "the default race has a car finishing after the leader"
    after = _race_with_track_status(synthetic_weekend, [(leader + 1.0, "5"), (last, "1")])
    assert eligibility(after, PARAMS).race == "ok"
    after = _race_with_track_status(synthetic_weekend, [(leader + 1.0, "5")])
    assert eligibility(after, PARAMS).race == "ok"
    before = _race_with_track_status(synthetic_weekend, [(leader - 1.0, "5"), (last, "1")])
    assert eligibility(before, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    # a red message after the leader's finish is outside the race too, one before it is inside
    import synth

    def with_message(seconds):
        w = synthetic_weekend()
        rc = w.race.race_control
        row = {c: None for c in rc.columns}
        row.update(
            Time=synth.T0 + pd.Timedelta(seconds=seconds),
            Category="Flag",
            Message="RED FLAG",
            Flag="RED",
            Scope="Track",
        )
        rc = pd.concat([rc, pd.DataFrame([row])], ignore_index=True)
        w.sessions[w.race.name] = dataclasses.replace(w.race, race_control=rc)
        return w

    assert eligibility(with_message(leader + 1.0), PARAMS).race == "ok"
    assert eligibility(with_message(leader - 1.0), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"


def _stopped_race(synthetic_weekend, stop_lap, *, red_status=True, red_message=False, blind=False):
    """The default race stopped by a red flag 5 s after the leader ends `stop_lap`: the rows of the
    laps after it exist but carry no time (FastF1 lists them, nobody ran them)."""
    import synth

    w = synthetic_weekend()
    race = w.race
    laps = race.laps.copy()
    leader = float(laps.loc[laps.LapNumber == stop_lap, "Time"].min().total_seconds())
    after = laps.LapNumber > stop_lap
    if stop_lap < laps.LapNumber.max():
        laps = laps[laps.LapNumber <= stop_lap + 1]  # one untimed row past the stop, as FastF1 has
        after = laps.LapNumber > stop_lap
    for col in ("Time", "LapTime", "Sector1Time", "Sector2Time", "Sector3Time"):
        laps.loc[after, col] = pd.NaT
    ts, rc = race.track_status, race.race_control
    if red_status:
        extra = pd.DataFrame(
            {
                "Time": [pd.Timedelta(seconds=leader + 5.0)],
                "Status": ["5"],
                "Message": ["Red"],
            }
        )
        ts = pd.concat([ts, extra], ignore_index=True).sort_values("Time", kind="stable")
    if red_message:
        row = {c: None for c in rc.columns}
        row.update(
            Time=synth.T0 + pd.Timedelta(seconds=leader + 5.0),
            Category="Flag",
            Message="RED FLAG",
            Flag="RED",
            Scope="Track",
        )
        rc = pd.concat([rc, pd.DataFrame([row])], ignore_index=True)
    kw = dict(laps=laps, track_status=ts.reset_index(drop=True), race_control=rc)
    if blind:
        kw.update(total_laps_at_start=None, scheduled_laps=None)
    w.sessions[race.name] = dataclasses.replace(race, **kw)
    return w


def test_a_race_stopped_by_a_red_on_its_last_lap_and_never_resumed_is_refused(synthetic_weekend):
    """S1: the leader timed lap 15 of 16, the rows of lap 16 have no time, and a red flag came 5 s
    after lap 15. The leader did not finish the distance, so the racing span cannot end at his
    last timed lap (the red would fall outside it) and the untimed lap is not a lap run."""
    w = _stopped_race(synthetic_weekend, 15)
    assert (
        w.race.laps.LapNumber.max() == 16
        and w.race.laps.loc[w.race.laps.LapNumber == 16].Time.isna().all()
    )
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"  # track status 5
    w = _stopped_race(synthetic_weekend, 15, red_status=False, red_message=True)
    assert eligibility(w, PARAMS).race == "UNSUPPORTED_RACE_CONDITION"  # the RED message alone
    w = _stopped_race(synthetic_weekend, 15, red_status=False)
    e = eligibility(w, PARAMS)  # no red recorded at all: still not a finished race
    assert e.race == "UNSUPPORTED_RACE_CONDITION" and any(
        r.startswith("shortened") for r in e.reasons
    )


def test_a_race_stopped_mid_race_with_unknown_distance_is_unsupported_not_insufficient(
    synthetic_weekend,
):
    """S8b: with no distance known, the red flag is what refuses it, not a lack of data."""
    for stop in (15, 8):
        for kw in (dict(red_status=True), dict(red_status=False, red_message=True)):
            w = _stopped_race(synthetic_weekend, stop, blind=True, **kw)
            e = eligibility(w, PARAMS)
            assert e.race == "UNSUPPORTED_RACE_CONDITION", (stop, kw, e)
            assert "race_distance_unknown" not in e.reasons


def test_an_untimed_final_row_of_a_retiring_car_is_not_a_shortened_race(synthetic_weekend):
    """The leader's completed laps decide 'shortened': a car whose last lap row has no time (it
    stopped on track) does not shorten a race the leader ran in full."""
    w = synthetic_weekend()
    laps = w.race.laps.copy()
    last = laps.Driver.eq("D03") & laps.LapNumber.eq(16)
    assert last.sum() == 1
    for col in ("Time", "LapTime"):
        laps.loc[last, col] = pd.NaT
    w.sessions[w.race.name] = dataclasses.replace(w.race, laps=laps)
    assert eligibility(w, PARAMS).race == "ok"


def test_a_red_message_exactly_at_lights_out_or_the_leaders_finish_is_outside_the_race(
    synthetic_weekend,
):
    """The race-control check uses the same open span ends as the track status check."""
    import synth

    leader, _ = _finishes(synthetic_weekend())

    def with_message(seconds):
        w = synthetic_weekend()
        rc = w.race.race_control
        row = {c: None for c in rc.columns}
        row.update(
            Time=synth.T0 + pd.Timedelta(seconds=seconds),
            Category="Flag",
            Message="RED FLAG",
            Flag="RED",
            Scope="Track",
        )
        rc = pd.concat([rc, pd.DataFrame([row])], ignore_index=True)
        w.sessions[w.race.name] = dataclasses.replace(w.race, race_control=rc)
        return w

    assert eligibility(with_message(synth.RACE_START_S), PARAMS).race == "ok"
    assert eligibility(with_message(leader), PARAMS).race == "ok"
    assert (
        eligibility(with_message(synth.RACE_START_S + 0.5), PARAMS).race
        == "UNSUPPORTED_RACE_CONDITION"
    )
    assert eligibility(with_message(leader - 0.5), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"


def test_red_flag_share_keeps_the_feeds_order_of_same_instant_rows(synthetic_weekend):
    """The weekend-session red share is taken over a stably sorted feed: with more than 16 rows,
    pandas' default sort may swap a '1' and a '5' stamped at one instant, which turns a zero-length
    red into a long one (or the reverse). The share must equal the stable-order reference."""
    import random

    w = synthetic_weekend()
    base = w.sessions["Practice 1"]
    lap_start, lap_end, n = 3000.0, 4000.0, 10
    step = (lap_end - lap_start) / n
    laps = pd.DataFrame(
        {
            "Driver": ["AAA"] * n,
            "LapNumber": [float(i + 1) for i in range(n)],
            "LapTime": [pd.Timedelta(seconds=step)] * n,
            "LapStartTime": [pd.Timedelta(seconds=lap_start + i * step) for i in range(n)],
            "Time": [pd.Timedelta(seconds=lap_start + (i + 1) * step) for i in range(n)],
        }
    )
    rng = random.Random(11)
    grid = [lap_start + (lap_end - lap_start) * k / 20 for k in range(21)]
    wrong = []
    for trial in range(200):
        times = sorted(rng.choice(grid) for _ in range(rng.randint(20, 50)))
        # at every instant a '1' then a '5' (the red stays on) or a '5' then a '1' (it ends at once)
        rows = []
        for t in times:
            rows += [(t, "1"), (t, "5")] if rng.random() < 0.5 else [(t, "5"), (t, "1")]
        assert len(rows) > 16
        ref, red = sorted(rows, key=lambda r: r[0]) + [(lap_end, None)], 0.0
        for i, (t, st) in enumerate(ref[:-1]):
            if st == "5":
                red += max(min(ref[i + 1][0], lap_end) - max(t, lap_start), 0.0)
        share = red / (lap_end - lap_start)
        ts = pd.DataFrame(
            {
                "Time": [pd.Timedelta(seconds=t) for t, _ in rows],
                "Status": [st for _, st in rows],
                "Message": ["x"] * len(rows),
            }
        )
        w.sessions["Practice 1"] = dataclasses.replace(base, laps=laps, track_status=ts)
        got = eligibility(w, PARAMS).sessions["Practice 1"] == "excluded"
        if got != (share > PARAMS.session_red_flag_share):
            wrong.append((trial, round(share, 3)))
    assert wrong == []

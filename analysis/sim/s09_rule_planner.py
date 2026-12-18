"""Simulation step s09: weekly rule-based planners and oracle -> hour-by-hour setback simulation -> saving % and
comfort, for the three tau cases. Design: analysis/sim/DESIGN-simulation.md (sections 3-6, 8; decisions D1-D6).

Planners (weekly plans per room-day, taken from s06_day_predictions.csv so they match what s06 scored;
s06 uses only data from before each week's Monday)
------------------------------------------------------------------------------------------
    P0_start_only   every day 'heat'; only the morning start moves to the predicted arrival (isolates timing)
    P3_no_calendar  room's own rolling 8 same weekdays (s06 P3_rolling_8wk): reference without calendar (D2)
    C2_rule         P3 + confirmed closure blocks (s06 C2_closure_blocks): the S1-rule reference (D2)
    oracle          the truth: actual use and actual 15-min arrival (upper bound)
    C2_safeguard    C2_rule + the on-day presence safeguard (added 2026-11-24): a 15-min stay in an hour planned as
                    empty ends the setback for the rest of that day; warming starts in that hour with no early
                    start (no look-ahead). Tests whether a cheap on-day rule removes most plan misses without an LLM.
    A planned arrival is s06's comfort-safe estimate (20th percentile of the room's arrivals); oracle = actual.
    Room-days without an s06 row: 'heat' from 00:00 (no change from today).

Hourly plan per room (this version)
-----------------------------------
    heat day     hours before floor(planned arrival) are 'empty'; from the arrival hour to midnight 'comfort'
    setback day  all 24 hours 'empty'
    A run of consecutive 'empty' hours is a setback window (it can span nights, weekends, closures); it is only
    applied if it is >= MIN_EMPTY_H = 2 h long (decision c). Evenings of heat days stay as today (no departure
    prediction yet): this leaves evening savings out, so the result is on the conservative side.

Plant (plant.py; decision D1: S0 = measured, M3 only fills gaps)
------------------------------------------------------------------
    comfort   T = S0
    window    starts from S0 of the hour before; setback_step with tau and FLOOR_C = 16 °C (decision a);
              recovery starts lead_hours(...) before the planned arrival, from the temperature the plant
              predicts for the arrival (using the actual outdoor temperature = a perfect weather forecast),
              then recovery_step at the room's warm-up speed TOWARDS TODAY'S TEMPERATURE AT THE ARRIVAL HOUR
              (S0[b]; v2, see below). If the room is not back at S0 at the arrival, recovery continues into the
              comfort hours towards S0 of each hour (counted as late recovery).
    During setback and comfort hours S1 is never warmer than S0 (T = min(T, S0)). During the warm-up before an
    arrival S1 may be warmer than today's room in that hour, but never warmer than today's room AT the arrival:
    the controller starts earlier than today, it does not heat to a higher temperature than today.

Version history
---------------
    v1 (2026-11-24, outputs kept in out/s09_v1/): the warm-up was capped at S0 of EACH hour. Today's heating
       switches on at about the arrival, so today's room is still cool before it; the cap held the simulated
       warm-up down and the room was ~0.3 °C short in the first occupied hour. Check s09b: 65 % of the oracle's
       extra cold hours (31 % of C2_rule's) came from this cap -> a model artifact.
    v2: warm-up target = S0 at the arrival hour (above). The extra warmth before the arrival is counted as extra
       heat loss (saving % falls slightly). Also: plan lookup vectorised (checked equal to the v1 loop on the first
       3 rooms), closure flag cast explicitly, T_S1 stored with 4 decimals, v1 vs v2 comparison printed.
       Edge cases (list of 2026-11-24):
         guards (stop the run):  A4 duplicate room-days in s06 | A5 missing comfort/tau/rate | A6 rate or tau <= 0
                                 | G1 duplicate or non-consecutive room-hours in S0
         fixed (were optimistic): C4 a window running to the season end now pays its warm-up (season end = an
                                 arrival) | C6 a window starts from the SIMULATED temperature of the hour before
                                 (keeps leftover coldness of a late warm-up) | D3 a room already above today's
                                 arrival temperature during the warm-up follows the setback rule instead of
                                 dropping to the target in one step | late warm-up after the arrival stops
                                 as soon as the room has caught up with today's curve (s09b on v2: a room that
                                 had caught up kept 'warming' at the slow model speed while today's heating
                                 climbed faster, and fell behind again: 85-108 extra cold hours)
         reported (s09_edge_report.csv): A1/A2 rooms without parameters / plans, A2/A3 measured hours without a
                                 plan, C4, C5 windows cut by data gaps, C6, D3, hours warmer than today,
                                 E1 extra cold hours with UNKNOWN occupancy (possible hidden comfort cost)
    tau case  optimistic: tau_opt for every window | central: tau_cons | pessimistic: tau_cons, but tau_pess for
              windows >= 24 h (decision D3)

Scores (decision D6: measured S0 hours only; filled hours keep the plant continuous)
-----------------------------------------------------------------------------------
    saving %             1 - sum(T_S1 - T_out) / sum(T_S0 - T_out)  (decision f), per room and pooled
                         (pooled = gap-weighted over rooms); also per day class (weekday / weekend / closure block)
                         and for the 2025 Christmas line (2025-12-20 .. 2026-01-04)
    occupied on setback  occupied hours (occ_15min; occ_any as sensitivity) where T_S1 < comfort - 0.5 °C
                         while S0 was not: EXTRA comfort problems compared with today
                         cause: plan_miss (day planned setback) / late_recovery (day planned heat)
    degree-hours below   extra sum of max(0, comfort - 0.5 - T) over those occupied hours
Outputs (new, analysis/sim/out/)
    s09_room_results.csv     planner x tau_case x room
    s09_summary.csv          planner x tau_case x group (all / Elsys / RN2483)
    s09_edge_report.csv      planner x tau_case: edge-case counters summed over rooms
    s09_hourly_central.parquet  planner x room x hour for the central case (T_S1, mode) for checking and plots
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from plant import lead_hours, recovery_step, setback_step  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
FLOOR_C = 16.0
TOL_C = 0.5
MIN_EMPTY_H = 2
LONG_H = 24
XMAS = ("2025-12-20", "2026-01-04")
PLANNERS = {
    "P0_start_only": ("P0_always_used_used", "P0_always_used_arr"),
    "P3_no_calendar": ("P3_rolling_8wk_used", "P3_rolling_8wk_arr"),
    "C2_rule": ("C2_closure_blocks_used", "C2_closure_blocks_arr"),
    "oracle": ("oracle_used", "oracle_arr"),
    "C2_safeguard": ("C2_closure_blocks_used", "C2_closure_blocks_arr"),
}
SAFEGUARD = {"C2_safeguard"}   # planners that also get the on-day presence safeguard (see apply_safeguard)
CASES = ["optimistic", "central", "pessimistic"]

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
s0 = duckdb.sql(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
s0["local_date"] = pd.to_datetime(s0.local_date)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)   # 1.0/0.0/empty -> bool
print(f"S0 rows {len(s0):,}, rooms {s0.room_id.nunique()}; s06 test room-days {len(pred):,}")

# ---------------------------------------------------------------- input guards: stop loudly, never silently wrong
NEED = ["comfort_c", "tau_opt_h", "tau_cons_h", "tau_pess_h", "rate_c_per_h"]
bad = prm[prm[NEED].isna().any(axis=1) | (prm[NEED] <= 0).any(axis=1)]
if len(bad):                                   # A5 missing parameter, A6 rate/tau <= 0 (division by zero in lead_hours)
    raise SystemExit(f"STOP (A5/A6): rooms with a missing or non-positive parameter:\n{bad[NEED]}")
if s0.duplicated(["room_id", "hour_utc"]).any():   # G1: two rows for one room-hour (e.g. two sensors in one room)
    raise SystemExit("STOP (G1): duplicate room-hours in S0; a merge rule per room is needed first")
if (s0.groupby("room_id").hour_utc.diff().dropna() != pd.Timedelta(hours=1)).any():
    raise SystemExit("STOP (G1): S0 hours are not consecutive within a room; the window logic needs 1-h steps")
if pred.duplicated(["room_id", "local_date"]).any():   # A4: one plan per room-day
    raise SystemExit("STOP (A4): duplicate room-days in the s06 predictions")
no_params = sorted(set(s0.room_id) - set(prm.index))
no_plan = sorted(set(s0.room_id) - set(pred.room_id))
print(f"input guards passed: parameters complete and positive for {len(prm)} rooms, 1-h steps, no duplicates")
print(f"A1 rooms in S0 without parameters (skipped): {no_params or 'none'}")
print(f"A2 rooms without any s06 plan (S1 = S0, 0 % saving, still in the pooled sum): {no_plan or 'none'}")


def day_plans(rp, ucol, acol):
    """One room's s06 rows (index local_date) -> table used (bool), arr (float) per day.
    Missing arrival -> P3 arrival; unknown 'used' (oracle on unknown days) -> heat with the P3 arrival."""
    p3 = rp["P3_rolling_8wk_arr"]
    unknown = rp[ucol].isna()
    arr = rp[acol].where(rp[acol].notna(), p3).where(~unknown, p3)
    used = rp[ucol].where(~unknown, True).astype(bool)
    return pd.DataFrame({"used": used.to_numpy(bool), "arr": arr.to_numpy(float)}, index=rp.index)


def take(values, idx, missing):
    """values[idx] per hour, 'missing' where idx = -1 (date not in the table; also safe for an empty table)."""
    if len(values) == 0:
        return np.full(len(idx), missing)
    return np.where(idx >= 0, values[np.maximum(idx, 0)], missing)


def hourly_empty(dates, hours, plan):
    """Vectorised: per hour -> empty mask and 'planned setback day' mask. Days without a plan: no change."""
    idx = plan.index.get_indexer(pd.DatetimeIndex(dates))
    has = idx >= 0
    used = take(plan.used.to_numpy(bool), idx, True)
    arr = take(plan.arr.to_numpy(float), idx, np.nan)
    setback_day = has & ~used
    early = has & used & np.isfinite(arr) & (hours < np.floor(np.where(np.isfinite(arr), arr, -1)))
    return setback_day | early, setback_day


def apply_safeguard(empty, dates, occ):
    """On-day presence safeguard (no look-ahead): a 15-min stay in an hour planned as empty ends the setback for the
    rest of that local day; warming starts in that same hour, at the room's warm-up speed, with no early start.
    Returns the new empty mask and the trigger hours (first such hour per day)."""
    day = pd.factorize(dates)[0]
    hit = empty & occ
    after = pd.Series(hit).groupby(day).cummax().to_numpy(bool)          # this hour or an earlier one that day
    before = pd.Series(after).groupby(day).shift(fill_value=False).to_numpy(bool)
    return empty & ~after, after & ~before


def hourly_empty_loop(g, plans):
    """v1 loop, kept only to check that the vectorised version gives the same masks.
    g: one room's S0 rows; plans: {date: (used_bool, arrival_float)} -> empty mask and day-plan per hour."""
    dates, hours = g.local_date.to_numpy(), g.local_hour.to_numpy()
    empty = np.zeros(len(g), dtype=bool)
    setback_day = np.zeros(len(g), dtype=bool)
    for i, (d, hr) in enumerate(zip(dates, hours)):
        pl = plans.get(pd.Timestamp(d))
        if pl is None:
            continue
        used, arr = pl
        if not used:
            empty[i] = setback_day[i] = True
        elif np.isfinite(arr) and hr < int(np.floor(arr)):
            empty[i] = True
    return empty, setback_day


def simulate(S0, Tout, empty, tau_short, tau_long, comfort, rate, triggered=None):
    """Returns T_S1, mode per hour and edge-case counters (see 'Edge cases' in the module docstring).
    triggered: hours where the presence safeguard ended a setback; such a window gets NO early warm-up (the
    controller could not know in advance); the room warms from that hour on (late-recovery loop)."""
    n = len(S0)
    T1 = S0.copy()
    mode = np.zeros(n, dtype=np.int8)           # 0 comfort, 1 setback, 2 recovery
    ok = np.isfinite(S0) & np.isfinite(Tout)
    e = empty & ok
    info = {"windows": 0, "windows_season_end": 0, "windows_end_at_gap": 0, "windows_start_still_late": 0,
            "warmup_hours_no_heat_needed": 0, "windows_ended_by_presence": 0}
    h = 0
    while h < n:
        if not e[h]:
            h += 1
            continue
        a = h
        while h < n and e[h]:
            h += 1
        b = h                                   # first non-empty hour after the window (or n)
        if b - a < MIN_EMPTY_H:
            continue
        info["windows"] += 1
        info["windows_season_end"] += int(b >= n)
        info["windows_end_at_gap"] += int(b < n and not ok[b])
        tau = tau_long if (b - a) >= LONG_H else tau_short
        # C6 fix: start from the SIMULATED temperature of the hour before. It equals S0 unless the room was still
        # warming up late from the previous window; v1 used S0 there and forgot that leftover coldness.
        if a > 0 and np.isfinite(T1[a - 1]):
            t0 = T1[a - 1]
            info["windows_start_still_late"] += int(T1[a - 1] < S0[a - 1] - 1e-9)
        else:
            t0 = S0[a]
        tp = t0
        for k in range(a, b):                   # predicted temperature at the arrival if setback ran through
            tp = setback_step(tp, Tout[k], tau, FLOOR_C)
        # C4 fix: the season end is treated like an arrival, so the last window also pays its warm-up
        # (v1: no warm-up at all when b = n).
        r = max(a, b - lead_hours(tp, comfort, rate, TOL_C))
        if triggered is not None and b < n and triggered[b]:
            r = b                               # safeguard: unplanned arrival, warm-up starts only at detection
            info["windows_ended_by_presence"] += 1
        target = S0[b] if b < n and np.isfinite(S0[b]) else S0[b - 1]   # v2: today's temperature AT the arrival
        t = t0
        for k in range(a, r):
            t = min(setback_step(t, Tout[k], tau, FLOOR_C), S0[k])
            T1[k], mode[k] = t, 1
        for k in range(r, b):
            if t > target + 1e-9:
                # D3 fix: already ABOVE today's arrival temperature -> no heat needed; the room follows the
                # (a room that warmed up TO the target stays there: recovery_step holds it at the target)
                # setback rule (free cooling, never warmer than today in that hour) instead of being set to the
                # target at once (v2 first draft: recovery_step dropped it to the target in one step).
                t = min(setback_step(t, Tout[k], tau, FLOOR_C), S0[k])
                T1[k], mode[k] = t, 1
                info["warmup_hours_no_heat_needed"] += 1
                continue
            t = recovery_step(t, rate, target)  # v1 used S0[k] here: held the warm-up down (artifact, see s09b)
            T1[k], mode[k] = t, 2
        k = b
        while k < n and ok[k] and not e[k] and t < S0[k] - 1e-9:   # late: still recovering after the arrival
            t = recovery_step(t, rate, S0[k])
            T1[k], mode[k] = t, 2
            if t >= S0[k] - 1e-9:
                break       # caught up with today's curve: from the next hour the room follows S0 (v2 fix, s09b)
            k += 1
    return T1, mode, info


rows, hourly_keep, n_checked = [], [], 0
for room, g in s0.groupby("room_id", sort=False):
    if room not in prm.index:
        continue
    pr = prm.loc[room]
    S0 = g.temp_s0_c.to_numpy(float)
    Tout = g.temp_out_c.to_numpy(float)
    meas = (g.s0_source == "measured").to_numpy()
    thr = pr.comfort_c - TOL_C
    dates = g.local_date.to_numpy()
    hours = g.local_hour.to_numpy()
    rp = pred[pred.room_id == room].set_index("local_date")
    ci = rp.index.get_indexer(pd.DatetimeIndex(dates))
    closure_h = take(rp.closure_block.to_numpy(bool), ci, False).astype(bool)
    cls = np.where(closure_h, "closure", np.where(g.local_weekday.to_numpy() >= 6, "weekend", "weekday"))
    xmas = (dates >= np.datetime64(XMAS[0])) & (dates <= np.datetime64(XMAS[1]))
    gap0 = np.where(meas, S0 - Tout, 0.0)
    for planner, (ucol, acol) in PLANNERS.items():
        plan = day_plans(rp, ucol, acol)
        empty, sb_day = hourly_empty(dates, hours, plan)
        if n_checked < 3:                       # proof that the faster lookup equals the v1 loop
            plans = {}                          # the v1 row-by-row code, unchanged
            for d, r in rp.iterrows():
                used = r[ucol]
                arr = r[acol] if pd.notna(r[acol]) else r["P3_rolling_8wk_arr"]
                if pd.isna(used):
                    used, arr = True, r["P3_rolling_8wk_arr"]
                plans[d] = (bool(used), float(arr) if pd.notna(arr) else np.nan)
            e_old, sb_old = hourly_empty_loop(g, plans)
            if not (np.array_equal(empty, e_old) and np.array_equal(sb_day, sb_old)):
                raise SystemExit(f"vectorised plan lookup differs from the v1 loop: room {room}, {planner}")
        trig = None
        if planner in SAFEGUARD:
            empty, trig = apply_safeguard(empty, dates, g.occ_15min.fillna(False).to_numpy(bool))
        for case in CASES:
            tau_s = pr.tau_opt_h if case == "optimistic" else pr.tau_cons_h
            tau_l = pr.tau_pess_h if case == "pessimistic" else tau_s
            T1, mode, info = simulate(S0, Tout, empty, tau_s, tau_l, pr.comfort_c, pr.rate_c_per_h, trig)
            gap1 = np.where(meas, T1 - Tout, 0.0)
            res = {"planner": planner, "tau_case": case, "room_id": room, "family": pr.family,
                   "measured_hours": int(meas.sum()), "gap_s0": gap0.sum(), "gap_s1": gap1.sum(),
                   "setback_hours": int(((mode == 1) & meas).sum()), "recovery_hours": int(((mode == 2) & meas).sum())}
            res.update(info)                    # edge-case counters C4, C5, C6, D3
            res["measured_hours_without_plan"] = int((meas & (ci < 0)).sum())                         # A2 + A3
            res["warmer_than_today_h"] = int((meas & (T1 > S0 + 1e-9)).sum())                       # v2 warm-up
            # E1: s08 counts unknown 5-min slots as 'not occupied', so unknown hours are found via n_slots_known
            # (0 = no known slot in that hour; 1-11 = partly known), not via an empty occ_15min
            extra_any = meas & (T1 < thr) & ~(S0 < thr)
            nk = g.n_slots_known.fillna(0).to_numpy()
            res["cold_hours_occ_unknown"] = int((extra_any & (nk == 0)).sum())
            res["cold_hours_occ_partly_known"] = int((extra_any & (nk > 0) & (nk < 12)).sum())
            for c in ["weekday", "weekend", "closure"]:
                res[f"gap_s0_{c}"], res[f"gap_s1_{c}"] = gap0[cls == c].sum(), gap1[cls == c].sum()
            res["gap_s0_xmas"], res["gap_s1_xmas"] = gap0[xmas].sum(), gap1[xmas].sum()
            for occ_name in ["occ_15min", "occ_any"]:
                occ = g[occ_name].fillna(False).to_numpy(bool) & meas
                cold1, cold0 = occ & (T1 < thr), occ & (S0 < thr)
                extra = cold1 & ~cold0
                sfx = "" if occ_name == "occ_15min" else "_any"
                res["occupied_hours" + sfx] = int(occ.sum())
                res["occ_on_setback_h" + sfx] = int(extra.sum())
                res["occ_on_setback_plan_miss_h" + sfx] = int((extra & sb_day).sum())
                res["occ_on_setback_late_h" + sfx] = int((extra & ~sb_day).sum())
                res["occ_on_setback_days" + sfx] = int(pd.Series(dates[extra]).nunique())
                res["extra_degree_h_below" + sfx] = float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum())
            rows.append(res)
            if case == "central":
                hourly_keep.append(pd.DataFrame({"planner": planner, "room_id": room, "hour_utc": g.hour_utc.to_numpy(),
                                                 "temp_s1_c": np.round(T1, 4), "mode": mode}))
    n_checked += 1
    if n_checked == 3:
        print("plan lookup check: vectorised = v1 loop on the first 3 rooms (all 4 planners)", flush=True)

R = pd.DataFrame(rows)
R["saving_pct"] = 100 * (1 - R.gap_s1 / R.gap_s0)
R.to_csv(OUT / "s09_room_results.csv", index=False)
duckdb.from_df(pd.concat(hourly_keep, ignore_index=True)).write_parquet(str(OUT / "s09_hourly_central.parquet"))

# ---------------------------------------------------------------- pooled summary
summ = []
for grp_name, sel in [("all", R.family.notna()), ("Elsys", R.family == "Elsys"), ("RN2483", R.family == "RN2483")]:
    for (planner, case), g in R[sel].groupby(["planner", "tau_case"], sort=False):
        s = {"group": grp_name, "planner": planner, "tau_case": case, "rooms": len(g),
             "saving_pct": 100 * (1 - g.gap_s1.sum() / g.gap_s0.sum())}
        for c in ["weekday", "weekend", "closure", "xmas"]:
            s[f"saving_{c}_pct"] = 100 * (1 - g[f"gap_s1_{c}"].sum() / g[f"gap_s0_{c}"].sum()) \
                if g[f"gap_s0_{c}"].sum() > 0 else np.nan
            s[f"share_of_s0_{c}_pct"] = 100 * g[f"gap_s0_{c}"].sum() / g.gap_s0.sum() if c != "xmas" else np.nan
        for col in ["occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h", "occ_on_setback_late_h",
                    "occ_on_setback_days", "extra_degree_h_below", "occ_on_setback_h_any", "occ_on_setback_days_any"]:
            s[col] = g[col].sum()
        s["occ_on_setback_share_pct"] = 100 * g.occ_on_setback_h.sum() / g.occupied_hours.sum()
        summ.append(s)
S = pd.DataFrame(summ).round(2)
S.to_csv(OUT / "s09_summary.csv", index=False)

print("\n=== saving % (measured hours, pooled over rooms) by planner and tau case ===")
print(S[S.group == "all"].pivot(index="planner", columns="tau_case", values="saving_pct")[CASES]
      .loc[list(PLANNERS)].round(1).to_string())
print("\n=== central case, all rooms: where the saving comes from, and the comfort cost ===")
cols = ["planner", "saving_pct", "saving_weekday_pct", "saving_weekend_pct", "saving_closure_pct", "saving_xmas_pct",
        "occ_on_setback_h", "occ_on_setback_plan_miss_h", "occ_on_setback_late_h", "occ_on_setback_days",
        "occ_on_setback_share_pct", "occ_on_setback_h_any"]
print(S[(S.group == "all") & (S.tau_case == "central")][cols].to_string(index=False))
print("\nshare of today's sum(T_in - T_out) by day class (%):",
      S[(S.group == "all") & (S.tau_case == "central")].iloc[0][["share_of_s0_weekday_pct", "share_of_s0_weekend_pct",
                                                                   "share_of_s0_closure_pct"]].to_dict())
print("\n=== per family, central case ===")
print(S[(S.group != "all") & (S.tau_case == "central")][["group", "planner", "rooms", "saving_pct",
                                                           "occ_on_setback_h", "occ_on_setback_share_pct"]]
      .to_string(index=False))
V1 = OUT / "s09_v1" / "s09_summary.csv"
if V1.exists():
    v1 = pd.read_csv(V1)
    keys = ["group", "planner", "tau_case"]
    cmp = S[S.group == "all"].merge(v1[v1.group == "all"], on=keys, suffixes=("_v2", "_v1"))
    print("\n=== v1 (warm-up capped at S0 of each hour) vs v2 (warm-up towards S0 at the arrival), all rooms ===")
    print(cmp[["planner", "tau_case", "saving_pct_v1", "saving_pct_v2", "occ_on_setback_h_v1", "occ_on_setback_h_v2",
               "occ_on_setback_late_h_v1", "occ_on_setback_late_h_v2", "occ_on_setback_plan_miss_h_v2"]]
          .to_string(index=False))

# ---------------------------------------------------------------- edge-case report (how big is each bias?)
EDGE = ["windows", "windows_season_end", "windows_end_at_gap", "windows_start_still_late",
        "warmup_hours_no_heat_needed", "warmer_than_today_h", "measured_hours_without_plan", "cold_hours_occ_unknown",
        "cold_hours_occ_partly_known", "windows_ended_by_presence", "occ_on_setback_h", "measured_hours"]
E = R.groupby(["planner", "tau_case"], sort=False)[EDGE].sum().reset_index()
E.to_csv(OUT / "s09_edge_report.csv", index=False)
print("\n=== edge-case report, central tau, all rooms (sums over rooms) ===")
print("  C4 windows_season_end        windows that run to 4 Mar; v2 now charges their warm-up (was free in v1)")
print("  C5 windows_end_at_gap         windows cut by a data gap (room restarts at today's temperature: conservative)")
print("  C6 windows_start_still_late   windows that start while the room is still warming up late; v2 keeps the "
      "leftover coldness")
print("  D3 warmup_hours_no_heat_needed  warm-up hours where the room was already above today's arrival temperature")
print("     warmer_than_today_h        measured hours where S1 > S0 (the v2 early warm-up; counted as extra loss)")
print("  A2/A3 measured_hours_without_plan  hours heated as today because s06 has no plan for that day")
print("  E1 cold_hours_occ_unknown     extra cold hours (S1 < comfort-0.5, S0 not) where occupancy is UNKNOWN: "
      "possible hidden comfort cost, compare with occ_on_setback_h (n_slots_known = 0)")
print("     cold_hours_occ_partly_known  the same where only some 5-min slots of the hour are known (1-11 of 12)")
print("     windows_ended_by_presence  setbacks ended by the on-day safeguard (C2_safeguard only)")
print(E[E.tau_case == "central"].drop(columns="tau_case").to_string(index=False))
print(f"\nwritten: s09_room_results.csv, s09_summary.csv, s09_edge_report.csv, s09_hourly_central.parquet in {OUT}")

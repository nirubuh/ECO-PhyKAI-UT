"""Step s19b (2026-11-26, user approval): the ONE hourly test run of the vacancy-timeout planners.
Design: analysis/sim/DESIGN-vacancy-timeout.md. Settings were chosen in s19a on the 2024-25 season only
(out/s19/s19a_choice.csv: VT10 = k 1 h / H0 17 h, VT05 = k 2 h / H0 16 h); the rule arrival A_rule_90 comes from
s18 (out/s18/s18_test_predictions.csv).

Planners (all fixed before this run; all use C2's heat / setback days)
    C2+A_rule_90+VT10        MAIN CANDIDATE: rule arrival + vacancy timeout, 10 % setting
    C2+A_rule_90+VT05        rule arrival + timeout, 5 % setting
    C2+VT10                  C2's arrival + timeout (the timeout's own effect)
    C2+A_rule_90+VT10ad      rule arrival + ADAPTIVE timeout: every room starts with VT10's k; every Monday, if the
                             room's fired days with known evenings in the last 28 days before that Monday number >= 5
                             and more than 10 % of them had a return, the room's k goes up by 1 h (max 4); never down;
                             H0 stays 17 h. Fired / return days are the ones the timeout actually had under the
                             room's current k (days before a change are dropped after it; no look-ahead).
    C2+A_rule_90+D_rule_90   the s18b best row, re-simulated as a comparison (GUARD G2: must equal s18b exactly)
    C2+A_rule_90+D_rule_90_after_sg   FAIR comparison (user, 2026-11-26, before any run): the same predicted-departure
                             evening, but added after the plan's safeguard with its own safeguard, as the timeout; in
                             s18b a morning trigger cancelled the evening setback for that day
    each WITHOUT and WITH the presence safeguard (_sg; the design is with it); C2_rule, C2_safeguard, oracle as the s09
    check rows (GUARD G1).
Vacancy timeout (heat days only = plan row and planned used): at the end of local hour h it fires if a 15-min stay
    (occ_15min) happened at or before h that day, the next hour h+1 is at or after H0, and the last k hours are known
    (occ_any not missing) with no occupied 5-min slot (occ_any false); an unknown hour resets the count. Hours h+1 to the
    end of the local day become setback hours. Same rule and code logic as s19a's replay (unit-checked there).
How it combines with the safeguard (_sg):
    1. the plan's empty hours get the s09 safeguard (a 15-min stay in a planned-empty hour ends the plan's setback for
       the rest of the day), exactly as for C2_safeguard;
    2. the timeout hours are added AFTER that, as a new observation (so a morning safeguard trigger does not stop the
       evening timeout), and get their own safeguard: a 15-min stay in a timeout hour ends the timeout setback for the
       rest of the day, with the warm-up starting at that hour (as every safeguard trigger in the plant).
    Without the safeguard (rows printed for completeness only) nobody re-heats after a return.
Extra cold occupied hours split: plan_miss (planned setback day) / timeout (after the timeout fired that day,
    including the re-heat after a return) / evening (after an s18 predicted departure) / late (the rest: warm-up late).
Groups: main = 72 unflagged rooms (as s09c); within it confirmed / unconfirmed (s18 room_group); flagged apart.
Method, constants, tau cases, scores and the s09 guard: identical to s18b_simulate_models.py (the copied s09
functions are unchanged). Outputs (out/s19/): s19b_room_results.csv, s19b_summary_split.csv, s19b_timeout_days.csv
(one row per room x timeout setting x heat day), s19b_adaptive_k_changes.csv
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
CASES = ["optimistic", "central", "pessimistic"]
CHECK = {"C2_rule": ("C2_closure_blocks_used", "C2_closure_blocks_arr", False),
         "C2_safeguard": ("C2_closure_blocks_used", "C2_closure_blocks_arr", True),
         "oracle": ("oracle_used", "oracle_arr", False)}
STEP, DIR = "s19b", OUT / "s19"
MAIN = "C2+A_rule_90+VT10_sg"
AD_WINDOW_D, AD_MIN_FIRED, AD_TARGET, AD_K_MAX = 28, 5, 0.10, 4   # adaptive rule, fixed in the design

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
s0 = duckdb.sql(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
s0["local_date"] = pd.to_datetime(s0.local_date)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)
P = pd.read_csv(OUT / "s18" / "s18_test_predictions.csv", parse_dates=["local_date"])
pred = pred.merge(P[["room_id", "local_date", "A_rule_90", "D_rule_90"]], on=["room_id", "local_date"], how="left")
if pred.duplicated(["room_id", "local_date"]).any():
    raise SystemExit("STOP (A4): duplicate room-days")
GROUP = P.drop_duplicates("room_id").set_index("room_id").room_group
pred["arr_A_rule_90"] = pred.A_rule_90.where(pred.A_rule_90.notna(), pred.C2_closure_blocks_arr)
CH = pd.read_csv(DIR / "s19a_choice.csv").set_index("setting")
VT = {"VT10": (int(CH.loc["VT10", "k"]), int(CH.loc["VT10", "H0"]), False),
      "VT05": (int(CH.loc["VT05", "k"]), int(CH.loc["VT05", "H0"]), False),
      "VT10ad": (int(CH.loc["VT10", "k"]), int(CH.loc["VT10", "H0"]), True)}
print(f"timeout settings from s19a: {VT}")

# planner -> (used col, arrival col, safeguard, departure col or None, timeout setting or None, departure after sg)
PLANNERS = {n: (u, a, sg, None, None, False) for n, (u, a, sg) in CHECK.items()}
for name, acol, dcol, vt in [("C2+A_rule_90+D_rule_90", "arr_A_rule_90", "D_rule_90", None),
                             ("C2+A_rule_90+VT10", "arr_A_rule_90", None, "VT10"),
                             ("C2+A_rule_90+VT05", "arr_A_rule_90", None, "VT05"),
                             ("C2+VT10", "C2_closure_blocks_arr", None, "VT10"),
                             ("C2+A_rule_90+VT10ad", "arr_A_rule_90", None, "VT10ad")]:
    for suf, sg in [("", False), ("_sg", True)]:
        PLANNERS[name + suf] = ("C2_closure_blocks_used", acol, sg, dcol, vt, False)
# fair comparison row (user, 2026-11-26, before any s19b run): the s18b departure evening, but added AFTER the plan's
# safeguard like the timeout (so an early morning arrival no longer cancels it). Only with the safeguard: without
# it the two orders give the same hours.
PLANNERS["C2+A_rule_90+D_rule_90_after_sg"] = ("C2_closure_blocks_used", "arr_A_rule_90", True, "D_rule_90", None,
                                               True)
print(f"{STEP}: test room-days {len(pred):,}; S0 rows {len(s0):,}; planners {len(PLANNERS)} x {len(CASES)} tau cases;"
      f" main candidate {MAIN}")


# ---------------------------------------------------------------- copied verbatim from s09_rule_planner.py (v2)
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


def simulate(S0, Tout, empty, tau_short, tau_long, comfort, rate, triggered=None):
    """Returns T_S1, mode per hour and edge-case counters (s09 v2)."""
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
        if a > 0 and np.isfinite(T1[a - 1]):
            t0 = T1[a - 1]
            info["windows_start_still_late"] += int(T1[a - 1] < S0[a - 1] - 1e-9)
        else:
            t0 = S0[a]
        tp = t0
        for k in range(a, b):                   # predicted temperature at the arrival if setback ran through
            tp = setback_step(tp, Tout[k], tau, FLOOR_C)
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
                t = min(setback_step(t, Tout[k], tau, FLOOR_C), S0[k])
                T1[k], mode[k] = t, 1
                info["warmup_hours_no_heat_needed"] += 1
                continue
            t = recovery_step(t, rate, target)
            T1[k], mode[k] = t, 2
        k = b
        while k < n and ok[k] and not e[k] and t < S0[k] - 1e-9:   # late: still recovering after the arrival
            t = recovery_step(t, rate, S0[k])
            T1[k], mode[k] = t, 2
            if t >= S0[k] - 1e-9:
                break
            k += 1
    return T1, mode, info
# ---------------------------------------------------------------- end of the copied code


def timeout_day(lh, any_known, any_on, stay_on, stay_known, k, h0):
    """One heat day (hours in UTC order) -> (fired, first setback position or -1, returned, unknown_after).
    Same logic as s19a replay(): fires at the end of position i if a stay at or before i, >= k known empty hours
    ending at i, and the next hour's local hour >= h0."""
    n = len(lh)
    seen = np.cumsum(stay_on) > 0
    run = np.zeros(n, int)
    for i in range(n):
        if any_known[i] and not any_on[i]:
            run[i] = (run[i - 1] if i else 0) + 1
    ok = seen[:-1] & (run[:-1] >= k) & (lh[1:] >= h0)
    if not ok.any():
        return False, -1, False, False
    f = int(np.argmax(ok)) + 1
    ret_pos = np.flatnonzero(stay_on[f:])
    unk_pos = np.flatnonzero(~stay_known[f:])
    first_ret = ret_pos[0] if len(ret_pos) else np.inf
    first_unk = unk_pos[0] if len(unk_pos) else np.inf
    return True, f, bool(first_ret < first_unk), bool(first_unk < first_ret)


def timeout_hours(room, dates, hours, heat, any_known, any_on, stay_on, stay_known, setting):
    """Per hour: True from the timeout's first setback hour to the end of that local day (heat days only).
    Returns the mask, the day events and (adaptive only) the k changes."""
    k0, h0, adaptive = VT[setting]
    mask = np.zeros(len(dates), dtype=bool)
    day = pd.factorize(dates)[0]
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(dates)]
    k, hist, events, changes = k0, [], [], []
    for s, e in zip(starts, ends):
        d = pd.Timestamp(dates[s])
        if adaptive and d.weekday() == 0:          # Monday: look at the last 28 days before today only
            w = [r for (dd, fk, rt) in hist if d - pd.Timedelta(days=AD_WINDOW_D) <= dd < d and fk for r in [rt]]
            if len(w) >= AD_MIN_FIRED and np.mean(w) > AD_TARGET and k < AD_K_MAX:
                changes.append({"room_id": room, "monday": d, "k_from": k, "k_to": k + 1, "fired_known_days": len(w),
                                "return_rate_pct": 100 * np.mean(w)})
                k += 1
                hist = []                          # only days under the room's CURRENT k count after a change
        if not heat[s]:
            continue
        fired, f, ret, unk = timeout_day(hours[s:e], any_known[s:e], any_on[s:e], stay_on[s:e], stay_known[s:e], k, h0)
        if fired:
            mask[s + f:e] = True
        hist.append((d, fired and not unk, ret))
        events.append({"room_id": room, "setting": setting, "local_date": d, "k": k, "H0": h0, "fired": fired,
                       "fire_hour": int(hours[s + f]) if fired else np.nan, "returned": ret, "unknown_after": unk})
    return mask, events, changes


rows, EVENTS, CHANGES = [], [], []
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
    gap0 = np.where(meas, S0 - Tout, 0.0)
    occ15 = g.occ_15min.fillna(False).to_numpy(bool)
    occ15_known = g.occ_15min.notna().to_numpy(bool)
    any_known = g.occ_any.notna().to_numpy(bool)
    any_on = g.occ_any.fillna(True).to_numpy(bool)          # unknown -> not 'empty' (it only resets the count)
    TMASK = {}                                              # the timeout mask depends only on C2's heat days
    for planner, (ucol, acol, sg, dcol, vt, dep_after) in PLANNERS.items():
        plan = day_plans(rp, ucol, acol)
        empty, sb_day = hourly_empty(dates, hours, plan)
        dep_mask = np.zeros(len(empty), dtype=bool)
        if dcol:                                # as s18b: evening setback after the predicted departure
            dval = take(rp[dcol].to_numpy(float), ci, np.nan)
            aval = take(plan.arr.to_numpy(float), ci, np.nan)
            fd = np.floor(np.where(np.isfinite(dval), dval, 99.0))
            fa = np.floor(np.where(np.isfinite(aval), aval, -1.0))
            dep_mask = (ci >= 0) & ~sb_day & np.isfinite(dval) & (fd >= fa) & (hours > fd)
            if not dep_after:
                empty = empty | dep_mask
        trig = None
        if sg:
            empty, trig = apply_safeguard(empty, dates, occ15)
        if dcol and dep_after:                  # fair row: evening added after the plan's safeguard, own safeguard
            d_eff, trig3 = apply_safeguard(dep_mask & ~empty, dates, occ15)
            trig = trig | trig3
            empty = empty | d_eff
        t_mask = np.zeros(len(empty), dtype=bool)
        if vt:                                  # s19b: vacancy timeout, added after the plan's safeguard
            if vt not in TMASK:
                heat = (ci >= 0) & ~sb_day
                m, ev, chg = timeout_hours(room, dates, hours, heat, any_known, any_on, occ15, occ15_known, vt)
                TMASK[vt] = m
                EVENTS.extend(ev)
                CHANGES.extend(chg)
            t_mask = TMASK[vt]
            t_eff = t_mask & ~empty
            if sg:
                t_eff, trig2 = apply_safeguard(t_eff, dates, occ15)
                trig = trig | trig2
            empty = empty | t_eff
        for case in CASES:
            tau_s = pr.tau_opt_h if case == "optimistic" else pr.tau_cons_h
            tau_l = pr.tau_pess_h if case == "pessimistic" else tau_s
            T1, mode, info = simulate(S0, Tout, empty, tau_s, tau_l, pr.comfort_c, pr.rate_c_per_h, trig)
            gap1 = np.where(meas, T1 - Tout, 0.0)
            occ = occ15 & meas
            extra = occ & (T1 < thr) & ~(S0 < thr)
            res = {"planner": planner, "safeguard": sg, "tau_case": case, "room_id": room, "family": pr.family,
                   "measured_hours": int(meas.sum()), "gap_s0": gap0.sum(), "gap_s1": gap1.sum(),
                   "setback_hours": int(((mode == 1) & meas).sum()),
                   "occupied_hours": int(occ.sum()), "occ_on_setback_h": int(extra.sum()),
                   "occ_on_setback_plan_miss_h": int((extra & sb_day).sum()),
                   "occ_on_setback_late_h": int((extra & ~sb_day & ~dep_mask & ~t_mask).sum()),
                   "occ_on_setback_evening_h": int((extra & dep_mask).sum()),
                   "occ_on_setback_timeout_h": int((extra & ~sb_day & t_mask).sum()),
                   "occ_on_setback_days": int(pd.Series(dates[extra]).nunique()),
                   "extra_degree_h_below": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum())}
            res.update(info)
            for c in ["weekday", "weekend", "closure"]:
                res[f"gap_s0_{c}"], res[f"gap_s1_{c}"] = gap0[cls == c].sum(), gap1[cls == c].sum()
            rows.append(res)
R = pd.DataFrame(rows)

# ---------------------------------------------------------------- GUARD G1: reproduce s09 for the check planners
ref = pd.read_csv(OUT / "s09_room_results.csv")
ref = ref[ref.planner.isin(list(CHECK))]
chk = R[R.planner.isin(list(CHECK))].merge(ref, on=["planner", "tau_case", "room_id"], suffixes=("", "_s09"),
                                            how="outer", indicator=True)
d_gap = (chk.gap_s1 - chk.gap_s1_s09).abs().max()
d_occ = (chk.occ_on_setback_h - chk.occ_on_setback_h_s09).abs().max()
unmatched = int((chk._merge != "both").sum())
print(f"\nCHECK G1 vs s09_room_results (C2_rule, C2_safeguard, oracle; every room x tau case): rows {len(chk)}, "
      f"unmatched {unmatched}, max |gap_s1 diff| = {d_gap:.2e}, max |cold-hours diff| = {d_occ}")
if unmatched or d_gap > 1e-6 or d_occ > 0:
    raise SystemExit("STOP: this run does not reproduce s09; the new numbers would not be comparable. Nothing written.")
print("CHECK G1 passed: this run's copied plant and inputs reproduce s09 exactly")

# ---------------------------------------------------------------- GUARD G2: the s18b comparison row equals s18b
r18 = pd.read_csv(OUT / "s18" / "s18b_room_results.csv")
cmp_names = ["C2+A_rule_90+D_rule_90", "C2+A_rule_90+D_rule_90_sg"]
r18 = r18[r18.planner.isin(cmp_names)]
c2 = R[R.planner.isin(cmp_names)].merge(r18, on=["planner", "tau_case", "room_id"], suffixes=("", "_s18b"),
                                        how="outer", indicator=True)
d_gap2 = (c2.gap_s1 - c2.gap_s1_s18b).abs().max()
d_occ2 = max((c2[f"{c}"] - c2[f"{c}_s18b"]).abs().max() for c in
             ["occ_on_setback_h", "occ_on_setback_late_h", "occ_on_setback_evening_h", "occ_on_setback_plan_miss_h"])
un2 = int((c2._merge != "both").sum())
print(f"CHECK G2 vs s18b ({', '.join(cmp_names)}): rows {len(c2)}, unmatched {un2}, max |gap_s1 diff| = "
      f"{d_gap2:.2e}, max |cold-hours diff| = {d_occ2}")
if un2 or d_gap2 > 1e-6 or d_occ2 > 0:
    raise SystemExit("STOP (G2): the s18b comparison row is not reproduced. Nothing written.")
print("CHECK G2 passed")

R["saving_pct"] = 100 * (1 - R.gap_s1 / R.gap_s0)
R.to_csv(DIR / f"{STEP}_room_results.csv", index=False)
EV = pd.DataFrame(EVENTS)
EV.to_csv(DIR / f"{STEP}_timeout_days.csv", index=False)
CHG = pd.DataFrame(CHANGES, columns=["room_id", "monday", "k_from", "k_to", "fired_known_days", "return_rate_pct"])
CHG.round(1).to_csv(DIR / f"{STEP}_adaptive_k_changes.csv", index=False)

# ---------------------------------------------------------------- pooled, main / flagged apart (as s09c)
flags = pd.read_csv(OUT / "room_flags.csv")
R = R.merge(flags[["room_id", "flag_always_occupied"]], on="room_id", how="left")
R["flag_always_occupied"] = R.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
SUMS = ["measured_hours", "gap_s0", "gap_s1", "gap_s0_weekday", "gap_s1_weekday", "gap_s0_weekend", "gap_s1_weekend",
        "gap_s0_closure", "gap_s1_closure", "occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_late_h", "occ_on_setback_evening_h", "occ_on_setback_timeout_h", "occ_on_setback_days",
        "extra_degree_h_below", "windows_ended_by_presence"]


def pool(df):
    s = df.groupby(["planner", "tau_case"], sort=False)[SUMS].sum()
    s.insert(0, "rooms_with_measured_hours",
             df[df.measured_hours > 0].groupby(["planner", "tau_case"], sort=False).room_id.nunique())
    s["saving_pct"] = 100 * (1 - s.gap_s1 / s.gap_s0)
    for c in ["weekday", "weekend", "closure"]:
        s[f"saving_{c}_pct"] = 100 * (1 - s[f"gap_s1_{c}"] / s[f"gap_s0_{c}"])
    s["occ_on_setback_share_pct"] = 100 * s.occ_on_setback_h / s.occupied_hours
    return s


R["room_group"] = R.room_id.map(GROUP)
S = pd.concat({"main_unflagged": pool(R[~R.flag_always_occupied]), "flagged_apart": pool(R[R.flag_always_occupied]),
               "main_confirmed": pool(R[~R.flag_always_occupied & (R.room_group == "confirmed")]),
               "main_unconfirmed": pool(R[~R.flag_always_occupied & (R.room_group == "unconfirmed")]),
               "all": pool(R)}, names=["group"]).reset_index()
keep = ["group", "planner", "tau_case", "rooms_with_measured_hours", "saving_pct", "saving_weekday_pct",
        "saving_weekend_pct", "saving_closure_pct", "occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_late_h", "occ_on_setback_evening_h", "occ_on_setback_timeout_h", "occ_on_setback_days",
        "occ_on_setback_share_pct", "extra_degree_h_below", "windows_ended_by_presence"]
S[keep].round(2).to_csv(DIR / f"{STEP}_summary_split.csv", index=False)

show = ["planner", "saving_pct", "occ_on_setback_h", "occ_on_setback_plan_miss_h", "occ_on_setback_late_h",
        "occ_on_setback_evening_h", "occ_on_setback_timeout_h", "occ_on_setback_share_pct", "windows_ended_by_presence"]
for grp in ["main_unflagged", "main_confirmed", "main_unconfirmed", "flagged_apart"]:
    print(f"\n=== {STEP} {grp}, central tau ===")
    print(S[(S.group == grp) & (S.tau_case == "central")][show].round(2).to_string(index=False))
print(f"\n=== {STEP} main_unflagged: saving % per tau case (optimistic / central / pessimistic) ===")
print(S[S.group == "main_unflagged"].pivot_table(index="planner", columns="tau_case", values="saving_pct", sort=False)
      [CASES].round(2).to_string())

# ---------------------------------------------------------------- timeout behaviour on the test season (heat days)
EV = EV.merge(flags[["room_id", "flag_always_occupied"]], on="room_id", how="left")
EV["grp"] = np.where(EV.flag_always_occupied.astype("boolean").fillna(False).astype(bool), "flagged",
                     EV.room_id.map(GROUP).fillna("no_group"))
fk = EV[EV.fired & ~EV.unknown_after]
tb = EV.groupby(["setting", "grp"]).agg(heat_days=("fired", "size"), fired_pct=("fired", "mean"),
                                        fire_hour_median=("fire_hour", "median"))
tb["fired_pct"] *= 100
tb["return_rate_pct"] = 100 * fk.groupby(["setting", "grp"]).returned.mean()
print("\n=== timeout on the test season (heat days): fired share and return rate (s19a on 2024-25: VT10 7.3 %, "
      "VT05 3.9 %, confirmed rooms) ===")
print(tb.round(2).to_string())
print(f"\nadaptive VT10ad: k raised {len(CHG)} times in {CHG.room_id.nunique()} rooms; final k per room:")
print(EV[EV.setting == "VT10ad"].groupby(["grp", "room_id"]).k.max().groupby("grp").value_counts().unstack(fill_value=0)
      .to_string())
print(f"\nwritten: {DIR / (STEP + '_room_results.csv')}, {DIR / (STEP + '_summary_split.csv')}, "
      f"{DIR / (STEP + '_timeout_days.csv')}, {DIR / (STEP + '_adaptive_k_changes.csv')}")

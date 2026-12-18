"""Step s23 (2026-11-30, user approval): Test two zero-compute heating efficiency upgrades on top of v4_combined:
  1. Tiered 15 C setback floor:
       - floor15_closures : 15 C floor ONLY on confirmed UT closure_block hours (Christmas + adjacent weekends);
                            16 C everywhere else.
       - floor15_long24h  : 15 C floor on any setback window >= 24 h (closures + full empty weekends);
                            16 C on overnight / short setbacks (< 24 h).
  2. Holiday-skip look-back (C2_nohol):
       - In C2's rolling 8-week same-weekday history, exclude confirmed holiday / closure days
         (period in {'summer_holiday', 'christmas_closure', 'spring_break'} OR closure_block == True),
         so post-summer (late Sep / Oct) and post-Christmas weeks are never distorted by empty break weeks.

Guard G1: v4_combined reproduces s22_v4_room_results.csv (255 rows x 3 tau cases) with 0.00e+00 diff.
Status: POST-HOC / EXPLORATORY on winter 2025-26 (clean confirmation requires winter 2026-27).
Outputs (analysis/sim/out/s23/): s23_summary_split.csv, s23_room_results.csv
"""
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from plant import lead_hours, recovery_step, setback_step  # noqa: E402
from timeout_rule import timeout_hours_unified  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

ROOT = Path(r"C:\InternshipUT")
OUT = ROOT / "analysis/sim/out"
DIR22 = OUT / "s22"
DIR = OUT / "s23"
DIR.mkdir(exist_ok=True)

FLOOR_REG, FLOOR_DEEP = 16.0, 15.0
TOL_C, MIN_EMPTY_H, LONG_H, FOR_BUF = 0.5, 2, 24, 2.0
CASES = ["optimistic", "central", "pessimistic"]
HOL_PERIODS = {"summer_holiday", "christmas_closure", "spring_break"}
CAL = ROOT / "data/external/ut_calendar/ut_academic_calendar_2024_2026.csv"

# ---------------------------------------------------------------- Build holiday-skip C2 day plan (causal, no look-ahead)
d = pd.read_csv(
    OUT / "s05d_room_day_history.csv",
    usecols=["sensor", "local_date", "first_arrival_15min", "known_slots_after_5"],
    parse_dates=["local_date"],
)
smap = pd.read_csv(ROOT / "data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(smap, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0
d["has_stay"] = d.first_arrival_15min.notna()
r = d.groupby(["room_id", "local_date"]).agg(known=("known", "any"), used=("has_stay", "any")).reset_index()
r["used"] = r.used.astype(float).where(r.known)
r["weekday"] = r.local_date.dt.day_of_week

cal = pd.read_csv(CAL, usecols=["date", "is_weekend", "period", "university_closed"], parse_dates=["date"]).sort_values("date")
block = cal.university_closed.to_numpy(copy=True)
wk = cal.is_weekend.to_numpy()
changed = True
while changed:
    changed = False
    for i in range(len(cal)):
        if wk[i] and not block[i] and ((i > 0 and block[i - 1]) or (i + 1 < len(cal) and block[i + 1])):
            block[i] = True
            changed = True
cal["closure_block"] = block
r = r.merge(cal[["date", "period", "closure_block"]].rename(columns={"date": "local_date"}), on="local_date", how="left")
r["period"] = r.period.fillna("not_covered")
r["closure_block"] = r.closure_block.fillna(False).astype(bool)
r["is_break"] = r.closure_block | r.period.isin(HOL_PERIODS)

# Rolling 8 non-break observations of the same weekday, strictly before today (no look-ahead)
r = r.sort_values(["room_id", "weekday", "local_date"]).reset_index(drop=True)


def roll_nohol(df_grp):
    vals = df_grp["used"].to_numpy(float)
    brk = df_grp["is_break"].to_numpy(bool)
    out = np.full(len(vals), np.nan)
    buf = []
    for i in range(len(vals)):
        if len(buf) >= 3:
            out[i] = sum(buf[-8:]) / len(buf[-8:])
        if not brk[i] and np.isfinite(vals[i]):
            buf.append(vals[i])
    return pd.Series(out, index=df_grp.index)


p_parts = [roll_nohol(g) for _, g in r.groupby(["room_id", "weekday"], sort=False)]
r["p_used_nohol"] = pd.concat(p_parts).reindex(r.index)

# Merge into s06 test predictions (using exact same P2 train fallback if < 3 non-holiday weeks exist)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)
pred = pred.merge(r[["room_id", "local_date", "p_used_nohol"]], on=["room_id", "local_date"], how="left")
pred["C2_nohol_used"] = (pred.p_used_nohol.fillna(pred.p_used_train.fillna(1.0)) >= 0.5) & ~pred.closure_block

P18 = pd.read_csv(OUT / "s18/s18_test_predictions.csv", parse_dates=["local_date"])
pred = pred.merge(P18[["room_id", "local_date", "A_rule_90"]], on=["room_id", "local_date"], how="left")
pred["arr_A_rule_90"] = pred.A_rule_90.where(pred.A_rule_90.notna(), pred.C2_closure_blocks_arr)
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]

# Quick summary of how many test room-days changed between C2 and C2_nohol
changed_days = pred[pred.C2_closure_blocks_used != pred.C2_nohol_used]
print(f"Holiday-skip look-back changed {len(changed_days):,} of {len(pred):,} test room-days "
      f"(setback->heat: {int((changed_days.C2_nohol_used).sum())}, heat->setback: {int((~changed_days.C2_nohol_used).sum())})")

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
con = duckdb.connect()
s0 = con.execute(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
con.close()
s0["local_date"] = pd.to_datetime(s0.local_date)


def day_plans(rp, ucol):
    p3 = rp["P3_rolling_8wk_arr"]
    unknown = rp[ucol].isna()
    arr = rp["arr_A_rule_90"].where(rp["arr_A_rule_90"].notna(), p3).where(~unknown, p3)
    used = rp[ucol].where(~unknown, True).astype(bool)
    return pd.DataFrame({"used": used.to_numpy(bool), "arr": arr.to_numpy(float)}, index=rp.index)


def take(values, idx, missing):
    if len(values) == 0:
        return np.full(len(idx), missing)
    return np.where(idx >= 0, values[np.maximum(idx, 0)], missing)


def hourly_empty(dates, hours, plan):
    idx = plan.index.get_indexer(pd.DatetimeIndex(dates))
    has = idx >= 0
    used = take(plan.used.to_numpy(bool), idx, True)
    arr = take(plan.arr.to_numpy(float), idx, np.nan)
    sb = has & ~used
    early = has & used & np.isfinite(arr) & (hours < np.floor(np.where(np.isfinite(arr), arr, -1)))
    return sb | early, sb


def apply_safeguard(empty, dates, occ):
    day = pd.factorize(dates)[0]
    hit = empty & occ
    after = pd.Series(hit).groupby(day).cummax().to_numpy(bool)
    before = pd.Series(after).groupby(day).shift(fill_value=False).to_numpy(bool)
    return empty & ~after, after & ~before


def simulate_tiered(S0, Tout, empty, closure_h, tau_short, tau_long, comfort, rate, triggered, floor_mode):
    """Exact s22 plant with optional tiered 15 C floor:
      - 'flat16'   : 16 C everywhere (matches s22 v4_combined)
      - 'closures' : 15 C on closure_h hours, 16 C elsewhere
      - 'long24h'  : 15 C on any setback window >= 24 h (closures + full empty weekends), 16 C on < 24 h"""
    n = len(S0)
    T1 = S0.copy()
    ok = np.isfinite(S0) & np.isfinite(Tout)
    e = empty & ok
    h = 0
    while h < n:
        if not e[h]:
            h += 1
            continue
        a = h
        while h < n and e[h]:
            h += 1
        b = h
        if b - a < MIN_EMPTY_H:
            continue
        is_long = (b - a) >= LONG_H
        tau = tau_long if is_long else tau_short
        t0 = T1[a - 1] if (a > 0 and np.isfinite(T1[a - 1])) else S0[a]
        tp = t0
        for k in range(a, b):
            fl = FLOOR_DEEP if ((floor_mode == "closures" and closure_h[k]) or (floor_mode == "long24h" and is_long)) else FLOOR_REG
            tp = setback_step(tp, Tout[k] - FOR_BUF, tau, fl)
        r = max(a, b - lead_hours(tp, comfort, rate, TOL_C))
        if triggered is not None and b < n and triggered[b]:
            r = b
        target = S0[b] if b < n and np.isfinite(S0[b]) else S0[b - 1]
        t = t0
        for k in range(a, r):
            fl = FLOOR_DEEP if ((floor_mode == "closures" and closure_h[k]) or (floor_mode == "long24h" and is_long)) else FLOOR_REG
            t = min(setback_step(t, Tout[k], tau, fl), S0[k])
            T1[k] = t
        for k in range(r, b):
            fl = FLOOR_DEEP if ((floor_mode == "closures" and closure_h[k]) or (floor_mode == "long24h" and is_long)) else FLOOR_REG
            if t > target + 1e-9:
                t = min(setback_step(t, Tout[k], tau, fl), S0[k])
                T1[k] = t
                continue
            t = recovery_step(t, rate, target)
            T1[k] = t
        k = b
        while k < n and ok[k] and not e[k] and t < S0[k] - 1e-9:
            t = recovery_step(t, rate, S0[k])
            T1[k] = t
            if t >= S0[k] - 1e-9:
                break
            k += 1
    return T1


# planner -> (used_col, floor_mode)
PLANNERS = {
    "v4_combined (check)":              ("C2_closure_blocks_used", "flat16"),
    "v4 + floor15_closures":            ("C2_closure_blocks_used", "closures"),
    "v4 + floor15_long24h":             ("C2_closure_blocks_used", "long24h"),
    "v4 + skip_holidays":               ("C2_nohol_used",          "flat16"),
    "v4 + floor15_closures + skip_hol": ("C2_nohol_used",          "closures"),
    "v4 + floor15_long24h + skip_hol":  ("C2_nohol_used",          "long24h"),
}

rows = []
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
    any_on = g.occ_any.fillna(True).to_numpy(bool)

    plan_cache = {}
    for ucol in ("C2_closure_blocks_used", "C2_nohol_used"):
        pl = day_plans(rp, ucol)
        be, sb = hourly_empty(dates, hours, pl)
        be, bt = apply_safeguard(be, dates, occ15)
        has_p = ci >= 0
        is_h = has_p & ~sb
        arr_s = take(pl.arr.to_numpy(float), ci, np.nan)
        um, _, _ = timeout_hours_unified(room, ucol, dates, hours, has_p, is_h, arr_s,
                                         any_known, any_on, occ15, occ15_known, 1, 17, "wilson_bidir")
        teff, t2 = apply_safeguard(um & ~be, dates, occ15)
        plan_cache[ucol] = (be | teff, bt | t2, sb)

    for pname, (ucol, fmode) in PLANNERS.items():
        empty, trig, sb = plan_cache[ucol]
        for case in CASES:
            tau_s = pr.tau_opt_h if case == "optimistic" else pr.tau_cons_h
            tau_l = pr.tau_pess_h if case == "pessimistic" else tau_s
            T1 = simulate_tiered(S0, Tout, empty, closure_h, tau_s, tau_l, pr.comfort_c, pr.rate_c_per_h, trig, fmode)
            gap1 = np.where(meas, T1 - Tout, 0.0)
            occ = occ15 & meas
            extra = occ & (T1 < thr) & ~(S0 < thr)
            res = {
                "planner": pname, "tau_case": case, "room_id": room, "measured_hours": int(meas.sum()),
                "gap_s0": gap0.sum(), "gap_s1": gap1.sum(), "occupied_hours": int(occ.sum()),
                "occ_on_setback_h": int(extra.sum()),
                "plan_miss_h": int((extra & sb).sum()),
                "extra_deg_h": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum()),
            }
            for c in ["weekday", "weekend", "closure"]:
                res[f"gap_s0_{c}"], res[f"gap_s1_{c}"] = gap0[cls == c].sum(), gap1[cls == c].sum()
            rows.append(res)

R = pd.DataFrame(rows)

# ---------------------------------------------------------------- GUARD G1 vs s22
r22 = pd.read_csv(DIR22 / "s22_v4_room_results.csv")
chk = R[R.planner == "v4_combined (check)"].merge(
    r22[r22.planner == "v4_combined_exact_wx"], on=["tau_case", "room_id"], suffixes=("", "_s22"), how="outer", indicator=True
)
u1 = int((chk._merge != "both").sum())
dg1 = float((chk.gap_s1 - chk.gap_s1_s22).abs().max())
dc1 = int((chk.occ_on_setback_h - chk.occ_on_setback_h_s22).abs().max())
print(f"\nGUARD G1 vs s22 v4_combined ({len(chk)} rows): unmatched {u1}, max |gap_s1| {dg1:.2e}, max |cold_h| {dc1}")
if u1 or dg1 > 1e-6 or dc1 > 0:
    raise SystemExit("STOP (G1): does not reproduce s22. Nothing written.")
print("GUARD G1 passed!\n")

R = R.merge(flags, on="room_id", how="left")
R["flag_always_occupied"] = R.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
R.to_csv(DIR / "s23_room_results.csv", index=False)

M = R[~R.flag_always_occupied].groupby(["planner", "tau_case"], sort=False).agg(
    gap_s0=("gap_s0", "sum"), gap_s1=("gap_s1", "sum"),
    gap_s0_wk=("gap_s0_weekday", "sum"), gap_s1_wk=("gap_s1_weekday", "sum"),
    gap_s0_we=("gap_s0_weekend", "sum"), gap_s1_we=("gap_s1_weekend", "sum"),
    gap_s0_cl=("gap_s0_closure", "sum"), gap_s1_cl=("gap_s1_closure", "sum"),
    occ_h=("occupied_hours", "sum"), cold_h=("occ_on_setback_h", "sum"),
    plan_miss_h=("plan_miss_h", "sum"), deg_h=("extra_deg_h", "sum"),
).reset_index()
M["saving_pct"] = 100 * (1 - M.gap_s1 / M.gap_s0)
M["wk_pct"] = 100 * (1 - M.gap_s1_wk / M.gap_s0_wk)
M["we_pct"] = 100 * (1 - M.gap_s1_we / M.gap_s0_we)
M["cl_pct"] = 100 * (1 - M.gap_s1_cl / M.gap_s0_cl)
M.round(3).to_csv(DIR / "s23_summary_split.csv", index=False)

piv = M.pivot(index="planner", columns="tau_case", values="saving_pct")
cen = M[M.tau_case == "central"].set_index("planner")
order = list(PLANNERS.keys())
tbl = pd.DataFrame({
    "opt_%": piv.loc[order, "optimistic"],
    "central_%": piv.loc[order, "central"],
    "pess_%": piv.loc[order, "pessimistic"],
    "wk_%": cen.loc[order, "wk_pct"],
    "we_%": cen.loc[order, "we_pct"],
    "cl_%": cen.loc[order, "cl_pct"],
    "cold_h": cen.loc[order, "cold_h"],
    "plan_miss": cen.loc[order, "plan_miss_h"],
    "deg_h": cen.loc[order, "deg_h"],
})
tbl["d_vs_v4_pp"] = tbl["central_%"] - tbl.loc["v4_combined (check)", "central_%"]
tbl["d_cold_vs_v4"] = tbl["cold_h"] - tbl.loc["v4_combined (check)", "cold_h"]
print("=== s23 UPGRADES ON TOP OF v4_combined (72 main rooms, 2025-26, POST-HOC / EXPLORATORY) ===")
print(tbl.round(2).to_string())

sys.stdout.flush()
os._exit(0)

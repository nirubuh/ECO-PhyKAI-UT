"""Step s22 (2026-11-30): Combined System Design v4 offline model verification & full 3-tau benchmark.

Evaluates the exact combined v4 model specified in study-guide/system-design-technical.md (v4):
    - Day plan        : C2 (rolling 8-wk same weekday >= 50 %, closure blocks set back)
    - Arrival         : A_rule_90 (2 % quantile, 28-day fallback)
    - Evening timeout : VT10_unified (after 17:00, any heated room empty for k hours -> setback until midnight)
                        from timeout_rule.timeout_hours_unified()
    - Adaptive k      : wilson_bidir (28 d up: Wilson lower > 10 %; 42 d down: Wilson upper <= 10 %, >= 10 fired d)
    - Weather buffer  : -2.0 C on T_out_forecast inside plant.predict_setback_end() for lead_hours
    - Safety rule     : all-day presence safeguard (15-min stay ends setback immediately)

Guards (all must pass with 0 difference before anything is written):
    G1  C2_safeguard and VT10_s19b reproduce s19b_room_results.csv across all 3 tau cases (510 rows)
    G2  VT10_unified (fixed k=1, 0 C buffer) via timeout_hours_unified() reproduces s20b_room_results.csv
        across all 3 tau cases (255 rows)

Also runs the +2 C warm-biased weather forecast stress test on the combined v4 model, and converts the
combined v4 saving % to building MWh scale using e01's weather-dependent 7-building heat base.

Status: POST-HOC / EXPLORATORY on winter 2025-26 (clean confirmation requires winter 2026-27).
Outputs (analysis/sim/out/s22/):
    s22_v4_room_results.csv, s22_v4_summary_split.csv, s22_v4_k_changes.csv
"""
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from plant import lead_hours, predict_setback_end, recovery_step, setback_step  # noqa: E402
from timeout_rule import timeout_hours, timeout_hours_unified  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

ROOT = Path(r"C:\InternshipUT")
OUT = ROOT / "analysis/sim/out"
DIR19 = OUT / "s19"
DIR20 = OUT / "s20"
DIR = OUT / "s22"
DIR.mkdir(exist_ok=True)

FLOOR_C, TOL_C, MIN_EMPTY_H, LONG_H = 16.0, 0.5, 2, 24
CASES = ["optimistic", "central", "pessimistic"]

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
con = duckdb.connect()
s0 = con.execute(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
con.close()
s0["local_date"] = pd.to_datetime(s0.local_date)

pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)
P18 = pd.read_csv(OUT / "s18/s18_test_predictions.csv", parse_dates=["local_date"])
pred = pred.merge(P18[["room_id", "local_date", "A_rule_90"]], on=["room_id", "local_date"], how="left")
GROUP = P18.drop_duplicates("room_id").set_index("room_id").room_group
pred["arr_A_rule_90"] = pred.A_rule_90.where(pred.A_rule_90.notna(), pred.C2_closure_blocks_arr)
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]


def day_plans(rp, acol):
    p3 = rp["P3_rolling_8wk_arr"]
    unknown = rp["C2_closure_blocks_used"].isna()
    arr = rp[acol].where(rp[acol].notna(), p3).where(~unknown, p3)
    used = rp["C2_closure_blocks_used"].where(~unknown, True).astype(bool)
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


def simulate_v4(S0, Tout, empty, tau_short, tau_long, comfort, rate, triggered, forecast_err_c=0.0, forecast_buf_c=0.0):
    """Exact s09/s19b/s20b plant using plant.predict_setback_end(..., forecast_buffer_c)."""
    n = len(S0)
    T1 = S0.copy()
    mode = np.zeros(n, dtype=np.int8)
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
        tau = tau_long if (b - a) >= LONG_H else tau_short
        t0 = T1[a - 1] if (a > 0 and np.isfinite(T1[a - 1])) else S0[a]
        # Controller predicts end-of-setback temp using forecasted T_out and v4 safety buffer
        fc_tout = [float(Tout[k]) + forecast_err_c for k in range(a, b)]
        tp = predict_setback_end(t0, fc_tout, tau, FLOOR_C, forecast_buffer_c=forecast_buf_c)
        r = max(a, b - lead_hours(tp, comfort, rate, TOL_C))
        if triggered is not None and b < n and triggered[b]:
            r = b
        target = S0[b] if b < n and np.isfinite(S0[b]) else S0[b - 1]
        t = t0
        for k in range(a, r):
            t = min(setback_step(t, Tout[k], tau, FLOOR_C), S0[k])
            T1[k], mode[k] = t, 1
        for k in range(r, b):
            if t > target + 1e-9:
                t = min(setback_step(t, Tout[k], tau, FLOOR_C), S0[k])
                T1[k], mode[k] = t, 1
                continue
            t = recovery_step(t, rate, target)
            T1[k], mode[k] = t, 2
        k = b
        while k < n and ok[k] and not e[k] and t < S0[k] - 1e-9:
            t = recovery_step(t, rate, S0[k])
            T1[k], mode[k] = t, 2
            if t >= S0[k] - 1e-9:
                break
            k += 1
    return T1, mode


# planner -> (acol, timeout_mode, adaptive, forecast_err_c, forecast_buf_c)
# timeout_mode: 'none', 'vt10_old', 'unified'
PLANNERS = {
    "C2_safeguard":                     ("C2_closure_blocks_arr", "none",     None,           0.0, 0.0),
    "C2+A_rule_90+VT10_sg":             ("arr_A_rule_90",         "vt10_old", None,           0.0, 0.0),
    "C2+A_rule_90+VT10_unified_sg":     ("arr_A_rule_90",         "unified",  None,           0.0, 0.0),
    "v4_combined_exact_wx":             ("arr_A_rule_90",         "unified",  "wilson_bidir", 0.0, 2.0),
    "v4_combined_wx_plus2C_err":        ("arr_A_rule_90",         "unified",  "wilson_bidir", 2.0, 2.0),
    "v4_no_buf_wx_plus2C_err":          ("arr_A_rule_90",         "unified",  "wilson_bidir", 2.0, 0.0),
}

rows, k_changes = [], []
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

    plan_a = day_plans(rp, "arr_A_rule_90")
    _, sb_day_a = hourly_empty(dates, hours, plan_a)
    has_plan = ci >= 0
    is_heat = has_plan & ~sb_day_a
    arr_slots = take(plan_a.arr.to_numpy(float), ci, np.nan)

    m_vt10, _, _ = timeout_hours(room, "VT10", dates, hours, is_heat, any_known, any_on, occ15, occ15_known, 1, 17, None)
    m_uni_fix, _, _ = timeout_hours_unified(room, "uni_fixed", dates, hours, has_plan, is_heat, arr_slots,
                                            any_known, any_on, occ15, occ15_known, 1, 17, None)
    m_uni_bidir, _, chg_b = timeout_hours_unified(room, "v4_bidir", dates, hours, has_plan, is_heat, arr_slots,
                                                  any_known, any_on, occ15, occ15_known, 1, 17, "wilson_bidir")
    k_changes.extend(chg_b)

    for pname, (acol, tmode, ad, ferr, fbuf) in PLANNERS.items():
        plan = day_plans(rp, acol)
        empty, sb_day = hourly_empty(dates, hours, plan)
        empty, trig = apply_safeguard(empty, dates, occ15)
        if tmode != "none":
            extra_m = m_vt10 if tmode == "vt10_old" else (m_uni_fix if ad is None else m_uni_bidir)
            t_eff = extra_m & ~empty
            t_eff, trig2 = apply_safeguard(t_eff, dates, occ15)
            empty = empty | t_eff
            trig = trig | trig2
        for case in CASES:
            tau_s = pr.tau_opt_h if case == "optimistic" else pr.tau_cons_h
            tau_l = pr.tau_pess_h if case == "pessimistic" else tau_s
            T1, mode = simulate_v4(S0, Tout, empty, tau_s, tau_l, pr.comfort_c, pr.rate_c_per_h, trig, ferr, fbuf)
            gap1 = np.where(meas, T1 - Tout, 0.0)
            occ = occ15 & meas
            extra = occ & (T1 < thr) & ~(S0 < thr)
            res = {
                "planner": pname, "tau_case": case, "room_id": room, "family": pr.family,
                "measured_hours": int(meas.sum()), "gap_s0": gap0.sum(), "gap_s1": gap1.sum(),
                "occupied_hours": int(occ.sum()), "occ_on_setback_h": int(extra.sum()),
                "extra_degree_h_below": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum()),
            }
            for c in ["weekday", "weekend", "closure"]:
                res[f"gap_s0_{c}"], res[f"gap_s1_{c}"] = gap0[cls == c].sum(), gap1[cls == c].sum()
            rows.append(res)

R = pd.DataFrame(rows)

# ---------------------------------------------------------------- GUARD G1 vs s19b
r19 = pd.read_csv(DIR19 / "s19b_room_results.csv")
g1_names = ["C2_safeguard", "C2+A_rule_90+VT10_sg"]
c1 = R[R.planner.isin(g1_names)].merge(r19[r19.planner.isin(g1_names)], on=["planner", "tau_case", "room_id"],
                                       suffixes=("", "_s19b"), how="outer", indicator=True)
u1 = int((c1._merge != "both").sum())
dg1 = float((c1.gap_s1 - c1.gap_s1_s19b).abs().max())
dc1 = int((c1.occ_on_setback_h - c1.occ_on_setback_h_s19b).abs().max())
print(f"GUARD G1 vs s19b ({len(c1)} rows): unmatched {u1}, max |gap_s1| {dg1:.2e}, max |cold_h| {dc1}")
if u1 or dg1 > 1e-6 or dc1 > 0:
    raise SystemExit("STOP (G1): does not reproduce s19b. Nothing written.")

# ---------------------------------------------------------------- GUARD G2 vs s20b (proves timeout_hours_unified == s20b)
r20 = pd.read_csv(DIR20 / "s20b_room_results.csv")
g2_name = "C2+A_rule_90+VT10_unified_sg"
c2 = R[R.planner == g2_name].merge(r20[r20.planner == g2_name], on=["planner", "tau_case", "room_id"],
                                   suffixes=("", "_s20b"), how="outer", indicator=True)
u2 = int((c2._merge != "both").sum())
dg2 = float((c2.gap_s1 - c2.gap_s1_s20b).abs().max())
dc2 = int((c2.occ_on_setback_h - c2.occ_on_setback_h_s20b).abs().max())
print(f"GUARD G2 vs s20b unified ({len(c2)} rows): unmatched {u2}, max |gap_s1| {dg2:.2e}, max |cold_h| {dc2}")
if u2 or dg2 > 1e-6 or dc2 > 0:
    raise SystemExit("STOP (G2): timeout_hours_unified does not reproduce s20b. Nothing written.")
print("GUARDS G1 & G2 passed!\n")

R = R.merge(flags, on="room_id", how="left")
R["flag_always_occupied"] = R.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
R["room_group"] = R.room_id.map(GROUP).fillna("no_light_check")
R.to_csv(DIR / "s22_v4_room_results.csv", index=False)
pd.DataFrame(k_changes).to_csv(DIR / "s22_v4_k_changes.csv", index=False)


def pool(df, label):
    g = df.groupby(["planner", "tau_case"], sort=False).agg(
        rooms=("room_id", lambda s: int((df.loc[s.index, "measured_hours"] > 0).sum())),
        gap_s0=("gap_s0", "sum"), gap_s1=("gap_s1", "sum"),
        gap_s0_wk=("gap_s0_weekday", "sum"), gap_s1_wk=("gap_s1_weekday", "sum"),
        gap_s0_we=("gap_s0_weekend", "sum"), gap_s1_we=("gap_s1_weekend", "sum"),
        gap_s0_cl=("gap_s0_closure", "sum"), gap_s1_cl=("gap_s1_closure", "sum"),
        occupied_hours=("occupied_hours", "sum"),
        occ_on_setback_h=("occ_on_setback_h", "sum"),
        extra_deg_h=("extra_degree_h_below", "sum"),
    ).reset_index()
    g.insert(0, "group", label)
    g["saving_pct"] = 100 * (1 - g.gap_s1 / g.gap_s0)
    g["saving_weekday_pct"] = 100 * (1 - g.gap_s1_wk / g.gap_s0_wk)
    g["saving_weekend_pct"] = 100 * (1 - g.gap_s1_we / g.gap_s0_we)
    g["saving_closure_pct"] = 100 * (1 - g.gap_s1_cl / g.gap_s0_cl)
    g["cold_share_pct"] = 100 * g.occ_on_setback_h / g.occupied_hours
    return g


S = pd.concat([
    pool(R[~R.flag_always_occupied], "main_unflagged"),
    pool(R[(~R.flag_always_occupied) & (R.room_group == "confirmed")], "main_confirmed"),
    pool(R[R.flag_always_occupied], "flagged_apart"),
], ignore_index=True)
S.round(3).to_csv(DIR / "s22_v4_summary_split.csv", index=False)

# Print clean main table
M = S[S.group == "main_unflagged"]
piv = M.pivot(index="planner", columns="tau_case", values="saving_pct")
cen = M[M.tau_case == "central"].set_index("planner")
order = list(PLANNERS.keys())
tbl = pd.DataFrame({
    "opt_%": piv.loc[order, "optimistic"],
    "central_%": piv.loc[order, "central"],
    "pess_%": piv.loc[order, "pessimistic"],
    "cold_h": cen.loc[order, "occ_on_setback_h"],
    "cold_share_%": cen.loc[order, "cold_share_pct"],
    "deg_h": cen.loc[order, "extra_deg_h"],
})
tbl["d_vs_v3_pp"] = tbl["central_%"] - tbl.loc["C2+A_rule_90+VT10_sg", "central_%"]
tbl["d_cold_vs_v3"] = tbl["cold_h"] - tbl.loc["C2+A_rule_90+VT10_sg", "cold_h"]
print("=== COMBINED v4 MODEL (72 main rooms, 2025-26, 16 C floor, POST-HOC / EXPLORATORY) ===")
print(tbl.round(2).to_string())

# Quick e01 MWh scale using e01's weather-dependent 7-building heat base if present
e01_b = OUT / "e01/e01_buildings.csv"
if e01_b.exists():
    eb = pd.read_csv(e01_b)
    if "heat_weather_kwh" in eb.columns:
        base_mwh = eb["heat_weather_kwh"].sum() / 1000.0
        v4_c = tbl.loc["v4_combined_exact_wx", "central_%"]
        v4_o = tbl.loc["v4_combined_exact_wx", "opt_%"]
        v4_p = tbl.loc["v4_combined_exact_wx", "pess_%"]
        print(f"\n7-building e01 weather-heat base = {base_mwh:.1f} MWh -> v4 combined saves "
              f"{base_mwh * v4_c / 100:.1f} MWh central (range {base_mwh * v4_p / 100:.1f} - {base_mwh * v4_o / 100:.1f} MWh)")

C = pd.DataFrame(k_changes)
if len(C):
    C = C[~C.room_id.isin(set(flags.loc[flags.flag_always_occupied, "room_id"]))]
    up = int((C.k_to > C.k_from).sum())
    dn = int((C.k_to < C.k_from).sum())
    print(f"v4 wilson_bidir k changes (72 main rooms): {up} raises, {dn} lowers across {C.room_id.nunique()} rooms")

sys.stdout.flush()
os._exit(0)

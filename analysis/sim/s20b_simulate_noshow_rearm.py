"""Step s20b (2026-11-30, user approval): EXPLORATORY / POST-HOC hourly simulation on winter 2025-26
of the s20a no-show timeout (NS10) and re-armed safeguard (rearm_VT) rules, plus the unified 17:00 rule.
Design: analysis/sim/DESIGN-noshow-rearm.md.

Status: POST-HOC / EXPLORATORY (winter 2025-26 was already seen in s09-s19b; settings NS10 and rearm_VT
were selected strictly on 2024-25 in s20a, with zero 2025-26 outcome scoring, and need winter 2026-27
for a clean out-of-sample test).

Planners (all with presence safeguard _sg, 16 C floor, 3 tau cases):
  Check rows (GUARD G1 vs s19b_room_results.csv - must match with 0 difference):
    C2_safeguard                         current rule reference (2.70 % / 773 h)
    C2+A_rule_90+VT10_sg                 s19b main method (2.92 % / 481 h)
  Four new exploratory variants (all built on C2 + A_rule_90 + VT10_sg):
    1. C2+A_rule_90+VT10+NS10_sg         + no-show timeout NS10 (17:00, k=2 on no-show heat days)
    2. C2+A_rule_90+VT10+rearm_VT_sg     + re-armed safeguard rearm_VT (17:00, k=1 on triggered setback days)
    3. C2+A_rule_90+VT10+NS10+rearm_VT_sg  both s20a stability-selected winners combined
    4. C2+A_rule_90+VT10_unified_sg      single unified rule: after 17:00, k=1 known-empty hour on ANY
                                         currently heated room (used heat day, no-show heat day, or
                                         safeguard-triggered setback day) sets back until midnight

Method, plant, constants, tau cases and scores: identical to s19b_simulate_timeout.py (= s09 v2).
Outputs (analysis/sim/out/s20/):
    s20b_room_results.csv, s20b_summary_split.csv
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from plant import lead_hours, recovery_step, setback_step  # noqa: E402
from timeout_rule import timeout_hours  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
DIR19 = OUT / "s19"
DIR = OUT / "s20"
DIR.mkdir(exist_ok=True)

FLOOR_C = 16.0
TOL_C = 0.5
MIN_EMPTY_H = 2
LONG_H = 24
CASES = ["optimistic", "central", "pessimistic"]

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
s0 = duckdb.sql(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
s0["local_date"] = pd.to_datetime(s0.local_date)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)
P18 = pd.read_csv(OUT / "s18" / "s18_test_predictions.csv", parse_dates=["local_date"])
pred = pred.merge(P18[["room_id", "local_date", "A_rule_90"]], on=["room_id", "local_date"], how="left")
if pred.duplicated(["room_id", "local_date"]).any():
    raise SystemExit("STOP: duplicate room-days")
GROUP = P18.drop_duplicates("room_id").set_index("room_id").room_group
pred["arr_A_rule_90"] = pred.A_rule_90.where(pred.A_rule_90.notna(), pred.C2_closure_blocks_arr)

CH19 = pd.read_csv(DIR19 / "s19a_choice.csv").set_index("setting")
K10, H10 = int(CH19.loc["VT10", "k"]), int(CH19.loc["VT10", "H0"])
CH20_NS = pd.read_csv(DIR / "s20a_noshow_choice.csv").set_index("setting")
H_NS10, K_NS10 = int(CH20_NS.loc["NS10", "param"]), int(CH20_NS.loc["NS10", "k_ns"])
print(f"s20b settings from 2024-25 tuning: VT10=(k={K10}, H0={H10}), NS10=(fixed H={H_NS10}, k={K_NS10}), rearm_VT=(k={K10}, H0={H10})")

# ---------------------------------------------------------------- copied verbatim from s19b_simulate_timeout.py (= s09 v2)
def day_plans(rp, ucol, acol):
    p3 = rp["P3_rolling_8wk_arr"]
    unknown = rp[ucol].isna()
    arr = rp[acol].where(rp[acol].notna(), p3).where(~unknown, p3)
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
    setback_day = has & ~used
    early = has & used & np.isfinite(arr) & (hours < np.floor(np.where(np.isfinite(arr), arr, -1)))
    return setback_day | early, setback_day


def apply_safeguard(empty, dates, occ):
    day = pd.factorize(dates)[0]
    hit = empty & occ
    after = pd.Series(hit).groupby(day).cummax().to_numpy(bool)
    before = pd.Series(after).groupby(day).shift(fill_value=False).to_numpy(bool)
    return empty & ~after, after & ~before


def simulate(S0, Tout, empty, tau_short, tau_long, comfort, rate, triggered=None):
    n = len(S0)
    T1 = S0.copy()
    mode = np.zeros(n, dtype=np.int8)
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
        b = h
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
        for k in range(a, b):
            tp = setback_step(tp, Tout[k], tau, FLOOR_C)
        r = max(a, b - lead_hours(tp, comfort, rate, TOL_C))
        if triggered is not None and b < n and triggered[b]:
            r = b
            info["windows_ended_by_presence"] += 1
        target = S0[b] if b < n and np.isfinite(S0[b]) else S0[b - 1]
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
        while k < n and ok[k] and not e[k] and t < S0[k] - 1e-9:
            t = recovery_step(t, rate, S0[k])
            T1[k], mode[k] = t, 2
            if t >= S0[k] - 1e-9:
                break
            k += 1
    return T1, mode, info
# ---------------------------------------------------------------- end of copied s19b plant


def noshow_hours(dates, hours, heat, arr_hour_per_slot, any_known, any_on, stay_on, h_cut, k_ns):
    """No-show timeout on planned heat days (exact s20a rule): fires at end of position i if
    no 15-min stay at or after 05:00 yet today, last k_ns hours known empty (occ_any False),
    and next hour >= max(h_cut, floor(arr)+1)."""
    mask = np.zeros(len(dates), dtype=bool)
    day = pd.factorize(dates)[0]
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(dates)]
    fired_days = 0
    for s, e in zip(starts, ends):
        if not heat[s]:
            continue
        lh = hours[s:e]
        ak = any_known[s:e]
        ao = any_on[s:e]
        so = stay_on[s:e]
        n = len(lh)
        seen5 = np.cumsum(so & (lh >= 5)) > 0
        run = np.zeros(n, int)
        for i in range(n):
            if ak[i] and not ao[i]:
                run[i] = (run[i - 1] if i else 0) + 1
        av = arr_hour_per_slot[s]
        cutoff = max(h_cut, int(np.floor(av)) + 1) if np.isfinite(av) else h_cut
        ok = (~seen5[:-1]) & (run[:-1] >= k_ns) & (lh[1:] >= cutoff)
        if ok.any():
            f = int(np.argmax(ok)) + 1
            mask[s + f:e] = True
            fired_days += 1
    return mask, fired_days


# planner -> (acol, use_vt, ns_params (h,k) or None, use_rearm_vt)
PLANNERS = {
    "C2_safeguard":                        ("C2_closure_blocks_arr", False, None,             False),
    "C2+A_rule_90+VT10_sg":                ("arr_A_rule_90",         True,  None,             False),
    "C2+A_rule_90+VT10+NS10_sg":           ("arr_A_rule_90",         True,  (H_NS10, K_NS10), False),
    "C2+A_rule_90+VT10+rearm_VT_sg":       ("arr_A_rule_90",         True,  None,             True),
    "C2+A_rule_90+VT10+NS10+rearm_VT_sg":  ("arr_A_rule_90",         True,  (H_NS10, K_NS10), True),
    "C2+A_rule_90+VT10_unified_sg":        ("arr_A_rule_90",         True,  (H10, K10),       True),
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

    # Precompute C2+A_rule_90 heat/setback masks once per room
    plan_a = day_plans(rp, "C2_closure_blocks_used", "arr_A_rule_90")
    _, sb_day_a = hourly_empty(dates, hours, plan_a)
    heat_a = (ci >= 0) & ~sb_day_a
    arr_slots = take(plan_a.arr.to_numpy(float), ci, np.nan)

    vt10_mask, _, _ = timeout_hours(room, "VT10", dates, hours, heat_a, any_known, any_on, occ15, occ15_known, K10, H10, None)
    # rearm_VT: same VT10 timeout applied on setback days (fires only after a 15-min stay triggers the safeguard)
    rearm_mask, _, _ = timeout_hours(room, "rearm_VT", dates, hours, sb_day_a, any_known, any_on, occ15, occ15_known, K10, H10, None)
    ns10_mask, _ = noshow_hours(dates, hours, heat_a, arr_slots, any_known, any_on, occ15, H_NS10, K_NS10)
    ns17k1_mask, _ = noshow_hours(dates, hours, heat_a, arr_slots, any_known, any_on, occ15, H10, K10)

    for planner, (acol, use_vt, ns_cfg, use_rearm) in PLANNERS.items():
        plan = day_plans(rp, "C2_closure_blocks_used", acol)
        empty, sb_day = hourly_empty(dates, hours, plan)
        empty, trig = apply_safeguard(empty, dates, occ15)

        extra_mask = np.zeros(len(empty), dtype=bool)
        if use_vt:
            extra_mask |= vt10_mask
        if ns_cfg is not None:
            extra_mask |= (ns10_mask if ns_cfg == (H_NS10, K_NS10) else ns17k1_mask)
        if use_rearm:
            extra_mask |= rearm_mask

        if use_vt or ns_cfg is not None or use_rearm:
            t_eff = extra_mask & ~empty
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
            res = {
                "planner": planner, "tau_case": case, "room_id": room, "family": pr.family,
                "measured_hours": int(meas.sum()), "gap_s0": gap0.sum(), "gap_s1": gap1.sum(),
                "setback_hours": int(((mode == 1) & meas).sum()),
                "occupied_hours": int(occ.sum()),
                "occ_on_setback_h": int(extra.sum()),
                "occ_on_setback_plan_miss_h": int((extra & sb_day & ~rearm_mask).sum()) if use_rearm else int((extra & sb_day).sum()),
                "occ_on_setback_rearm_h": int((extra & sb_day & rearm_mask).sum()) if use_rearm else 0,
                "occ_on_setback_timeout_h": int((extra & ~sb_day & extra_mask).sum()),
                "occ_on_setback_late_h": int((extra & ~sb_day & ~extra_mask).sum()),
                "occ_on_setback_days": int(pd.Series(dates[extra]).nunique()),
                "extra_degree_h_below": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum()),
            }
            res.update(info)
            for c in ["weekday", "weekend", "closure"]:
                res[f"gap_s0_{c}"], res[f"gap_s1_{c}"] = gap0[cls == c].sum(), gap1[cls == c].sum()
            rows.append(res)

R = pd.DataFrame(rows)

# ---------------------------------------------------------------- GUARD G1: exact match vs s19b_room_results.csv
ref = pd.read_csv(DIR19 / "s19b_room_results.csv")
chk_names = ["C2_safeguard", "C2+A_rule_90+VT10_sg"]
chk = R[R.planner.isin(chk_names)].merge(
    ref[ref.planner.isin(chk_names)],
    on=["planner", "tau_case", "room_id"],
    suffixes=("", "_s19b"),
    how="outer",
    indicator=True,
)
unmatched = int((chk._merge != "both").sum())
d_gap = float((chk.gap_s1 - chk.gap_s1_s19b).abs().max())
d_occ = int((chk.occ_on_setback_h - chk.occ_on_setback_h_s19b).abs().max())
print(f"\nCHECK G1 vs s19b_room_results ({', '.join(chk_names)}): rows {len(chk)}, unmatched {unmatched}, "
      f"max |gap_s1 diff| = {d_gap:.2e}, max |cold-hours diff| = {d_occ}")
if unmatched or d_gap > 1e-6 or d_occ > 0:
    raise SystemExit("STOP (G1): does not reproduce s19b exactly. Nothing written.")
print("CHECK G1 passed\n")

# ---------------------------------------------------------------- Pool by room group (exact s19b pooling)
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
R = R.merge(flags, on="room_id", how="left")
R["flag_always_occupied"] = R.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
R["room_group"] = R.room_id.map(GROUP).fillna("no_light_check")

R.to_csv(DIR / "s20b_room_results.csv", index=False)


def pool(df, label):
    g = df.groupby(["planner", "tau_case"], sort=False).agg(
        rooms=("room_id", lambda s: int((df.loc[s.index, "measured_hours"] > 0).sum())),
        gap_s0=("gap_s0", "sum"), gap_s1=("gap_s1", "sum"),
        gap_s0_wk=("gap_s0_weekday", "sum"), gap_s1_wk=("gap_s1_weekday", "sum"),
        gap_s0_we=("gap_s0_weekend", "sum"), gap_s1_we=("gap_s1_weekend", "sum"),
        gap_s0_cl=("gap_s0_closure", "sum"), gap_s1_cl=("gap_s1_closure", "sum"),
        occupied_hours=("occupied_hours", "sum"),
        occ_on_setback_h=("occ_on_setback_h", "sum"),
        plan_miss_h=("occ_on_setback_plan_miss_h", "sum"),
        rearm_h=("occ_on_setback_rearm_h", "sum"),
        timeout_h=("occ_on_setback_timeout_h", "sum"),
        late_h=("occ_on_setback_late_h", "sum"),
        extra_deg_h=("extra_degree_h_below", "sum"),
        windows_ended=("windows_ended_by_presence", "sum"),
    ).reset_index()
    g.insert(0, "group", label)
    g["saving_pct"] = 100 * (1 - g.gap_s1 / g.gap_s0)
    g["saving_weekday_pct"] = 100 * (1 - g.gap_s1_wk / g.gap_s0_wk)
    g["saving_weekend_pct"] = 100 * (1 - g.gap_s1_we / g.gap_s0_we)
    g["saving_closure_pct"] = 100 * (1 - g.gap_s1_cl / g.gap_s0_cl)
    g["cold_share_pct"] = 100 * g.occ_on_setback_h / g.occupied_hours
    return g[["group", "planner", "tau_case", "rooms", "saving_pct", "saving_weekday_pct",
              "saving_weekend_pct", "saving_closure_pct", "occupied_hours", "occ_on_setback_h",
              "plan_miss_h", "rearm_h", "timeout_h", "late_h", "cold_share_pct", "extra_deg_h", "windows_ended"]]


S = pd.concat([
    pool(R[~R.flag_always_occupied], "main_unflagged"),
    pool(R[(~R.flag_always_occupied) & (R.room_group == "confirmed")], "main_confirmed"),
    pool(R[(~R.flag_always_occupied) & (R.room_group == "unconfirmed")], "main_unconfirmed"),
    pool(R[R.flag_always_occupied], "flagged_apart"),
], ignore_index=True)
S.round(3).to_csv(DIR / "s20b_summary_split.csv", index=False)

# Print clean comparison for main_unflagged (central + opt/pess range)
M = S[S.group == "main_unflagged"]
piv = M.pivot(index="planner", columns="tau_case", values="saving_pct")
cen = M[M.tau_case == "central"].set_index("planner")
order = list(PLANNERS.keys())
tbl = pd.DataFrame({
    "saving_opt": piv.loc[order, "optimistic"],
    "saving_central": piv.loc[order, "central"],
    "saving_pess": piv.loc[order, "pessimistic"],
    "wk_pct": cen.loc[order, "saving_weekday_pct"],
    "we_pct": cen.loc[order, "saving_weekend_pct"],
    "cl_pct": cen.loc[order, "saving_closure_pct"],
    "cold_h": cen.loc[order, "occ_on_setback_h"],
    "plan_miss": cen.loc[order, "plan_miss_h"],
    "rearm": cen.loc[order, "rearm_h"],
    "timeout": cen.loc[order, "timeout_h"],
    "late": cen.loc[order, "late_h"],
    "deg_h": cen.loc[order, "extra_deg_h"],
})
ref_s = tbl.loc["C2+A_rule_90+VT10_sg", "saving_central"]
ref_c = tbl.loc["C2+A_rule_90+VT10_sg", "cold_h"]
tbl["d_vs_VT10_pp"] = tbl["saving_central"] - ref_s
tbl["d_cold_vs_VT10"] = tbl["cold_h"] - ref_c

print("=== MAIN 72 UNFLAGGED ROOMS (2025-26, POST-HOC / EXPLORATORY, 16 C floor, central tau) ===")
print(tbl.round(2).to_string())

print("\n=== CONFIRMED 52 ROOMS (central tau) ===")
MC = S[(S.group == "main_confirmed") & (S.tau_case == "central")].set_index("planner").loc[order]
print(MC[["saving_pct", "occ_on_setback_h", "plan_miss_h", "rearm_h", "timeout_h", "late_h", "extra_deg_h"]].round(2).to_string())

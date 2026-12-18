"""Step s12b (2026-11-24): hour-by-hour setback simulation of the s12 logistic plans -> saving % and comfort,
with exactly the s09 plant, plan-to-hours rules, safeguard and scores, so the numbers are directly comparable
with s09 / s09c (main reference: C2_safeguard on the 72 unflagged rooms, 2.70 % central, 773 extra cold hours).

Planners (day plans from analysis/sim/out/s12/s12_day_predictions.csv: heat / setback + arrival per room-day)
    LR_hist, LR_hist_t03, LR_cal, LR_cal_t03                    pre-registered (s12)
    LR_cal_closure_posthoc, LR_cal_closure_posthoc_t03          POST-HOC (added after the first s12 results)
    each WITHOUT and WITH the on-day presence safeguard (suffix _sg), as s09's C2_rule / C2_safeguard
    C2_rule, C2_safeguard, oracle are re-simulated here ONLY as a check (see Guard)

Method = s09 v2, unchanged
    The functions day_plans, take, hourly_empty, apply_safeguard and simulate are copied with unchanged logic
    (some comments shortened) from
    s09_rule_planner.py (s09 is a script, so it cannot be imported without re-running it; s09 itself is not
    touched). Constants FLOOR_C 16 °C, TOL_C 0.5, MIN_EMPTY_H 2, LONG_H 24 and the three tau cases are the same.
    Scores as s09 (decision D6: measured S0 hours only): saving % = 1 - sum(T_S1 - T_out) / sum(T_S0 - T_out);
    extra cold occupied hours (occ_15min, T_S1 < comfort - 0.5 while S0 was not), split plan_miss / late.

Guard (stops the run)
    The re-simulated C2_rule, C2_safeguard and oracle must reproduce s09_room_results.csv for every room and tau
    case (gap_s1 to 1e-6, occ_on_setback_h exactly). Then the copied code and inputs are proven identical to s09.
    Also: the s12 plans must cover exactly the s06 test room-days that s09 uses.

Pooling as s09c: main = 72 unflagged rooms, flagged apart (room_flags.csv; a reporting split, never a planner input).
Inputs (read only): out/s08_room_params.csv, out/s08_s0_hourly.parquet, out/s06_day_predictions.csv,
    out/s12/s12_day_predictions.csv, out/s09_room_results.csv, out/room_flags.csv
Outputs (new, out/s12/): s12b_room_results.csv (planner x tau_case x room), s12b_summary_split.csv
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
DIR = OUT / "s12"
FLOOR_C = 16.0
TOL_C = 0.5
MIN_EMPTY_H = 2
LONG_H = 24
CASES = ["optimistic", "central", "pessimistic"]
CHECK = {"C2_rule": ("C2_closure_blocks_used", "C2_closure_blocks_arr", False),
         "C2_safeguard": ("C2_closure_blocks_used", "C2_closure_blocks_arr", True),
         "oracle": ("oracle_used", "oracle_arr", False)}
PLANNERS = dict(CHECK)
for base, arr in [("LR_hist", "LR_hist_arr"), ("LR_cal", "LR_cal_arr"),
                  ("LR_cal_closure_posthoc", "LR_cal_closure_posthoc_arr")]:
    for suf in ["", "_t03"]:
        PLANNERS[f"{base}{suf}"] = (f"{base}{suf}_used", arr, False)
        PLANNERS[f"{base}{suf}_sg"] = (f"{base}{suf}_used", arr, True)

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
s0 = duckdb.sql(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
s0["local_date"] = pd.to_datetime(s0.local_date)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)
lr = pd.read_csv(DIR / "s12_day_predictions.csv", parse_dates=["local_date"])
lr_cols = [c for c in lr.columns if c.startswith("LR_") and (c.endswith("_used") or c.endswith("_arr"))
           and not c.endswith("_arr_source")]
# GUARD: the s12 plans cover exactly the s06 test room-days used by s09
k_pred = set(zip(pred.room_id, pred.local_date))
k_lr = set(zip(lr.room_id, lr.local_date))
print(f"s06 test room-days {len(k_pred):,}; s12 plan room-days {len(k_lr):,}; "
      f"only in s06 {len(k_pred - k_lr)}, only in s12 {len(k_lr - k_pred)}")
if k_pred != k_lr:
    raise SystemExit("STOP: the s12 plans do not cover exactly the s06 test room-days")
pred = pred.merge(lr[["room_id", "local_date"] + lr_cols], on=["room_id", "local_date"], how="left")
if pred.duplicated(["room_id", "local_date"]).any():
    raise SystemExit("STOP (A4): duplicate room-days")
print(f"S0 rows {len(s0):,}, rooms {s0.room_id.nunique()}; planners {len(PLANNERS)} x {len(CASES)} tau cases")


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
    for planner, (ucol, acol, sg) in PLANNERS.items():
        plan = day_plans(rp, ucol, acol)
        empty, sb_day = hourly_empty(dates, hours, plan)
        trig = None
        if sg:
            empty, trig = apply_safeguard(empty, dates, occ15)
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
                   "occ_on_setback_late_h": int((extra & ~sb_day).sum()),
                   "occ_on_setback_days": int(pd.Series(dates[extra]).nunique()),
                   "extra_degree_h_below": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum())}
            res.update(info)
            for c in ["weekday", "weekend", "closure"]:
                res[f"gap_s0_{c}"], res[f"gap_s1_{c}"] = gap0[cls == c].sum(), gap1[cls == c].sum()
            rows.append(res)
R = pd.DataFrame(rows)

# ---------------------------------------------------------------- GUARD: reproduce s09 for the check planners
ref = pd.read_csv(OUT / "s09_room_results.csv")
ref = ref[ref.planner.isin(list(CHECK))]
chk = R[R.planner.isin(list(CHECK))].merge(ref, on=["planner", "tau_case", "room_id"], suffixes=("", "_s09"),
                                            how="outer", indicator=True)
d_gap = (chk.gap_s1 - chk.gap_s1_s09).abs().max()
d_occ = (chk.occ_on_setback_h - chk.occ_on_setback_h_s09).abs().max()
unmatched = int((chk._merge != "both").sum())
print(f"\nCHECK vs s09_room_results (C2_rule, C2_safeguard, oracle; every room x tau case): rows {len(chk)}, "
      f"unmatched {unmatched}, max |gap_s1 diff| = {d_gap:.2e}, max |cold-hours diff| = {d_occ}")
if unmatched or d_gap > 1e-6 or d_occ > 0:
    raise SystemExit("STOP: s12b does not reproduce s09; the new numbers would not be comparable. Nothing written.")
print("CHECK passed: s12b's copied plant and inputs reproduce s09 exactly")

R["saving_pct"] = 100 * (1 - R.gap_s1 / R.gap_s0)
R.to_csv(DIR / "s12b_room_results.csv", index=False)

# ---------------------------------------------------------------- pooled, main / flagged apart (as s09c)
flags = pd.read_csv(OUT / "room_flags.csv")
R = R.merge(flags[["room_id", "flag_always_occupied"]], on="room_id", how="left")
R["flag_always_occupied"] = R.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
SUMS = ["measured_hours", "gap_s0", "gap_s1", "gap_s0_weekday", "gap_s1_weekday", "gap_s0_weekend", "gap_s1_weekend",
        "gap_s0_closure", "gap_s1_closure", "occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_late_h", "occ_on_setback_days", "extra_degree_h_below", "windows_ended_by_presence"]


def pool(df):
    s = df.groupby(["planner", "tau_case"], sort=False)[SUMS].sum()
    s.insert(0, "rooms_with_measured_hours",
             df[df.measured_hours > 0].groupby(["planner", "tau_case"], sort=False).room_id.nunique())
    s["saving_pct"] = 100 * (1 - s.gap_s1 / s.gap_s0)
    for c in ["weekday", "weekend", "closure"]:
        s[f"saving_{c}_pct"] = 100 * (1 - s[f"gap_s1_{c}"] / s[f"gap_s0_{c}"])
    s["occ_on_setback_share_pct"] = 100 * s.occ_on_setback_h / s.occupied_hours
    return s


S = pd.concat({"main_unflagged": pool(R[~R.flag_always_occupied]), "flagged_apart": pool(R[R.flag_always_occupied]),
               "all": pool(R)}, names=["group"]).reset_index()
S["posthoc"] = S.planner.str.contains("posthoc")
keep = ["group", "planner", "posthoc", "tau_case", "rooms_with_measured_hours", "saving_pct", "saving_weekday_pct",
        "saving_weekend_pct", "saving_closure_pct", "occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_late_h", "occ_on_setback_days", "occ_on_setback_share_pct", "extra_degree_h_below",
        "windows_ended_by_presence"]
S[keep].round(2).to_csv(DIR / "s12b_summary_split.csv", index=False)

show = ["planner", "saving_pct", "saving_closure_pct", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_late_h", "occ_on_setback_share_pct", "windows_ended_by_presence"]
for grp in ["main_unflagged", "flagged_apart"]:
    print(f"\n=== {grp}, central tau (posthoc = added after the first s12 results) ===")
    print(S[(S.group == grp) & (S.tau_case == "central")][show].round(2).to_string(index=False))
print("\n=== main_unflagged: saving % per tau case (optimistic / central / pessimistic) ===")
print(S[S.group == "main_unflagged"].pivot_table(index="planner", columns="tau_case", values="saving_pct", sort=False)
      [CASES].round(2).to_string())
print(f"\nwritten: {DIR / 's12b_room_results.csv'}, {DIR / 's12b_summary_split.csv'}")

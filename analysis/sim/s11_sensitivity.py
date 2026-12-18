"""Step s11 (2026-11-26, user decisions): how robust are the savings to the setback floor and the presence safeguard?
Design: analysis/sim/DESIGN-s11-sensitivity.md. Read-only.

Planners (user): the current rule  C2            = C2 days and arrival
                 the new method    C2+A_rule_90+VT10 = C2 days, rule arrival A_rule_90, vacancy timeout VT10 (s19a)
1. Floor variants: 15 / 16 (main) / 17 C, all-day safeguard, both planners, three tau cases (user).
2. Safeguard variants (fixed 2026-11-24): off / all-day (main) / no-night / hold, central tau, 16 C floor. For the new
   method the variant is used on the day plan's empty hours and then on the timeout hours added after it (user), in
   the same order as s19b.
     off       no safeguard (no re-heat after a return)
     all-day   a 15-min stay in a planned-empty hour ends the setback for the rest of the local day (s09)
     no-night  as all-day, but stays before 05:00 local do not trigger (s05b arrival rule)
     hold      the stay hour and the next 2 hours are heated, then the setback resumes; a stay inside the held hours
               extends it; warm-up starts at the first held hour; a resumed window < 2 h is not used (as every window)
GUARD G1: the 16 C rows reproduce s19b exactly (all-day = C2_safeguard, C2+A_rule_90+VT10_sg; off = C2_rule,
C2+A_rule_90+VT10), otherwise nothing is written.
Scores as s09 to s19b (comfort threshold comfort - 0.5 C unchanged). Groups: main 72 unflagged rooms; flagged apart.
Outputs (out/s11/): s11_room_results.csv, s11_summary.csv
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
OUT = Path("analysis/sim/out")
FLOOR_C = 16.0
TOL_C = 0.5
MIN_EMPTY_H = 2
LONG_H = 24
CASES = ["optimistic", "central", "pessimistic"]
STEP, DIR = "s11", OUT / "s11"
DIR.mkdir(exist_ok=True)
FLOORS = [15.0, 16.0, 17.0]
SG_VARIANTS = ["off", "all-day", "no-night", "hold"]
NIGHT_END_H = 5
HOLD_H = 2
# planner -> (used col, arrival col, timeout on)
PLANNERS = {"C2": ("C2_closure_blocks_used", "C2_closure_blocks_arr", False),
            "C2+A_rule_90+VT10": ("C2_closure_blocks_used", "arr_A_rule_90", True)}
LABEL = {"C2": "current rule", "C2+A_rule_90+VT10": "new method"}
# runs: (safeguard variant, floor, tau cases)
RUNS = [("all-day", f, CASES) for f in FLOORS] + [(v, 16.0, ["central"]) for v in SG_VARIANTS if v != "all-day"]
S19B = {("C2", "all-day"): "C2_safeguard", ("C2", "off"): "C2_rule",
        ("C2+A_rule_90+VT10", "all-day"): "C2+A_rule_90+VT10_sg", ("C2+A_rule_90+VT10", "off"): "C2+A_rule_90+VT10"}

prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
s0 = duckdb.sql(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
s0["local_date"] = pd.to_datetime(s0.local_date)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
pred["closure_block"] = pred.closure_block.astype("boolean").fillna(False).astype(bool)
P = pd.read_csv(OUT / "s18" / "s18_test_predictions.csv", parse_dates=["local_date"])
pred = pred.merge(P[["room_id", "local_date", "A_rule_90"]], on=["room_id", "local_date"], how="left")
if pred.duplicated(["room_id", "local_date"]).any():
    raise SystemExit("STOP: duplicate room-days")
pred["arr_A_rule_90"] = pred.A_rule_90.where(pred.A_rule_90.notna(), pred.C2_closure_blocks_arr)
CH = pd.read_csv(OUT / "s19" / "s19a_choice.csv").set_index("setting")
K10, H10 = int(CH.loc["VT10", "k"]), int(CH.loc["VT10", "H0"])
print(f"{STEP}: test room-days {len(pred):,}; S0 rows {len(s0):,}; VT10 k {K10} h / H0 {H10}; runs {RUNS}")


# ---------------------------------------------------------------- copied from s19b_simulate_timeout.py (= s09 v2); only change: floor parameter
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


def simulate(S0, Tout, empty, tau_short, tau_long, comfort, rate, triggered=None, floor=FLOOR_C):
    """Returns T_S1, mode per hour and edge-case counters (s09 v2). s11: the floor is a parameter (default 16 C)."""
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
            tp = setback_step(tp, Tout[k], tau, floor)
        r = max(a, b - lead_hours(tp, comfort, rate, TOL_C))
        if triggered is not None and b < n and triggered[b]:
            r = b                               # safeguard: unplanned arrival, warm-up starts only at detection
            info["windows_ended_by_presence"] += 1
        target = S0[b] if b < n and np.isfinite(S0[b]) else S0[b - 1]   # v2: today's temperature AT the arrival
        t = t0
        for k in range(a, r):
            t = min(setback_step(t, Tout[k], tau, floor), S0[k])
            T1[k], mode[k] = t, 1
        for k in range(r, b):
            if t > target + 1e-9:
                t = min(setback_step(t, Tout[k], tau, floor), S0[k])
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


def safeguard(variant, empty, dates, hours, hour_no, occ):
    """s11 safeguard variants -> (new empty mask, trigger hours where the warm-up starts at detection)."""
    if variant == "all-day":
        return apply_safeguard(empty, dates, occ)
    if variant == "no-night":
        return apply_safeguard(empty, dates, occ & (hours >= NIGHT_END_H))
    if variant == "hold":
        hit = empty & occ
        last = pd.Series(np.where(hit, hour_no, np.nan)).ffill().to_numpy()     # latest stay hour so far
        held = np.isfinite(last) & (hour_no - last <= HOLD_H) & empty
        prev = np.r_[False, held[:-1]] & (np.r_[-99, hour_no[:-1]] == hour_no - 1)
        return empty & ~held, held & ~prev
    raise ValueError(variant)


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
    hour_no = ((pd.to_datetime(g.hour_utc, utc=True) - pd.Timestamp("1970-01-01", tz="UTC"))
               // pd.Timedelta(hours=1)).to_numpy()
    rp = pred[pred.room_id == room].set_index("local_date")
    ci = rp.index.get_indexer(pd.DatetimeIndex(dates))
    gap0 = np.where(meas, S0 - Tout, 0.0)
    occ15 = g.occ_15min.fillna(False).to_numpy(bool)
    occ15_known = g.occ_15min.notna().to_numpy(bool)
    any_known = g.occ_any.notna().to_numpy(bool)
    any_on = g.occ_any.fillna(True).to_numpy(bool)
    tmask = None
    for planner, (ucol, acol, vt) in PLANNERS.items():
        plan = day_plans(rp, ucol, acol)
        base_empty, sb_day = hourly_empty(dates, hours, plan)
        t_mask = np.zeros(len(base_empty), dtype=bool)
        if vt:
            if tmask is None:                       # depends only on C2's heat days (same for both planners)
                heat = (ci >= 0) & ~sb_day
                tmask, _, _ = timeout_hours(room, "VT10", dates, hours, heat, any_known, any_on, occ15, occ15_known,
                                            K10, H10, None)
            t_mask = tmask
        for variant, floor, cases in RUNS:
            empty, trig = base_empty, None
            if variant != "off":
                empty, trig = safeguard(variant, empty, dates, hours, hour_no, occ15)
            if vt:                                  # timeout hours added after the plan's safeguard (s19b order)
                t_eff = t_mask & ~empty
                if variant != "off":
                    t_eff, trig2 = safeguard(variant, t_eff, dates, hours, hour_no, occ15)
                    trig = trig | trig2
                empty = empty | t_eff
            for case in cases:
                tau_s = pr.tau_opt_h if case == "optimistic" else pr.tau_cons_h
                tau_l = pr.tau_pess_h if case == "pessimistic" else tau_s
                T1, mode, info = simulate(S0, Tout, empty, tau_s, tau_l, pr.comfort_c, pr.rate_c_per_h, trig, floor)
                gap1 = np.where(meas, T1 - Tout, 0.0)
                occ = occ15 & meas
                extra = occ & (T1 < thr) & ~(S0 < thr)
                rows.append({"planner": planner, "label": LABEL[planner], "safeguard": variant, "floor_c": floor,
                             "tau_case": case, "room_id": room, "measured_hours": int(meas.sum()),
                             "gap_s0": gap0.sum(), "gap_s1": gap1.sum(),
                             "setback_hours": int(((mode == 1) & meas).sum()), "occupied_hours": int(occ.sum()),
                             "occ_on_setback_h": int(extra.sum()),
                             "occ_on_setback_plan_miss_h": int((extra & sb_day).sum()),
                             "occ_on_setback_timeout_h": int((extra & ~sb_day & t_mask).sum()),
                             "occ_on_setback_late_h": int((extra & ~sb_day & ~t_mask).sum()),
                             "extra_degree_h_below": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ]
                                                           .sum()),
                             "windows": info["windows"], "windows_ended_by_presence": info["windows_ended_by_presence"]})
R = pd.DataFrame(rows)

# ---------------------------------------------------------------- GUARD G1: the 16 C rows reproduce s19b
ref = pd.read_csv(OUT / "s19" / "s19b_room_results.csv")
mine = R[(R.floor_c == 16.0) & R.safeguard.isin(["all-day", "off"])].copy()
mine["s19b_planner"] = [S19B[(p, v)] for p, v in zip(mine.planner, mine.safeguard)]
chk = mine.merge(ref[ref.planner.isin(S19B.values())], left_on=["s19b_planner", "tau_case", "room_id"],
                 right_on=["planner", "tau_case", "room_id"], suffixes=("", "_s19b"), how="left", indicator=True)
d_gap = (chk.gap_s1 - chk.gap_s1_s19b).abs().max()
d_occ = (chk.occ_on_setback_h - chk.occ_on_setback_h_s19b).abs().max()
unmatched = int((chk._merge != "both").sum())
print(f"\nCHECK G1 vs s19b (16 C, all-day and off, both planners): rows {len(chk)}, unmatched {unmatched}, "
      f"max |gap_s1 diff| = {d_gap:.2e}, max |cold-hours diff| = {d_occ}")
if unmatched or d_gap > 1e-6 or d_occ > 0:
    raise SystemExit("STOP (G1): the 16 C rows do not reproduce s19b. Nothing written.")
print("CHECK G1 passed")

R["saving_pct"] = 100 * (1 - R.gap_s1 / R.gap_s0)
R.to_csv(DIR / f"{STEP}_room_results.csv", index=False)

# ---------------------------------------------------------------- pooled, main 72 unflagged / flagged apart (s09c)
flags = pd.read_csv(OUT / "room_flags.csv")
R = R.merge(flags[["room_id", "flag_always_occupied"]], on="room_id", how="left")
R["flag_always_occupied"] = R.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
KEYS = ["planner", "label", "safeguard", "floor_c", "tau_case"]
SUMS = ["gap_s0", "gap_s1", "occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_timeout_h", "occ_on_setback_late_h", "extra_degree_h_below", "windows_ended_by_presence"]


def pool(df):
    s = df.groupby(KEYS, sort=False)[SUMS].sum()
    s.insert(0, "rooms", df[df.measured_hours > 0].groupby(KEYS, sort=False).room_id.nunique())
    s["saving_pct"] = 100 * (1 - s.gap_s1 / s.gap_s0)
    return s.reset_index()


S = pd.concat({"main_unflagged": pool(R[~R.flag_always_occupied]), "flagged_apart": pool(R[R.flag_always_occupied])},
              names=["group"]).reset_index(level=0).reset_index(drop=True)
S.round(3).to_csv(DIR / f"{STEP}_summary.csv", index=False)
M = S[S.group == "main_unflagged"]
print(f"\nmain 72 unflagged rooms: {sorted(M.rooms.unique())} rooms with measured hours")

print("\n=== 1. floor variants, all-day safeguard: saving % opt / central / pess and extra cold hours (central) ===")
F = M[M.safeguard == "all-day"]
t1 = F.pivot_table(index=["floor_c", "label"], columns="tau_case", values="saving_pct", sort=False)[CASES]
t1["cold_h_central"] = F[F.tau_case == "central"].set_index(["floor_c", "label"]).occ_on_setback_h
print(t1.round(2).to_string())

print("\n=== 2. safeguard variants, 16 C, central tau ===")
V = M[(M.floor_c == 16.0) & (M.tau_case == "central")]
show = ["safeguard", "label", "saving_pct", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_timeout_h", "occ_on_setback_late_h", "extra_degree_h_below", "windows_ended_by_presence"]
print(V.set_index("safeguard").loc[SG_VARIANTS].reset_index()[show].round(2).to_string(index=False))

print("\n=== 3. does the new method stay ahead? new method minus current rule (central tau; floors also per tau) ===")
w = M.pivot_table(index=["safeguard", "floor_c", "tau_case"], columns="label",
                  values=["saving_pct", "occ_on_setback_h"], sort=False)
d = pd.DataFrame({"saving_pp": w[("saving_pct", "new method")] - w[("saving_pct", "current rule")],
                  "cold_h": w[("occ_on_setback_h", "new method")] - w[("occ_on_setback_h", "current rule")]})
d["cold_h_pct"] = 100 * d.cold_h / w[("occ_on_setback_h", "current rule")]
print(d.round(2).to_string())

print("\n=== flagged rooms apart (central tau) ===")
print(S[(S.group == "flagged_apart") & (S.tau_case == "central")][["safeguard", "floor_c", "label", "rooms",
      "saving_pct", "occ_on_setback_h"]].round(2).to_string(index=False))
print(f"\nwritten: {DIR / (STEP + '_room_results.csv')}, {DIR / (STEP + '_summary.csv')}")

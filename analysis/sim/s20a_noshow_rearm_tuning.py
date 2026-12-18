"""Step s20a (2026-11-30, user approval): quantify and tune (A) no-show timeout and (B) re-armed safeguard
on the 2024-25 heating season (data-only, zero 2025-26 outcome scoring).
Design: analysis/sim/DESIGN-noshow-rearm.md.

What it does
------------
1. Rebuilds causal C2 day plans and A_rule_90 arrival hours for 2024-08 .. 2026-03 from s05d_room_day_history.csv
   and the UT calendar (strictly past data only; new rooms with < 3 known same weekdays default to heat, as in
   study-guide/system-design-technical.md section 8).
   Guard G1: verifies on 2025-10-01 .. 2026-03-04 that the rebuilt rolling p_used_roll, C2_used (where >= 3 rolling
   weeks exist) and A_rule_90 match s06_day_predictions.csv and s18_test_predictions.csv with 0 differences.
   No 2025-26 occupancy outcomes are scored.
2. Part A - No-show timeout (NS) on 2024-10-01 .. 2025-03-31 C2-planned HEAT days:
   At the end of local hour h, fires (setting back h+1 .. 23) if:
     - no 15-min stay has happened yet at or after 05:00 local (through hour h),
     - h + 1 >= cutoff_h,
     - the last k_ns hours ending at h are all KNOWN and completely empty (occ_any == False).
   Grid: fixed clock H_ns in {11, 12, 13, 14, 15, 16} (cutoff = max(H_ns, floor(arr)+1) if arr known else H_ns)
         and relative arr + M for M in {2, 3, 4, 5, 6} (only when arr known), crossed with k_ns in {1, 2}.
   Choice on confirmed rooms (53): NS10 (<= 10 % late-arrival false-alarm rate) and NS05 (<= 5 %) across the whole
   2024-25 season AND both halves (H1 Oct-Dec 2024, H2 Jan-Mar 2025), maximizing hours_set_back per heat day.
3. Part B - Re-armed safeguard (SG_rearm) on 2024-10-01 .. 2025-03-31 C2-planned SETBACK days that had a 15-min stay:
   Compares all-day (baseline), rearm_VT (VT10: h+1 >= 17, k = 1), and rearm_any (any hour after trigger, k_sg = 1, 2, 3).
   Choice on confirmed rooms (53): SG10 (<= 10 % second-return rate) and SG05 (<= 5 %) across whole season, H1, H2,
   maximizing hours_recovered per triggered setback day.

Outputs (analysis/sim/out/s20/):
    s20a_noshow_grid.csv, s20a_noshow_choice.csv,
    s20a_rearm_grid.csv,  s20a_rearm_choice.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
DIR18 = OUT / "s18"
DIR19 = OUT / "s19"
DIR = OUT / "s20"
DIR.mkdir(exist_ok=True)

CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
TUNE_FROM, TUNE_TO = "2024-10-01", "2025-03-31"
HALVES = {"H1": ("2024-10-01", "2024-12-31"), "H2": ("2025-01-01", "2025-03-31")}
ROLL_N, ROLL_MIN = 8, 3
Q_ARR_RULE = 0.02
Q_ARR_C2 = 0.20

FIXED_H = [11, 12, 13, 14, 15, 16, 17, 18]
REL_M = [2, 3, 4, 5, 6]
K_NS_GRID = [1, 2]
K_SG_GRID = [1, 2, 3]
TARGETS_NS = {"NS10": 10.0, "NS05": 5.0}
TARGETS_SG = {"SG10": 10.0, "SG05": 5.0}

# ================================================================ 1. Causal C2 + A_rule_90 builder & Guard G1
d = pd.read_csv(
    OUT / "s05d_room_day_history.csv",
    usecols=["sensor", "local_date", "first_arrival_15min", "known_slots_after_5"],
    parse_dates=["local_date"],
)
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(smap, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0
d["has_stay"] = d.first_arrival_15min.notna()

r = d.groupby(["room_id", "local_date"]).agg(
    known=("known", "any"),
    used=("has_stay", "any"),
    arrival=("first_arrival_15min", "min"),
).reset_index()
r["used"] = r.used.astype(float).where(r.known)
r["weekday"] = r.local_date.dt.day_of_week
r["A"] = r.arrival.where(r.used == 1)

cal = pd.read_csv(CAL, usecols=["date", "is_weekend", "university_closed"], parse_dates=["date"]).sort_values("date")
block = cal.university_closed.to_numpy(copy=True)
wk = cal.is_weekend.to_numpy()
changed = True
while changed:
    changed = False
    for i in range(len(cal)):
        if wk[i] and not block[i]:
            if (i > 0 and block[i - 1]) or (i + 1 < len(cal) and block[i + 1]):
                block[i] = True
                changed = True
closure = pd.Series(block, index=cal.date.to_numpy())
r["closure_block"] = r.local_date.map(closure).fillna(False).astype(bool)

r = r.sort_values(["room_id", "weekday", "local_date"]).reset_index(drop=True)
g = r.groupby(["room_id", "weekday"])
r["p_used_roll"] = g["used"].transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).mean())
r["arr_roll_c2"] = g["arrival"].transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).quantile(Q_ARR_C2))
r["A_n"] = g["A"].transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=1).count())
r["A_rule_raw"] = g["A"].transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).quantile(Q_ARR_RULE))

# 28-day all-weekday fallback before the Monday (exact s18 v2 rule)
r["monday"] = r.local_date - pd.to_timedelta(r.weekday, unit="D")
parts = []
for room, s in r.groupby("room_id", sort=False):
    daily = s.set_index("local_date")["A"].sort_index()
    daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max() + pd.Timedelta(days=7)))
    r28 = daily.rolling("28D", closed="left").quantile(Q_ARR_RULE)
    parts.append(pd.DataFrame({"room_id": room, "monday": r28.index, "A_r28": r28.to_numpy()}))
r = r.merge(pd.concat(parts, ignore_index=True), on=["room_id", "monday"], how="left")
few = r.A_n.fillna(0) < ROLL_MIN
r["A_rule_90"] = r.A_rule_raw.where(~few, r.A_r28)

# Causal C2 for 2024-25 (no prior season P2 exists -> < 3 known same weekdays defaults to heat)
r["C2_heat"] = (r.p_used_roll.fillna(1.0) >= 0.5) & ~r.closure_block
r["arr_eff"] = r.A_rule_90.where(r.A_rule_90.notna(), r.arr_roll_c2)

# ---- Guard G1: verify against s06_day_predictions.csv and s18_test_predictions.csv (test inputs only; NO outcomes scored)
s06 = pd.read_csv(
    OUT / "s06_day_predictions.csv",
    usecols=["room_id", "local_date", "p_used_roll", "C2_closure_blocks_used"],
    parse_dates=["local_date"],
)
chk06 = s06.merge(r[["room_id", "local_date", "p_used_roll", "C2_heat"]], on=["room_id", "local_date"], how="left", suffixes=("_s06", ""))
has_roll = chk06.p_used_roll_s06.notna()
bad_p = int(((chk06.p_used_roll_s06[has_roll] - chk06.p_used_roll[has_roll]).abs() > 1e-9).sum())
bad_c2 = int((chk06.C2_closure_blocks_used[has_roll].astype(bool) != chk06.C2_heat[has_roll].astype(bool)).sum())

s18 = pd.read_csv(DIR18 / "s18_test_predictions.csv", usecols=["room_id", "local_date", "A_rule_90"], parse_dates=["local_date"])
chk18 = s18.merge(r[["room_id", "local_date", "A_rule_90"]], on=["room_id", "local_date"], how="left", suffixes=("_s18", ""))
has_a = chk18.A_rule_90_s18.notna()
bad_a = int(((chk18.A_rule_90_s18[has_a] - chk18.A_rule_90[has_a]).abs() > 1e-9).sum())
bad_a_na = int((chk18.A_rule_90_s18.isna() != chk18.A_rule_90.isna()).sum())

print(
    f"G1 vs s06 ({int(has_roll.sum()):,} test days with >=3 rolling wks): p_used_roll diff {bad_p}, C2_heat diff {bad_c2}\n"
    f"G1 vs s18 ({int(has_a.sum()):,} test days with A_rule_90): value diff {bad_a}, NA mismatch {bad_a_na}"
)
if bad_p or bad_c2 or bad_a or bad_a_na:
    raise SystemExit("STOP (G1): rebuilt C2 / A_rule_90 does not match s06 / s18 exactly")
print("G1 passed\n")

# ================================================================ 2. Load 2024-25 hourly occupancy + room groups
rooms = pd.read_csv(OUT / "s08_room_params.csv", usecols=["room_id", "family"])
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
light = pd.read_csv(DIR18 / "s18a_check_light_rooms.csv")[["room_id", "verdict"]]
G = rooms[["room_id"]].merge(flags, on="room_id", how="left").merge(light, on="room_id", how="left")
G["flag_always_occupied"] = G.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
G["room_group"] = np.select(
    [G.flag_always_occupied, G.verdict.isin(["lit", "too_few"]), G.verdict.notna()],
    ["flagged", "confirmed", "unconfirmed"],
    default="no_light_check",
)
print(f"room groups: {G.room_group.value_counts().to_dict()}")

H = pd.read_parquet(DIR19 / "s19a_hourly_occupancy.parquet")
H["local_date"] = pd.to_datetime(H.local_date)
H = H[H.local_date.between(TUNE_FROM, TUNE_TO)].sort_values(["room_id", "hour_utc"]).reset_index(drop=True)

# Keep only 2024-25 heating-season days with known occupancy (matching s06/s19a scope)
plan24 = r[r.local_date.between(TUNE_FROM, TUNE_TO) & r.known].merge(G[["room_id", "room_group"]], on="room_id")
dep24 = pd.read_csv(DIR18 / "s18a_departure_history.csv", parse_dates=["local_date"])
dep24 = dep24[dep24.local_date.between(TUNE_FROM, TUNE_TO)][["room_id", "local_date", "last_stay_h", "evening_known", "departure_h", "used_after_5"]]
plan24 = plan24.merge(dep24, on=["room_id", "local_date"], how="left")

print(
    f"2024-25 known room-days ({TUNE_FROM} .. {TUNE_TO}): {len(plan24):,} "
    f"(C2 heat: {int(plan24.C2_heat.sum()):,}, C2 setback: {int((~plan24.C2_heat).sum()):,})"
)

# Restrict hourly table to those room-days and index by (room_id, local_date)
H = H.merge(plan24[["room_id", "local_date", "C2_heat", "arr_eff", "room_group", "used", "last_stay_h", "departure_h"]],
            on=["room_id", "local_date"], how="inner")

# Build per-day arrays once so both Part A and Part B are fast and share exact occupancy logic
day_records = []
for (room, date), gday in H.groupby(["room_id", "local_date"], sort=False):
    lh = gday.local_hour.to_numpy(int)
    any_known = gday.occ_any.notna().to_numpy(bool)
    any_on = gday.occ_any.fillna(True).to_numpy(bool)
    stay_on = gday.occ_15min.fillna(False).to_numpy(bool)
    stay_known = gday.occ_15min.notna().to_numpy(bool)
    n = len(lh)
    run = np.zeros(n, int)
    for i in range(n):
        if any_known[i] and not any_on[i]:
            run[i] = (run[i - 1] if i else 0) + 1
    first = gday.iloc[0]
    day_records.append({
        "room_id": room,
        "local_date": date,
        "room_group": first.room_group,
        "C2_heat": bool(first.C2_heat),
        "arr_eff": float(first.arr_eff) if pd.notna(first.arr_eff) else np.nan,
        "used": bool(first.used == 1.0),
        "last_stay_h": float(first.last_stay_h) if pd.notna(first.last_stay_h) else np.nan,
        "departure_h": float(first.departure_h) if pd.notna(first.departure_h) else np.nan,
        "lh": lh,
        "run": run,
        "stay_on": stay_on,
        "stay_known": stay_known,
    })

# Helper to add H1 / H2 period labels
def add_halves(df):
    df = df.copy()
    df["half"] = pd.NA
    for name, (a, b) in HALVES.items():
        df.loc[df.local_date.between(a, b), "half"] = name
    return pd.concat([df.assign(period="all")] + [df[df.half == name].assign(period=name) for name in HALVES], ignore_index=True)


# ================================================================ 3. Part A: No-Show Timeout (C2 heat days)
heat_days = [rec for rec in day_records if rec["C2_heat"]]
hd_df = pd.DataFrame([{k: rec[k] for k in ["room_id", "local_date", "room_group", "arr_eff", "used"]} for rec in heat_days])
hd_df["arr_h"] = np.floor(hd_df.arr_eff)
hd_df["oracle_noshow_h"] = np.where(~hd_df.used, 24.0 - hd_df.arr_h.fillna(5.0), 0.0)

print("\n=== PART A SCALE: 2024-25 C2-planned HEAT days & no-show oracle headroom ===")
scale_a = hd_df.groupby("room_group").agg(
    heat_days=("room_id", "size"),
    unused_heat_days=("used", lambda s: int((~s).sum())),
    unused_share_pct=("used", lambda s: 100 * (~s).mean()),
    arr_known_pct=("arr_h", lambda s: 100 * s.notna().mean()),
    oracle_h_per_heat_day=("oracle_noshow_h", "mean"),
    oracle_h_per_unused_day=("oracle_noshow_h", lambda s: s[s > 0].mean() if (s > 0).any() else np.nan),
)
print(scale_a.round(2).to_string())

ns_settings = [("fixed", h, k) for h in FIXED_H for k in K_NS_GRID] + [("rel", m, k) for m in REL_M for k in K_NS_GRID]
ns_rows = []
for rec in heat_days:
    lh, run, stay_on, stay_known = rec["lh"], rec["run"], rec["stay_on"], rec["stay_known"]
    n = len(lh)
    seen_after_5 = np.cumsum(stay_on & (lh >= 5)) > 0
    arr_valid = np.isfinite(rec["arr_eff"])
    arr_h = int(np.floor(rec["arr_eff"])) if arr_valid else -1
    for fam, param, k_ns in ns_settings:
        if fam == "fixed":
            cutoff = max(param, arr_h + 1) if arr_valid else param
        else:
            if not arr_valid:
                ns_rows.append((rec["room_id"], rec["local_date"], rec["room_group"], rec["used"], fam, param, k_ns, False, np.nan, False, False, 0))
                continue
            cutoff = arr_h + param
        ok = (~seen_after_5[:-1]) & (run[:-1] >= k_ns) & (lh[1:] >= cutoff)
        if not ok.any():
            ns_rows.append((rec["room_id"], rec["local_date"], rec["room_group"], rec["used"], fam, param, k_ns, False, np.nan, False, False, 0))
            continue
        f = int(np.argmax(ok)) + 1
        ret_pos = np.flatnonzero(stay_on[f:])
        unk_pos = np.flatnonzero(~stay_known[f:])
        first_ret = ret_pos[0] if len(ret_pos) else np.inf
        first_unk = unk_pos[0] if len(unk_pos) else np.inf
        hrs = int(min(first_ret, first_unk, n - f))
        late_arr = bool(first_ret < first_unk)
        unk_after = bool(first_unk < first_ret)
        ns_rows.append((rec["room_id"], rec["local_date"], rec["room_group"], rec["used"], fam, param, k_ns, True, int(lh[f]), late_arr, unk_after, hrs))

NS = pd.DataFrame(
    ns_rows,
    columns=["room_id", "local_date", "room_group", "used", "mode", "param", "k_ns", "fired", "fire_hour", "late_arrival", "unknown_after", "hours_set_back"],
)


def summarise_ns(e):
    f = e[e.fired]
    fk = f[~f.unknown_after]
    un = e[~e.used]
    return pd.Series({
        "heat_days": len(e),
        "unused_heat_days": len(un),
        "fired_days": len(f),
        "fired_pct": 100 * e.fired.mean(),
        "unused_caught_pct": 100 * un.fired.mean() if len(un) else np.nan,
        "late_arrival_rate_pct": 100 * fk.late_arrival.mean() if len(fk) else np.nan,
        "fired_unknown_after": int(f.unknown_after.sum()),
        "hours_per_heat_day": e.hours_set_back.mean(),
        "fire_hour_median": f.fire_hour.median() if len(f) else np.nan,
    })


NS_P = (
    add_halves(NS)
    .groupby(["period", "room_group", "mode", "param", "k_ns"])
    .apply(summarise_ns, include_groups=False)
    .reset_index()
)
NS_P.round(2).to_csv(DIR / "s20a_noshow_grid.csv", index=False)

ns_conf_piv = NS_P[NS_P.room_group == "confirmed"].pivot_table(
    index=["mode", "param", "k_ns"],
    columns="period",
    values=["late_arrival_rate_pct", "hours_per_heat_day", "fired_pct", "unused_caught_pct", "fired_days"],
)
NS_C = pd.DataFrame({
    "fired_days": ns_conf_piv[("fired_days", "all")],
    "fired_pct": ns_conf_piv[("fired_pct", "all")],
    "unused_caught_pct": ns_conf_piv[("unused_caught_pct", "all")],
    "late_all": ns_conf_piv[("late_arrival_rate_pct", "all")],
    "late_H1": ns_conf_piv[("late_arrival_rate_pct", "H1")],
    "late_H2": ns_conf_piv[("late_arrival_rate_pct", "H2")],
    "hours_all": ns_conf_piv[("hours_per_heat_day", "all")],
    "hours_H1": ns_conf_piv[("hours_per_heat_day", "H1")],
    "hours_H2": ns_conf_piv[("hours_per_heat_day", "H2")],
}).reset_index()

print("\n=== PART A GRID (confirmed rooms, 2024-25 whole season + H1/H2 stability) ===")
print(NS_C.round(2).to_string(index=False))

ns_choices = []
for name, tgt in TARGETS_NS.items():
    elig = NS_C[(NS_C.late_all <= tgt) & (NS_C.late_H1 <= tgt) & (NS_C.late_H2 <= tgt) & (NS_C.fired_days >= 10)].copy()
    if len(elig):
        elig = elig.sort_values(["hours_all", "k_ns", "param"], ascending=[False, False, False])
        pick = elig.iloc[0].to_dict()
        pick["status"] = "eligible_all_and_halves"
    else:
        tmp = NS_C[NS_C.fired_days >= 10].copy()
        tmp["worst_half"] = tmp[["late_H1", "late_H2"]].max(axis=1)
        tmp = tmp.sort_values(["worst_half", "hours_all"], ascending=[True, False])
        pick = tmp.iloc[0].to_dict()
        pick["status"] = "target_not_reached_in_both_halves"
    pick["setting"] = name
    pick["target_pct"] = tgt
    ns_choices.append(pick)
NS_CH = pd.DataFrame(ns_choices)
NS_CH.round(2).to_csv(DIR / "s20a_noshow_choice.csv", index=False)
print("\n=== PART A CHOICES (confirmed rooms, 2024-25) ===")
print(NS_CH[["setting", "target_pct", "status", "mode", "param", "k_ns", "fired_pct", "unused_caught_pct", "late_all", "late_H1", "late_H2", "hours_all"]].round(2).to_string(index=False))


# ================================================================ 4. Part B: Re-Armed Safeguard (triggered C2 setback days)
sb_days = [rec for rec in day_records if not rec["C2_heat"]]
trig_days = [rec for rec in sb_days if rec["stay_on"].any()]

sb_df = pd.DataFrame([{k: rec[k] for k in ["room_id", "local_date", "room_group", "last_stay_h", "departure_h"]} for rec in sb_days])
sb_df["triggered"] = [bool(rec["stay_on"].any()) for rec in sb_days]
sb_df["oracle_rearm_h"] = np.where(sb_df.triggered & sb_df.departure_h.notna(), 23.0 - sb_df.departure_h, np.nan)

print("\n=== PART B SCALE: 2024-25 C2-planned SETBACK days & safeguard-trigger headroom ===")
scale_b = sb_df.groupby("room_group").agg(
    setback_days=("room_id", "size"),
    triggered_days=("triggered", "sum"),
    triggered_pct=("triggered", lambda s: 100 * s.mean()),
    oracle_h_per_trig_day=("oracle_rearm_h", "mean"),
    oracle_total_h=("oracle_rearm_h", "sum"),
)
# Also express as mean hours per ALL season known days in that group for fleet scale comparison
tot_days_grp = plan24.groupby("room_group").size().rename("all_known_days")
scale_b = scale_b.join(tot_days_grp)
scale_b["oracle_h_per_season_day"] = scale_b.oracle_total_h / scale_b.all_known_days
print(scale_b.round(2).to_string())

sg_variants = [("all_day", 0, 24), ("rearm_VT", 1, 17)] + [(f"rearm_any_k{k}", k, 0) for k in K_SG_GRID]
sg_rows = []
for rec in trig_days:
    lh, run, stay_on, stay_known = rec["lh"], rec["run"], rec["stay_on"], rec["stay_known"]
    n = len(lh)
    t0 = int(np.flatnonzero(stay_on)[0])  # first 15-min stay triggers all-day safeguard
    for vname, k_sg, h0_sg in sg_variants:
        if vname == "all_day":
            sg_rows.append((rec["room_id"], rec["local_date"], rec["room_group"], vname, k_sg, h0_sg, False, np.nan, False, False, 0))
            continue
        idx = np.arange(n - 1)
        ok = (idx >= t0) & (run[:-1] >= k_sg) & (lh[1:] >= h0_sg)
        if not ok.any():
            sg_rows.append((rec["room_id"], rec["local_date"], rec["room_group"], vname, k_sg, h0_sg, False, np.nan, False, False, 0))
            continue
        f = int(np.argmax(ok)) + 1
        ret_pos = np.flatnonzero(stay_on[f:])
        unk_pos = np.flatnonzero(~stay_known[f:])
        first_ret = ret_pos[0] if len(ret_pos) else np.inf
        first_unk = unk_pos[0] if len(unk_pos) else np.inf
        hrs = int(min(first_ret, first_unk, n - f))
        ret2 = bool(first_ret < first_unk)
        unk_after = bool(first_unk < first_ret)
        sg_rows.append((rec["room_id"], rec["local_date"], rec["room_group"], vname, k_sg, h0_sg, True, int(lh[f]), ret2, unk_after, hrs))

SG = pd.DataFrame(
    sg_rows,
    columns=["room_id", "local_date", "room_group", "variant", "k_sg", "h0_sg", "re_fired", "refire_hour", "second_return", "unknown_after", "hours_recovered"],
)


def summarise_sg(e):
    f = e[e.re_fired]
    fk = f[~f.unknown_after]
    return pd.Series({
        "triggered_days": len(e),
        "re_fired_days": len(f),
        "re_fired_pct": 100 * e.re_fired.mean(),
        "second_return_rate_pct": 100 * fk.second_return.mean() if len(fk) else np.nan,
        "fired_unknown_after": int(f.unknown_after.sum()),
        "hours_per_trig_day": e.hours_recovered.mean(),
        "total_hours_recovered": e.hours_recovered.sum(),
    })


SG_P = (
    add_halves(SG)
    .groupby(["period", "room_group", "variant", "k_sg", "h0_sg"])
    .apply(summarise_sg, include_groups=False)
    .reset_index()
)
SG_P.round(2).to_csv(DIR / "s20a_rearm_grid.csv", index=False)

sg_conf_piv = SG_P[SG_P.room_group == "confirmed"].pivot_table(
    index=["variant", "k_sg", "h0_sg"],
    columns="period",
    values=["second_return_rate_pct", "hours_per_trig_day", "re_fired_pct", "re_fired_days", "total_hours_recovered"],
)
SG_C = pd.DataFrame({
    "re_fired_days": sg_conf_piv[("re_fired_days", "all")],
    "re_fired_pct": sg_conf_piv[("re_fired_pct", "all")],
    "ret2_all": sg_conf_piv[("second_return_rate_pct", "all")],
    "ret2_H1": sg_conf_piv[("second_return_rate_pct", "H1")],
    "ret2_H2": sg_conf_piv[("second_return_rate_pct", "H2")],
    "hours_all": sg_conf_piv[("hours_per_trig_day", "all")],
    "hours_H1": sg_conf_piv[("hours_per_trig_day", "H1")],
    "hours_H2": sg_conf_piv[("hours_per_trig_day", "H2")],
    "total_h": sg_conf_piv[("total_hours_recovered", "all")],
}).reset_index()
conf_all_days = int(tot_days_grp.loc["confirmed"])
SG_C["hours_per_season_day"] = SG_C.total_h / conf_all_days

print("\n=== PART B GRID (confirmed rooms, 2024-25 whole season + H1/H2 stability) ===")
print(SG_C.round(2).to_string(index=False))

sg_choices = []
cand = SG_C[SG_C.variant != "all_day"].copy()
for name, tgt in TARGETS_SG.items():
    elig = cand[(cand.ret2_all <= tgt) & (cand.ret2_H1 <= tgt) & (cand.ret2_H2 <= tgt) & (cand.re_fired_days >= 10)].copy()
    if len(elig):
        elig = elig.sort_values(["hours_all", "k_sg", "h0_sg"], ascending=[False, False, False])
        pick = elig.iloc[0].to_dict()
        pick["status"] = "eligible_all_and_halves"
    else:
        tmp = cand[cand.re_fired_days >= 10].copy()
        tmp["worst_half"] = tmp[["ret2_H1", "ret2_H2"]].max(axis=1)
        tmp = tmp.sort_values(["worst_half", "hours_all"], ascending=[True, False])
        pick = tmp.iloc[0].to_dict()
        pick["status"] = "target_not_reached_in_both_halves"
    pick["setting"] = name
    pick["target_pct"] = tgt
    sg_choices.append(pick)
SG_CH = pd.DataFrame(sg_choices)
SG_CH.round(2).to_csv(DIR / "s20a_rearm_choice.csv", index=False)
print("\n=== PART B CHOICES (confirmed rooms, 2024-25) ===")
print(SG_CH[["setting", "target_pct", "status", "variant", "re_fired_pct", "ret2_all", "ret2_H1", "ret2_H2", "hours_all", "hours_per_season_day"]].round(2).to_string(index=False))

# ================================================================ 5. Side-by-side fleet-hour scale vs s19a VT10
vt_grid = pd.read_csv(DIR19 / "s19a_grid.csv")
vt10_row = vt_grid[(vt_grid.period == "all") & (vt_grid.room_group == "confirmed") & (vt_grid.k == 1) & (vt_grid.H0 == 17)].iloc[0]
vt10_total_h = float(vt10_row.hours_set_back) * float(vt10_row.used_days)
ns10_row = NS_CH[NS_CH.setting == "NS10"].iloc[0]
ns10_total_h = float(ns10_row.hours_all) * int((hd_df.room_group == "confirmed").sum())
sg10_row = SG_CH[SG_CH.setting == "SG10"].iloc[0]
sg10_total_h = float(sg10_row.total_h)

print("\n=== FLEET SCALE COMPARISON (confirmed rooms, 2024-25 heating season) ===")
print(f"  s19a VT10 (evening timeout on used days):     {vt10_total_h:8.0f} h  ({vt10_total_h / conf_all_days:.2f} h / known season-day)")
print(f"  s20a NS10 ({ns10_row['mode']}={int(ns10_row['param'])}, k={int(ns10_row['k_ns'])}, {ns10_row['status']}): {ns10_total_h:8.0f} h  ({ns10_total_h / conf_all_days:.2f} h / known season-day)")
print(f"  s20a SG10 ({sg10_row['variant']}, {sg10_row['status']}):            {sg10_total_h:8.0f} h  ({sg10_total_h / conf_all_days:.2f} h / known season-day)")

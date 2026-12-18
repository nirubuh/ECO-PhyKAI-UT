"""Step s09c (2026-11-24): flag rooms that look 'occupied around the clock' and report s09 for them APART.

Decision (user, 2026-11-24): flag = R2 OR R3 from s05c
    R2  occupied in >= 50 % of fully known night hours (local 00-04)
    R3  used on >= 90 % of known UNIVERSITY CLOSED days, with >= 5 known closed days
Nothing is removed or changed: the flag is a reporting split only and is never given to a planner (no look-ahead).

What it does (reads only existing outputs; no re-simulation, because s09 already has one row per room)
    1. writes analysis/sim/out/room_flags.csv: room_id, family, flag_always_occupied, flag_rule (R2 / R3 / R2+R3),
       night_occ_pct, closed_used_pct, closed_known_days (from s05c_room_occupancy_profile.csv)
    2. CHECK: re-pools s09_room_results.csv over ALL rooms and compares with s09_summary.csv (group 'all');
       stops if saving % or comfort hours differ (so the split uses exactly s09's pooling)
    3. pools s09_room_results.csv per planner x tau_case for: main = unflagged rooms, flagged = flagged rooms
       saving_pct = 1 - sum(gap_s1) / sum(gap_s0) over measured hours (gap-weighted, as in s09), also per day class;
       comfort: occupied_hours, occ_on_setback_h (plan_miss / late), occ_on_setback_days, share of occupied hours
Output (new): analysis/sim/out/room_flags.csv, analysis/sim/out/s09c_summary_split.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
OUT = Path("analysis/sim/out")

# ---- 1. flag file
p = pd.read_csv(OUT / "s05c_room_occupancy_profile.csv")
r2 = p.night_occ_pct >= 50
r3 = (p.closed_used_pct >= 90) & (p.closed_known_days >= 5)
flags = p[["room_id", "family", "night_occ_pct", "closed_used_pct", "closed_known_days"]].copy()
flags["flag_always_occupied"] = r2 | r3
flags["flag_rule"] = np.select([r2 & r3, r2, r3], ["R2+R3", "R2", "R3"], "")
flags = flags.sort_values(["flag_always_occupied", "night_occ_pct"], ascending=False)
flags.to_csv(OUT / "room_flags.csv", index=False)
print(f"flagged rooms: {int(flags.flag_always_occupied.sum())} of {len(flags)}")
print(flags[flags.flag_always_occupied].to_string(index=False))

# ---- pooling helper (same formulas as s09)
rr = pd.read_csv(OUT / "s09_room_results.csv")
rr = rr.merge(flags[["room_id", "flag_always_occupied"]], on="room_id", how="left")
rr["flag_always_occupied"] = rr.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
SUMS = ["measured_hours", "gap_s0", "gap_s1", "gap_s0_weekday", "gap_s1_weekday", "gap_s0_weekend", "gap_s1_weekend",
        "gap_s0_closure", "gap_s1_closure", "occupied_hours", "occ_on_setback_h", "occ_on_setback_plan_miss_h",
        "occ_on_setback_late_h", "occ_on_setback_days", "extra_degree_h_below"]


def pool(df):
    s = df.groupby(["planner", "tau_case"], sort=False)[SUMS].sum()
    s.insert(0, "rooms", df.groupby(["planner", "tau_case"], sort=False).room_id.nunique())
    s.insert(1, "rooms_with_measured_hours",
             df[df.measured_hours > 0].groupby(["planner", "tau_case"], sort=False).room_id.nunique())
    s["saving_pct"] = 100 * (1 - s.gap_s1 / s.gap_s0)
    for c in ["weekday", "weekend", "closure"]:
        s[f"saving_{c}_pct"] = 100 * (1 - s[f"gap_s1_{c}"] / s[f"gap_s0_{c}"])
    s["occ_on_setback_share_pct"] = 100 * s.occ_on_setback_h / s.occupied_hours
    return s


# ---- 2. check against s09_summary (group 'all')
ref = pd.read_csv(OUT / "s09_summary.csv").query("group == 'all'").set_index(["planner", "tau_case"])
allp = pool(rr)
d_sav = (allp.saving_pct.round(2) - ref.saving_pct).abs().max()
d_occ = (allp.occ_on_setback_h - ref.occ_on_setback_h).abs().max()
print(f"\nCHECK re-pooled 'all' vs s09_summary: max |saving diff| = {d_sav:.3f} pp, max |cold-hours diff| = {d_occ}")
if d_sav > 0.011 or d_occ > 0:
    raise SystemExit("STOP: re-pooling does not reproduce s09_summary.csv; the split would not be comparable")

# ---- 3. split
out = pd.concat({"main_unflagged": pool(rr[~rr.flag_always_occupied]),
                 "flagged_apart": pool(rr[rr.flag_always_occupied]), "all": allp}, names=["group"]).reset_index()
keep = ["group", "planner", "tau_case", "rooms", "rooms_with_measured_hours", "measured_hours", "saving_pct",
        "saving_weekday_pct", "saving_weekend_pct", "saving_closure_pct", "occupied_hours", "occ_on_setback_h",
        "occ_on_setback_plan_miss_h", "occ_on_setback_late_h", "occ_on_setback_days", "occ_on_setback_share_pct"]
out[keep].round(2).to_csv(OUT / "s09c_summary_split.csv", index=False)

print("\nshare of today's heat-loss measure (S0 gap, measured hours) in flagged rooms: "
      f"{100 * rr[rr.flag_always_occupied & (rr.planner == 'oracle') & (rr.tau_case == 'central')].gap_s0.sum() / rr[(rr.planner == 'oracle') & (rr.tau_case == 'central')].gap_s0.sum():.1f} %")
show = ["group", "planner", "rooms_with_measured_hours", "saving_pct", "saving_closure_pct", "occ_on_setback_h",
        "occ_on_setback_plan_miss_h", "occ_on_setback_late_h", "occ_on_setback_share_pct"]
print("\n=== s09 split, central tau ===")
print(out[out.tau_case == "central"][show].round(2).to_string(index=False))
print("\n=== saving % per tau case (optimistic / central / pessimistic) ===")
print(out.pivot_table(index=["group", "planner"], columns="tau_case", values="saving_pct", sort=False)
      [["optimistic", "central", "pessimistic"]].round(2).to_string())
print(f"\nwritten: {OUT / 'room_flags.csv'}, {OUT / 's09c_summary_split.csv'}")

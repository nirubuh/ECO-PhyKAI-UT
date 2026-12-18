"""Simulation step s05b (read-only check, "A2"): are the early-morning "arrivals" real people or short blips?

Why
---
s05 found that the weekday first arrival moves from ~06:00-07:30 (first single occupied 5-min slot) to
~09:30-10:30 (first stay of >= 15 min). This decides how early a room really needs to be warm.
Two explanations, with different consequences:
    (1) short visits (cleaners, passers-by) or false motion  -> the 15-min arrival is the right target;
    (2) real people missed by a weak sensor (the motion rule misses ~60 % in the older PIR-1 group) -> the
        single-slot arrival is closer to the truth.
This looks at how long the morning visits last, at what hour they start, how regular they are per room,
and how the s05 result differs per SENSOR GROUP (occupancy rule x PIR setting). Nothing in data/ is written.

Definitions (heating season Oct-Mar, local morning window 05:00-11:59, Elsys + RN2483)
-------------------------------------------------------------------------------------
    visit               run of consecutive occupied 5-min slots (occupancy_5min.occupied = TRUE, each slot exactly
                        5 min after the previous one; an empty or unknown slot ends the run). Visits are cut at
                        the window edges: one running from 04:50 counts from 05:00; one still going at 12:00
                        gets reaches_noon = TRUE (its length is then a lower bound)
    length_min          number of slots x 5
    n_direct_slots      slots whose answer was directly observed (occ_source 'reported' or 'motion_this_slot');
                        the rest are carried presence states or the 5-min motion hold
    first visit         the earliest visit of the sensor's day in the window
    blip                first visit of <= 10 min (1-2 slots)
    wait_to_stay_h      hours from a blip's start to the start of that day's first visit of >= 15 min
                        (empty if there is no stay that morning)
    regular_blip_share  per room: share of its weekday blips that start within +-30 min of the room's median
                        blip start time (cleaning rounds tend to be regular)
    sensor group        family + occupancy rule + PIR setting, e.g. 'Elsys presence PIR5', 'RN2483 motion'

Inputs (read only)
------------------
    data/derived/occupancy_5min.parquet, data/clean/sensor_hourly.parquet (pir_setting only),
    analysis/sim/out/s05_room_days.csv (s05 results, re-summarised per sensor group)

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s05b_first_visits.csv    one row per sensor x local day that has a morning visit
    s05b_room_blips.csv      one row per sensor x split: blip counts, median blip hour, regularity
    s05b_group_summary.csv   one row per sensor group x split x day_type
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
BLIP_MAX_MIN = 10
STAY_MIN_MIN = 15
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---------------------------------------------------------------- morning visits (runs of occupied slots)
visits = con.execute(f"""
    WITH s AS (
        SELECT sensor, family, occ_rule, split, slot_local, occupied, occ_source,
               CAST(slot_local AS DATE) AS local_date
        FROM 'data/derived/occupancy_5min.parquet'
        WHERE family IN ('Elsys', 'RN2483') AND month(slot_local) IN (10, 11, 12, 1, 2, 3)
          AND hour(slot_local) BETWEEN 5 AND 11),
    r AS (
        SELECT *,
               CASE WHEN coalesce(occupied, FALSE)
                     AND NOT (coalesce(lag(occupied) OVER w, FALSE)
                              AND lag(slot_local) OVER w = slot_local - INTERVAL 5 MINUTE) THEN 1 ELSE 0 END AS new_run
        FROM s WINDOW w AS (PARTITION BY sensor ORDER BY slot_local)),
    r2 AS (SELECT *, sum(new_run) OVER (PARTITION BY sensor ORDER BY slot_local ROWS UNBOUNDED PRECEDING) AS run_id FROM r)
    SELECT sensor, family, occ_rule, split, local_date,
           min(hour(slot_local) + minute(slot_local) / 60.0) AS start_h,
           5 * count(*) AS length_min,
           sum(CASE WHEN occ_source IN ('reported', 'motion_this_slot') THEN 1 ELSE 0 END) AS n_direct_slots,
           max(hour(slot_local) * 60 + minute(slot_local)) = 11 * 60 + 55 AS reaches_noon
    FROM r2 WHERE occupied
    GROUP BY sensor, family, occ_rule, split, local_date, run_id
""").df()

pir = con.execute("SELECT sensor, max(pir_setting) AS pir_setting FROM 'data/clean/sensor_hourly.parquet' GROUP BY sensor").df()
visits = visits.merge(pir, on="sensor", how="left")
visits["group"] = (visits.family + " " + np.where(visits.occ_rule == "presence", "presence", "motion")
                   + np.where(visits.pir_setting.notna(), " PIR" + visits.pir_setting.astype("Int64").astype(str), ""))
visits["day_type"] = np.where(pd.to_datetime(visits.local_date).dt.dayofweek >= 5, "weekend", "weekday")

# ---------------------------------------------------------------- first visit per day, blips, wait to a real stay
visits = visits.sort_values(["sensor", "local_date", "start_h"])
first = visits.groupby(["sensor", "local_date"]).head(1).copy()
stays = visits[visits.length_min >= STAY_MIN_MIN].groupby(["sensor", "local_date"]).start_h.min().rename("first_stay_h")
first = first.merge(stays.reset_index(), on=["sensor", "local_date"], how="left")
first["is_blip"] = first.length_min <= BLIP_MAX_MIN
first["wait_to_stay_h"] = np.where(first.is_blip, first.first_stay_h - first.start_h, np.nan)
first["direct_share"] = first.n_direct_slots / (first.length_min / 5)
first.to_csv(OUT / "s05b_first_visits.csv", index=False)

# ---------------------------------------------------------------- per room: how regular are the weekday blips?
def room_blips(g):
    b = g[g.is_blip & (g.day_type == "weekday")]
    med = b.start_h.median()
    return pd.Series({
        "group": g.group.iloc[0], "weekday_days_with_visit": int((g.day_type == "weekday").sum()),
        "weekday_blip_days": len(b),
        "weekday_blip_share": round(len(b) / max(1, (g.day_type == "weekday").sum()), 3),
        "blip_start_median_h": med,
        "regular_blip_share": round(((b.start_h - med).abs() <= 0.5).mean(), 3) if len(b) >= 5 else np.nan,
        "blip_wait_to_stay_median_h": b.wait_to_stay_h.median()})

rooms = first.groupby(["sensor", "family", "split"]).apply(room_blips, include_groups=False).reset_index()
rooms.to_csv(OUT / "s05b_room_blips.csv", index=False)

# ---------------------------------------------------------------- per sensor group
def group_summary(g):
    b = g[g.is_blip]
    return pd.Series({
        "rooms": g.sensor.nunique(), "days_with_visit": len(g),
        "first_visit_blip_share": round(g.is_blip.mean(), 3),
        "first_visit_len_median_min": g.length_min.median(),
        "first_visit_start_median_h": g.start_h.median(),
        "blip_start_median_h": b.start_h.median(),
        "blip_direct_share_median": b.direct_share.median(),
        "blips_followed_by_stay_share": round(b.first_stay_h.notna().mean(), 3) if len(b) else np.nan,
        "blip_wait_to_stay_median_h": b.wait_to_stay_h.median()})

grp = first.groupby(["group", "split", "day_type"]).apply(group_summary, include_groups=False).reset_index()

# s05 lead / excess per sensor group, both arrival definitions
s05 = pd.read_csv(OUT / "s05_room_days.csv")
s05 = s05.merge(visits.drop_duplicates("sensor")[["sensor", "group"]], on="sensor", how="left")
s05["group"] = s05.group.fillna(s05.family + " (no morning visits)")
wd = s05[s05.warmup_detected]
lead = wd.groupby(["group", "split", "day_type"]).agg(
    lead_median_h=("lead_h", "median"), lead_15min_median_h=("lead_15min_h", "median"),
    excess_median_h=("excess_lead_h", "median"), excess_15min_median_h=("excess_lead_15min_h", "median")).reset_index()
share = s05.groupby(["group", "split", "day_type"]).apply(lambda g: pd.Series({
    "pre_arrival_share_%": round(100 * g.gap_sum_pre_arrival.sum() / g.gap_sum_day.sum(), 1),
    "pre_arrival_15min_share_%": round(100 * g.gap_sum_pre_arrival_15min.sum() / g.gap_sum_day.sum(), 1)}),
    include_groups=False).reset_index()
grp = grp.merge(lead, on=["group", "split", "day_type"], how="left").merge(share, on=["group", "split", "day_type"], how="left")
grp.to_csv(OUT / "s05b_group_summary.csv", index=False)

# ---------------------------------------------------------------- print
t = grp[grp.split == "test"].drop(columns="split")
print("=== test heating season, per sensor group x day type: first morning visit ===")
print(t[["group", "day_type", "rooms", "days_with_visit", "first_visit_blip_share", "first_visit_len_median_min",
         "first_visit_start_median_h", "blip_start_median_h", "blip_direct_share_median",
         "blips_followed_by_stay_share", "blip_wait_to_stay_median_h"]].to_string(index=False))
print("\n=== test, per sensor group x day type: s05 lead / excess (h) and heat at stake, single slot vs 15 min ===")
print(t[["group", "day_type", "lead_median_h", "lead_15min_median_h", "excess_median_h", "excess_15min_median_h",
         "pre_arrival_share_%", "pre_arrival_15min_share_%"]].round(2).to_string(index=False))

print("\n=== test weekdays: start hour of first-visit blips (counts per local hour) ===")
tb = first[(first.split == "test") & first.is_blip & (first.day_type == "weekday")]
print(pd.crosstab(tb.group, np.floor(tb.start_h).astype(int)).to_string())

print("\n=== test, per room: regularity of weekday blips (rooms with >= 5 blips), distribution per group ===")
rr = rooms[(rooms.split == "test") & rooms.regular_blip_share.notna()]
print(rr.groupby("group")[["weekday_blip_share", "blip_start_median_h", "regular_blip_share",
                           "blip_wait_to_stay_median_h"]].median().round(2).to_string())
print(f"\nrooms: {len(rr)}; written: s05b_first_visits.csv, s05b_room_blips.csv, s05b_group_summary.csv in {OUT}")

"""Simulation step s05 (read-only check): when does the heating start warming a room, and when do people arrive?

Why
---
s04 showed rooms start warming at about 05:00-07:00 local from ~1.9 °C below comfort. If people usually
arrive much later (or not at all that day), the room is heated empty for hours every morning. This measures,
per room and day, how early the warm-up starts compared with the first arrival, and how much earlier than
physically needed. Nothing in data/ is written.

Per room-day (heating season Oct-Mar, local dates)
--------------------------------------------------
    warmup_start_hour   local hour of the MORNING MINIMUM temp_in_c between 00:00 and 11:00
                        (latest hour of that minimum), counted only if the room warms >= RISE_C within the
                        next 3 hours (warmup_detected); otherwise empty
    temp_min_c          temp_in_c at warmup_start_hour
    first_arrival       first OCCUPIED 5-min slot at or after 05:00 local (occupancy_5min.occupied = TRUE),
                        as a decimal hour (e.g. 8.25 = 08:15); empty = nobody came that day (unused_day)
    first_arrival_15min first slot at or after 05:00 that starts 3 consecutive occupied 5-min slots (>= 15 min
                        present; an unknown slot breaks the run). Every column ending in _15min repeats the
                        calculation with this sturdier arrival (sensitivity, added 2026-11-23)
    occupied_before_5   any occupied slot between 00:00 and 05:00 (night occupancy, kept as a flag)
    lead_h              first_arrival - warmup_start_hour   (hours heated before anyone arrives)
    needed_lead_h       max(0, comfort_c - 0.5 - temp_min_c) / warmup rate   (hours the heating physically needs)
                        comfort_c and the rate come from s04 (rate: room's median clean test-month speed,
                        family median if the room has none; rate_source says which)
    excess_lead_h       lead_h - needed_lead_h   (> 0: started earlier than needed)
    gap_sum_day         sum over the day's hours of (temp_in_c - temp_out_c)   = heat-loss proxy (decision f)
    gap_sum_pre_arrival same sum from warmup_start_hour up to (not incl.) the arrival hour;
                        on unused days with a detected warm-up: from warmup_start_hour to the end of the day

Inputs (read only)
------------------
    data/clean/sensor_hourly.parquet, data/derived/occupancy_5min.parquet,
    data/external/knmi/knmi_290_hourly.parquet, analysis/sim/out/s04_room_warmup.csv

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s05_room_days.csv      one row per sensor x local day (heating season)
    s05_room_summary.csv   one row per sensor x split x day_type (weekday / weekend)
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

RISE_C = 0.5
OUT = Path("analysis/sim/out")
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---------------------------------------------------------------- hourly temperatures (heating season)
con.execute("""
    CREATE TEMP TABLE h AS
    SELECT h.sensor, h.family, h.split, h.local_date, h.local_hour,
           CASE WHEN h.local_weekday >= 6 THEN 'weekend' ELSE 'weekday' END AS day_type,
           CASE WHEN h.n_temp > 0 THEN h.temp_last END AS temp_in_c, w.temp_out_c
    FROM 'data/clean/sensor_hourly.parquet' h
    JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc
    WHERE h.family IN ('Elsys', 'RN2483') AND month(h.hour_local) IN (10, 11, 12, 1, 2, 3)
""")
# morning minimum (latest hour of the minimum) between 00:00 and 11:00, and the temperature 3 h later
days = con.execute(f"""
    WITH m AS (
        SELECT sensor, local_date, local_hour AS warmup_start_hour, temp_in_c AS temp_min_c
        FROM h WHERE local_hour <= 11 AND temp_in_c IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY sensor, local_date ORDER BY temp_in_c, local_hour DESC) = 1),
    d AS (
        SELECT sensor, family, split, local_date, any_value(day_type) AS day_type,
               sum(temp_in_c - temp_out_c) AS gap_sum_day, count(temp_in_c) AS hours_with_temp
        FROM h GROUP BY sensor, family, split, local_date)
    SELECT d.*, m.warmup_start_hour, m.temp_min_c, h3.temp_in_c AS temp_3h_later_c,
           coalesce(h3.temp_in_c - m.temp_min_c >= {RISE_C}, FALSE) AS warmup_detected
    FROM d
    LEFT JOIN m USING (sensor, local_date)
    LEFT JOIN h h3 ON h3.sensor = m.sensor AND h3.local_date = m.local_date AND h3.local_hour = m.warmup_start_hour + 3
""").df()

# ---------------------------------------------------------------- first arrival (5-min occupancy)
# Two arrival definitions (A, added 2026-11-23):
#   first_arrival        first single occupied slot (one 5-min slot is enough; sensitive to cleaners / false motion)
#   first_arrival_15min  first slot that starts SUSTAIN_SLOTS consecutive occupied slots (3 x 5 min = 15 min),
#                        consecutive = the 3rd slot is exactly 10 min after the 1st (no gaps)
SUSTAIN_SLOTS = 3
arr = con.execute(f"""
    WITH o AS (
        SELECT sensor, slot_local, occupied,
               bool_and(coalesce(occupied, FALSE)) OVER w AS run_all_occupied,   -- unknown slot breaks the run
               last_value(slot_local) OVER w AS run_last_slot,
               count(*) OVER w AS run_n
        FROM 'data/derived/occupancy_5min.parquet'
        WHERE family IN ('Elsys', 'RN2483') AND month(slot_local) IN (10, 11, 12, 1, 2, 3)
        WINDOW w AS (PARTITION BY sensor ORDER BY slot_local ROWS BETWEEN CURRENT ROW AND {SUSTAIN_SLOTS - 1} FOLLOWING))
    SELECT sensor, CAST(slot_local AS DATE) AS local_date,
           min(hour(slot_local) + minute(slot_local) / 60.0) FILTER (WHERE occupied AND hour(slot_local) >= 5) AS first_arrival,
           min(hour(slot_local) + minute(slot_local) / 60.0) FILTER (
               WHERE hour(slot_local) >= 5 AND run_n = {SUSTAIN_SLOTS} AND coalesce(run_all_occupied, FALSE)
                 AND run_last_slot = slot_local + INTERVAL {5 * (SUSTAIN_SLOTS - 1)} MINUTE) AS first_arrival_15min,
           coalesce(bool_or(occupied) FILTER (WHERE hour(slot_local) < 5), FALSE) AS occupied_before_5,
           count(*) FILTER (WHERE occupied IS NOT NULL AND hour(slot_local) >= 5) AS known_slots_after_5
    FROM o
    GROUP BY ALL
""").df()
days = days.merge(arr, on=["sensor", "local_date"], how="left")
days["unused_day"] = days.first_arrival.isna() & (days.known_slots_after_5 > 0)
days["unused_day_15min"] = days.first_arrival_15min.isna() & (days.known_slots_after_5 > 0)

# ---------------------------------------------------------------- pre-arrival heat-loss proxy (both definitions)
hh = con.execute("SELECT sensor, local_date, local_hour, temp_in_c - temp_out_c AS gap FROM h").df()
hh = hh.merge(days[["sensor", "local_date", "warmup_start_hour", "warmup_detected", "first_arrival", "unused_day",
                    "first_arrival_15min", "unused_day_15min"]], on=["sensor", "local_date"], how="left")
for suffix in ["", "_15min"]:
    end_hour = np.where(hh["unused_day" + suffix], 24, np.floor(hh["first_arrival" + suffix]))
    pre = hh.warmup_detected & (hh.local_hour >= hh.warmup_start_hour) & (hh.local_hour < end_hour)
    col = "gap_sum_pre_arrival" + suffix
    days = days.merge(hh[pre].groupby(["sensor", "local_date"]).gap.sum().rename(col).reset_index(),
                      on=["sensor", "local_date"], how="left")
    days[col] = days[col].fillna(0.0)

# ---------------------------------------------------------------- needed lead from s04 (comfort + warm-up rate)
w = pd.read_csv(OUT / "s04_room_warmup.csv")
comfort = w.drop_duplicates("sensor").set_index("sensor").comfort_c
rate_room = w[w.split == "test"].set_index("sensor").rate_median_c_per_h
fam_rate = w[w.split == "test"].groupby("family").rate_median_c_per_h.median()
days["comfort_c"] = days.sensor.map(comfort)
days["rate_c_per_h"] = days.sensor.map(rate_room)
days["rate_source"] = np.where(days.rate_c_per_h.notna(), "room_test", "family_test_median")
days["rate_c_per_h"] = days.rate_c_per_h.fillna(days.family.map(fam_rate))
days["rn2483_rate_flag"] = days.family == "RN2483"          # decision 4: treat RN2483 speeds with caution

days["needed_lead_h"] = np.where(days.warmup_detected,
                                 np.maximum(0, days.comfort_c - 0.5 - days.temp_min_c) / days.rate_c_per_h, np.nan)
for suffix in ["", "_15min"]:
    ok = days.warmup_detected & days["first_arrival" + suffix].notna()
    days["lead" + suffix + "_h"] = np.where(ok, days["first_arrival" + suffix] - days.warmup_start_hour, np.nan)
    days["excess_lead" + suffix + "_h"] = days["lead" + suffix + "_h"] - days.needed_lead_h
days = days.sort_values(["sensor", "local_date"])
days.to_csv(OUT / "s05_room_days.csv", index=False)

# ---------------------------------------------------------------- summaries
def summarise(g):
    wd = g[g.warmup_detected]
    used = wd[wd.first_arrival.notna()]
    return pd.Series({
        "days": len(g), "warmup_days": len(wd), "warmup_share": round(len(wd) / len(g), 3) if len(g) else np.nan,
        "unused_days": int(g.unused_day.sum()), "unused_days_with_warmup": int((g.unused_day & g.warmup_detected).sum()),
        "warmup_start_median_h": wd.warmup_start_hour.median(), "first_arrival_median_h": g.first_arrival.median(),
        "lead_median_h": used.lead_h.median(), "needed_lead_median_h": used.needed_lead_h.median(),
        "excess_lead_median_h": used.excess_lead_h.median(),
        "share_days_excess_gt_1h": round((used.excess_lead_h > 1).mean(), 3) if len(used) else np.nan,
        "pre_arrival_share_of_gap_sum_%": round(100 * g.gap_sum_pre_arrival.sum() / g.gap_sum_day.sum(), 1)
                                          if g.gap_sum_day.sum() > 0 else np.nan,
        "night_occupied_days": int(g.occupied_before_5.sum()),
        # same numbers with the sustained (15-min) arrival
        "unused_days_15min": int(g.unused_day_15min.sum()),
        "first_arrival_15min_median_h": g.first_arrival_15min.median(),
        "lead_15min_median_h": wd.lead_15min_h.median(),
        "excess_lead_15min_median_h": wd.excess_lead_15min_h.median(),
        "share_days_excess_15min_gt_1h": round((wd.excess_lead_15min_h.dropna() > 1).mean(), 3)
                                         if wd.excess_lead_15min_h.notna().any() else np.nan,
        "pre_arrival_15min_share_of_gap_sum_%": round(100 * g.gap_sum_pre_arrival_15min.sum() / g.gap_sum_day.sum(), 1)
                                                if g.gap_sum_day.sum() > 0 else np.nan})

room = days.groupby(["sensor", "family", "split", "day_type"]).apply(summarise, include_groups=False).reset_index()
room.to_csv(OUT / "s05_room_summary.csv", index=False)
fleet = days.groupby(["split", "family", "day_type"]).apply(summarise, include_groups=False).reset_index()

print("=== fleet: heating season, per split x family x day type (medians over room-days) ===")
print(fleet.to_string(index=False))
print("\n=== spread over rooms (test, weekdays): lead, needed lead, excess, pre-arrival share ===")
t = room[(room.split == "test") & (room.day_type == "weekday")]
print(t.groupby("family")[["lead_median_h", "needed_lead_median_h", "excess_lead_median_h",
                           "pre_arrival_share_of_gap_sum_%"]].describe(percentiles=[.1, .5, .9]).round(2).T.to_string())
print("\n=== single-slot vs sustained (15-min) arrival, test, per family x day type ===")
cmp_cols = ["first_arrival_median_h", "first_arrival_15min_median_h", "unused_days", "unused_days_15min",
            "lead_median_h", "lead_15min_median_h", "excess_lead_median_h", "excess_lead_15min_median_h",
            "share_days_excess_gt_1h", "share_days_excess_15min_gt_1h",
            "pre_arrival_share_of_gap_sum_%", "pre_arrival_15min_share_of_gap_sum_%"]
print(fleet[fleet.split == "test"].set_index(["family", "day_type"])[cmp_cols].T.to_string())
print(f"\nwritten: {OUT / 's05_room_days.csv'}, {OUT / 's05_room_summary.csv'}")

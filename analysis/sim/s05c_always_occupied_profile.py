"""Step s05c (2026-11-24): which rooms look 'occupied around the clock'? Profile + CANDIDATE flags, read-only.

Why: in s10a run 2 the 'busy' test room 0004A30B002032B4 had its first stay at 05 h on every day, weekends and all
14 past closed days included (used on 94.7 % of its known days). b03 (analysis/baseline/README.md, F) found a group
of sensors that are 'occupied' most nights. Whether these are real 24/7 rooms or sensor behaviour (e.g. a PIR facing
a heat source) cannot be told from the data, so NOTHING is removed or changed: the user decided (2026-11-24) to FLAG
such rooms and report them apart in s09/s10/s11. This step only describes the rooms and counts how many each candidate
rule would flag; the rule itself is chosen afterwards, with the user.

Inputs (read only)
    data/derived/occupancy_hourly.parquet   any_occupied, n_slots_known per sensor-hour (c05 occupancy rules)
    analysis/sim/out/s05_room_days.csv      per room-day: first_arrival_15min, unused_day_15min, known_slots_after_5
    data/external/ut_calendar/...csv        university_closed per date
    data/derived/sensor_map.csv             sensor -> room_id (placeholder: one sensor = one room)
Per room, over ALL known data (train + test; this is a data-quality description, used for reporting only, never as
planner input, so it is not look-ahead)
    night_occ_pct        % of fully known night hours (local 00-04) with any occupancy
    all_hours_occ_pct    % of fully known hours with any occupancy
    used_day_pct         % of known days with a stay of >= 15 min after 05:00 (s05 definition)
    weekend_used_pct     the same for Saturdays and Sundays only
    closed_used_pct      the same for UNIVERSITY CLOSED days only (with closed_known_days)
    arrive_05_pct        % of used days whose first 15-min stay starts in the 05 h (i.e. already there at 05:00)
Candidate rules (counted, not applied)
    R1 'there at 05 every day'   arrive_05_pct >= 90 and weekend_used_pct >= 90
    R2 'occupied most nights'    night_occ_pct >= 50
    R3 'used on closed days'     closed_used_pct >= 90 with >= 5 known closed days
Output (new): analysis/sim/out/s05c_room_occupancy_profile.csv (one row per room, the columns above + R1-R3)
"""
from pathlib import Path

import duckdb
import pandas as pd

pd.set_option("display.width", 220)
pd.set_option("display.max_rows", 120)
OUT = Path("analysis/sim/out")
CAL = "data/external/ut_calendar/ut_academic_calendar_2024_2026.csv"

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
hours = con.execute("""
    SELECT COALESCE(m.room_id, o.sensor) AS room_id, o.family,
           100 * AVG(CASE WHEN o.local_hour < 5 THEN o.any_occupied::INT END) AS night_occ_pct,
           COUNT(CASE WHEN o.local_hour < 5 THEN 1 END)                       AS night_known_h,
           100 * AVG(o.any_occupied::INT)                                       AS all_hours_occ_pct,
           COUNT(*)                                                              AS known_h
    FROM 'data/derived/occupancy_hourly.parquet' o
    LEFT JOIN read_csv_auto('data/derived/sensor_map.csv') m USING (sensor)
    WHERE o.n_slots_known = 12 AND o.family IN ('Elsys', 'RN2483')
    GROUP BY ALL""").df()

d = pd.read_csv(OUT / "s05_room_days.csv", parse_dates=["local_date"],
                usecols=["sensor", "local_date", "known_slots_after_5", "unused_day_15min", "first_arrival_15min"])
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(smap, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d = d[d.known_slots_after_5 > 0].copy()
d["used"] = ~d.unused_day_15min.astype(bool)
d["weekend"] = d.local_date.dt.day_of_week >= 5
closed = set(pd.read_csv(CAL, parse_dates=["date"]).query("university_closed").date)
d["closed"] = d.local_date.isin(closed)
d["arrive_05"] = d.used & (d.first_arrival_15min < 6)

g = d.groupby("room_id")
days = pd.DataFrame({
    "known_days": g.size(),
    "used_day_pct": 100 * g.used.mean(),
    "weekend_used_pct": 100 * d[d.weekend].groupby("room_id").used.mean(),
    "closed_known_days": d[d.closed].groupby("room_id").size(),
    "closed_used_pct": 100 * d[d.closed].groupby("room_id").used.mean(),
    "arrive_05_pct": 100 * d[d.used].groupby("room_id").arrive_05.mean(),
}).reset_index()
days["closed_known_days"] = days.closed_known_days.fillna(0).astype(int)

p = hours.merge(days, on="room_id", how="outer")
p["R1_there_at_05"] = (p.arrive_05_pct >= 90) & (p.weekend_used_pct >= 90)
p["R2_most_nights"] = p.night_occ_pct >= 50
p["R3_closed_days"] = (p.closed_used_pct >= 90) & (p.closed_known_days >= 5)
p = p.sort_values("night_occ_pct", ascending=False)
p.round(1).to_csv(OUT / "s05c_room_occupancy_profile.csv", index=False)

cols = ["room_id", "family", "known_days", "night_occ_pct", "all_hours_occ_pct", "used_day_pct", "weekend_used_pct",
        "closed_known_days", "closed_used_pct", "arrive_05_pct", "R1_there_at_05", "R2_most_nights", "R3_closed_days"]
print(f"rooms: {len(p)}  (Elsys {int((p.family == 'Elsys').sum())}, RN2483 {int((p.family == 'RN2483').sum())})")
print("\n=== distribution per family (percent of each room's known hours / days) ===")
print(p.groupby("family")[["night_occ_pct", "all_hours_occ_pct", "used_day_pct", "weekend_used_pct",
                           "closed_used_pct", "arrive_05_pct"]].describe(percentiles=[.5, .9]).T.round(1).to_string())
print("\n=== rooms caught by each candidate rule (and overlaps) ===")
print(p.groupby(["R1_there_at_05", "R2_most_nights", "R3_closed_days"]).size().rename("rooms").to_string())
print("\nper rule:", {r: int(p[r].sum()) for r in ["R1_there_at_05", "R2_most_nights", "R3_closed_days"]})
print("\n=== top 25 rooms by night occupancy ===")
print(p[cols].head(25).round(1).to_string(index=False))
print("\ntest rooms of s10a:")
print(p[p.room_id.isin(["A81758FFFE04857C", "0004A30B002032B4"])][cols].round(1).to_string(index=False))
print(f"\nwritten: {OUT / 's05c_room_occupancy_profile.csv'}")

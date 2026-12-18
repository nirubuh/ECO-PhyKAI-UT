"""Step s05d (2026-11-24, option A): FULL-YEAR room-day occupancy history, with s05's exact arrival definitions.

Why
---
s05_room_days.csv only has heating-season days (Oct-Mar). Every planner looks back 8 weeks (same weekday), so in
the first test weeks (29 Sep - mid Nov 2025) the look-back fell into the summer gap: the LLM prompt showed '?' and
the s06 rolling profile reached back to March. The user chose option A: build the history for ALL months, so the
look-back is the real previous 8 weeks. Planners still plan and are scored on the heating season only.

What it computes (per sensor x local day, all months; same SQL as s05 lines 89-110, ONLY the month filter removed)
------------------------------------------------------------------------------------------------------------------
    first_arrival         first occupied 5-min slot at or after 05:00 local (decimal hour)
    first_arrival_15min   first slot at or after 05:00 that starts 3 consecutive occupied slots (>= 15 min stay)
    occupied_before_5     any occupied slot 00:00-05:00
    known_slots_after_5   number of slots with known occupancy (TRUE / FALSE) at or after 05:00
    unused_day_15min      no 15-min stay AND known_slots_after_5 > 0   (unused_day: the same for first_arrival)
    split                 train / test, taken from occupancy_5min (by date, see data/clean/README.md)
    heating_season        month in Oct-Mar (TRUE = the day is also in s05)
Nothing is inferred or filled: days without any slot have no row; unknown stays unknown.

Guard (the script STOPS if it fails)
------------------------------------
On every sensor-day that is in s05_room_days.csv, the columns above must equal s05's values (floats to 1e-9).
One known, explainable exception is allowed and reported: a 15-min run starting 23:50 or 23:55 on 31 March can
now be completed by 1 April slots (s05 had no April). Any other difference stops the script. The guard also
reports s05 days that are missing here and the reverse (s05 rows exist only where hourly temperatures exist).

Inputs (read only): data/derived/occupancy_5min.parquet, analysis/sim/out/s05_room_days.csv
Output (new):       analysis/sim/out/s05d_room_day_history.csv
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
OUT = Path("analysis/sim/out")
SUSTAIN_SLOTS = 3                              # as s05: 3 x 5 min = 15 min
COLS = ["first_arrival", "first_arrival_15min", "occupied_before_5", "known_slots_after_5",
        "unused_day", "unused_day_15min"]

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
# ---- s05's arrival query, unchanged except: no month filter, and split carried through
d = con.execute(f"""
    WITH o AS (
        SELECT sensor, family, split, slot_local, occupied,
               bool_and(coalesce(occupied, FALSE)) OVER w AS run_all_occupied,   -- unknown slot breaks the run
               last_value(slot_local) OVER w AS run_last_slot,
               count(*) OVER w AS run_n
        FROM 'data/derived/occupancy_5min.parquet'
        WHERE family IN ('Elsys', 'RN2483')
        WINDOW w AS (PARTITION BY sensor ORDER BY slot_local ROWS BETWEEN CURRENT ROW AND {SUSTAIN_SLOTS - 1} FOLLOWING))
    SELECT sensor, any_value(family) AS family, any_value(split) AS split, CAST(slot_local AS DATE) AS local_date,
           min(hour(slot_local) + minute(slot_local) / 60.0) FILTER (WHERE occupied AND hour(slot_local) >= 5) AS first_arrival,
           min(hour(slot_local) + minute(slot_local) / 60.0) FILTER (
               WHERE hour(slot_local) >= 5 AND run_n = {SUSTAIN_SLOTS} AND coalesce(run_all_occupied, FALSE)
                 AND run_last_slot = slot_local + INTERVAL {5 * (SUSTAIN_SLOTS - 1)} MINUTE) AS first_arrival_15min,
           coalesce(bool_or(occupied) FILTER (WHERE hour(slot_local) < 5), FALSE) AS occupied_before_5,
           count(*) FILTER (WHERE occupied IS NOT NULL AND hour(slot_local) >= 5) AS known_slots_after_5,
           count(DISTINCT split) AS n_splits
    FROM o
    GROUP BY sensor, CAST(slot_local AS DATE)
    ORDER BY sensor, local_date
""").df()
d["local_date"] = pd.to_datetime(d.local_date)
d["unused_day"] = d.first_arrival.isna() & (d.known_slots_after_5 > 0)
d["unused_day_15min"] = d.first_arrival_15min.isna() & (d.known_slots_after_5 > 0)
d["heating_season"] = d.local_date.dt.month.isin([10, 11, 12, 1, 2, 3])
print(f"s05d rows: {len(d):,}  sensors: {d.sensor.nunique()}  dates {d.local_date.min().date()} .. "
      f"{d.local_date.max().date()}  (heating-season rows {int(d.heating_season.sum()):,})")
mixed = int((d.n_splits > 1).sum())
print(f"days with two split labels (train/test boundary inside the local day): {mixed}")

# ---- guard against s05
s05 = pd.read_csv(OUT / "s05_room_days.csv", parse_dates=["local_date"],
                  usecols=["sensor", "split", "local_date"] + COLS)
m = s05.merge(d, on=["sensor", "local_date"], how="left", suffixes=("_s05", ""), indicator=True)
# an s05 row can exist without any occupancy slot (s05 rows come from the hourly temperatures); such a day is
# 'unknown' in s05 (known_slots_after_5 empty) and has no s05d row. Only a missing KNOWN s05 day is an error.
left = m._merge == "left_only"
missing = int((left & (m.known_slots_after_5_s05 > 0)).sum())
print(f"\nGUARD: s05 rows {len(s05):,}; found in s05d {int((m._merge == 'both').sum()):,}; "
      f"not in s05d {int(left.sum())} (of which known in s05: {missing}, must be 0)")
m = m[m._merge == "both"]
bad = pd.Series(False, index=m.index)
for c in COLS:
    a, b = m[f"{c}_s05"], m[c]
    if c.startswith("first_arrival"):
        diff = ~(((a - b).abs() < 1e-9) | (a.isna() & b.isna()))
    else:
        diff = a.astype(float).ne(b.astype(float))
    print(f"  {c:22s} differences: {int(diff.sum())}")
    bad |= diff
split_diff = int((m.split_s05 != m.split).sum())
print(f"  {'split':22s} differences: {split_diff}")
allowed = (m.local_date.dt.month == 3) & (m.local_date.dt.day == 31) & (m.first_arrival_15min >= 23.83)
print(f"  differing rows: {int(bad.sum())}  of which the allowed 31-March end-of-day case: {int((bad & allowed).sum())}")
if bad.any():
    print(m[bad][["sensor", "local_date"] + [f"{c}_s05" for c in COLS[:2]] + COLS[:2]].head(20).to_string(index=False))
if missing or split_diff or (bad & ~allowed).any():
    raise SystemExit("STOP: s05d does not reproduce s05 on the heating-season days; nothing written")
print("GUARD passed: s05d equals s05 on every s05 day (apart from the allowed case above)")
extra_season = int(d.heating_season.sum()) - len(m)
print(f"heating-season days in s05d but not in s05 (no hourly temperature that day, so s05 had no row): {extra_season}")

# ---- what the extra months add
d["month"] = d.local_date.dt.to_period("M")
known = d[d.known_slots_after_5 > 0]
print("\n=== known sensor-days and share with a 15-min stay, per month ===")
print(known.groupby("month").agg(sensors=("sensor", "nunique"), known_days=("sensor", "size"),
                                 used_pct=("unused_day_15min", lambda s: round(100 * (1 - s.mean()), 1)))
      .to_string())

d.drop(columns=["month", "n_splits"]).to_csv(OUT / "s05d_room_day_history.csv", index=False)
print(f"\nwritten: {OUT / 's05d_room_day_history.csv'}")

"""Step s18a (2026-11-25, user approval): departure history per room-day, 2024-08 -> 2026-03 (data step for s18).
Design: analysis/sim/DESIGN-arrival-departure.md.

What it builds
    1. the hourly occupancy of s08 (occ_any, occ_15min), but for the WHOLE period instead of the test season only,
       with the same rules as s08_plant_and_s0.py:
         occ_any   = sensor_hourly LEFT JOIN occupancy_hourly.any_occupied (unknown where the join has no value)
         occ_15min = the hour touches a stay of >= 3 consecutive occupied 5-min slots (an unknown slot or a gap in
                     the 5-min series breaks a run); unknown if occ_any is unknown or the hour has no 5-min slots
       Rooms = the 85 rooms of s08_room_params.csv; families Elsys and RN2483; sensor -> room via sensor_map.csv.
    2. per room-day (local date):
         last_stay_h    last local hour with occ_15min = True (none if the day has no stay)
         evening_known  every hour after last_stay_h (to 23 h) has known occ_15min
         departure_h    = last_stay_h if evening_known, else missing   (the s17 rule; never filled)
         used_after_5   the day has a 15-min stay at or after 05 h (the day counts as 'used' for the models)
Guards (the run stops if one fails)
    G1  on the s08 test grid, occ_15min must equal s08_s0_hourly.occ_15min. The only allowed differences are in the
        first hour of the grid: s08 read the 5-min data from the grid start, so a stay that began just before it
        was shorter there. Any other difference stops the run.
    G2  departure_h on the test season must equal the departure computed from s08_s0_hourly with s17's rule,
        for every room-day (this is the quantity s17 measured).
Output: out/s18/s18a_departure_history.csv (one row per room-day; nothing is imputed)
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "s18"
DIR.mkdir(exist_ok=True)
START, END = "2024-08-01", "2026-03-04"          # local dates
TEST_FROM = "2025-09-01"                         # agreed split: train 2024-08 .. 2025-08, test 2025-09 ..
MIN_STAY_SLOTS = 3
FAMILIES = "('Elsys', 'RN2483')"

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
con.register("smap", smap)
rooms = pd.read_csv(OUT / "s08_room_params.csv", usecols=["room_id", "family"])

# ---------------------------------------------------------------- 1a. occ_any per room-hour (as s08)
h = con.execute(f"""
    SELECT COALESCE(m.room_id, h.sensor) AS room_id, h.hour_utc, o.any_occupied
    FROM 'data/clean/sensor_hourly.parquet' h
    LEFT JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    LEFT JOIN smap m ON m.sensor = h.sensor
    WHERE h.family IN {FAMILIES}
""").df()
h["hour_utc"] = pd.to_datetime(h.hour_utc, utc=True)
if h.duplicated(["room_id", "hour_utc"]).any():
    raise SystemExit("STOP: more than one sensor row per room-hour (s08 assumes one sensor per room)")

# ---------------------------------------------------------------- 1b. 15-min stays from the 5-min occupancy (as s08)
# runs are found per sensor in slot order (s08 sorts by sensor, slot); an unknown slot counts as not occupied and
# so breaks a run, as does a gap in the 5-min series
stay = con.execute(f"""
    WITH o AS (
        SELECT o.sensor, COALESCE(m.room_id, o.sensor) AS room_id, o.slot_utc,
               COALESCE(o.occupied, FALSE) AS on_
        FROM 'data/derived/occupancy_5min.parquet' o
        LEFT JOIN smap m ON m.sensor = o.sensor
        WHERE o.family IN {FAMILIES}
    ), r AS (
        SELECT *, CASE WHEN lag(on_) OVER w IS NULL OR lag(on_) OVER w <> on_
                         OR epoch(slot_utc - lag(slot_utc) OVER w) <> 300 THEN 1 ELSE 0 END AS new_run
        FROM o WINDOW w AS (PARTITION BY sensor ORDER BY slot_utc)
    ), g AS (
        SELECT *, sum(new_run) OVER (PARTITION BY sensor ORDER BY slot_utc ROWS UNBOUNDED PRECEDING) AS run_id FROM r
    ), l AS (
        SELECT *, count(*) OVER (PARTITION BY sensor, run_id) AS run_len FROM g
    )
    SELECT room_id, date_trunc('hour', slot_utc) AS hour_utc, bool_or(on_ AND run_len >= {MIN_STAY_SLOTS}) AS occ_15min
    FROM l GROUP BY room_id, date_trunc('hour', slot_utc)
""").df()
stay["hour_utc"] = pd.to_datetime(stay.hour_utc, utc=True)

# ---------------------------------------------------------------- 1c. full hourly grid per room, local calendar
utc = pd.date_range(pd.Timestamp(START, tz="Europe/Amsterdam").tz_convert("UTC"),
                    pd.Timestamp(END, tz="Europe/Amsterdam").tz_convert("UTC") + pd.Timedelta(hours=23), freq="h")
grid = pd.DataFrame({"hour_utc": utc})
loc = grid.hour_utc.dt.tz_convert("Europe/Amsterdam")
grid["local_date"] = pd.to_datetime(loc.dt.date)
grid["local_hour"] = loc.dt.hour
grid = grid[grid.local_date.between(START, END)]
H = rooms.merge(grid, how="cross")
H = H.merge(h, on=["room_id", "hour_utc"], how="left").merge(stay, on=["room_id", "hour_utc"], how="left")
H["occ_any"] = H.any_occupied.astype("boolean")
H["occ_15min"] = H.occ_15min.astype("boolean")
H.loc[H.occ_any.isna(), "occ_15min"] = pd.NA
H = H.sort_values(["room_id", "hour_utc"]).reset_index(drop=True)
print(f"hourly grid: {H.room_id.nunique()} rooms x {H.hour_utc.nunique():,} hours = {len(H):,} rows; "
      f"occ_15min known {H.occ_15min.notna().mean():.1%}, true {int(H.occ_15min.sum()):,} h")

# ---------------------------------------------------------------- G1: equal to s08 on the test grid
s08 = duckdb.sql(f"SELECT room_id, hour_utc, occ_15min AS occ_s08 FROM '{OUT / 's08_s0_hourly.parquet'}'").df()
s08["hour_utc"] = pd.to_datetime(s08.hour_utc, utc=True)
c = s08.merge(H[["room_id", "hour_utc", "occ_15min"]], on=["room_id", "hour_utc"], how="left")
diff = ~((c.occ_s08.isna() & c.occ_15min.isna()) |
         (c.occ_s08.notna() & c.occ_15min.notna() & (c.occ_s08.fillna(False) == c.occ_15min.fillna(False))))
first_hour = c.hour_utc == s08.hour_utc.min()
print(f"\nG1 vs s08 occ_15min on the test grid ({len(c):,} room-hours): differences {int(diff.sum())} "
      f"(in the grid's first hour: {int((diff & first_hour).sum())}, elsewhere: {int((diff & ~first_hour).sum())})")
if (diff & ~first_hour).any():
    print(c[diff & ~first_hour].head(10).to_string())
    raise SystemExit("STOP (G1): the rebuilt hourly occupancy differs from s08 beyond the grid's first hour")
print("G1 passed")


# ---------------------------------------------------------------- 2. departure per room-day
def day_table(df):
    """df: one room's hours with room_id, local_date, local_hour, occ_15min (boolean with NA) -> one row per day."""
    known = df.occ_15min.notna().to_numpy(bool)
    occ = df.occ_15min.fillna(False).to_numpy(bool)
    hours = df.local_hour.to_numpy()
    d = pd.Series(pd.factorize(df.local_date)[0], index=df.index)
    last = pd.Series(np.where(occ, hours, -1), index=df.index).groupby(d).transform("max").to_numpy()
    unknown_after = pd.Series((last >= 0) & (hours > last) & ~known, index=df.index).groupby(d).transform("max")
    out = pd.DataFrame({"room_id": df.room_id, "local_date": df.local_date, "last": last,
                        "unknown_after": unknown_after.to_numpy(bool), "known": known,
                        "stay_after_5": occ & (hours >= 5)})
    t = out.groupby(["room_id", "local_date"], sort=False).agg(
        n_hours_known=("known", "sum"), last_stay_h=("last", "max"), unknown_after=("unknown_after", "max"),
        used_after_5=("stay_after_5", "max")).reset_index()
    t["last_stay_h"] = t.last_stay_h.where(t.last_stay_h >= 0)
    t["evening_known"] = t.last_stay_h.notna() & ~t.unknown_after
    t["departure_h"] = t.last_stay_h.where(t.evening_known)
    return t.drop(columns="unknown_after")


D = pd.concat([day_table(g) for _, g in H.groupby("room_id", sort=False)], ignore_index=True)
D = D.merge(rooms, on="room_id", how="left")
D["split"] = np.where(D.local_date >= TEST_FROM, "test", "train")

# ---------------------------------------------------------------- G2: equal to s17's departure on the test season
s0 = duckdb.sql(f"SELECT room_id, local_date, local_hour, occ_15min FROM '{OUT / 's08_s0_hourly.parquet'}' "
                "ORDER BY room_id, hour_utc").df()
s0["local_date"] = pd.to_datetime(s0.local_date)
s0["occ_15min"] = s0.occ_15min.astype("boolean")
ref = pd.concat([day_table(g) for _, g in s0.groupby("room_id", sort=False)], ignore_index=True)
c2 = ref[["room_id", "local_date", "departure_h"]].merge(D[["room_id", "local_date", "departure_h"]],
                                                          on=["room_id", "local_date"], how="left",
                                                          suffixes=("_s17", ""))
bad = ~((c2.departure_h_s17.isna() & c2.departure_h.isna()) | (c2.departure_h_s17 == c2.departure_h))
print(f"\nG2 vs s17 departure on the test season ({len(c2):,} room-days, {int(c2.departure_h_s17.notna().sum()):,} "
      f"with a departure): differences {int(bad.sum())}")
if bad.any():
    print(c2[bad].head(10).to_string())
    raise SystemExit("STOP (G2): departures differ from s17's")
print("G2 passed")

cols = ["room_id", "family", "local_date", "split", "n_hours_known", "used_after_5", "last_stay_h", "evening_known",
        "departure_h"]
D[cols].to_csv(DIR / "s18a_departure_history.csv", index=False)

# ---------------------------------------------------------------- report
D["weekday"] = D.local_date.dt.day_name().str[:3]
u = D[D.used_after_5]
print(f"\n=== room-days {len(D):,}; used (stay at or after 05 h) {len(u):,}; with a known departure "
      f"{int(u.departure_h.notna().sum()):,} ({u.departure_h.notna().mean():.1%} of used days) ===")
print(u.groupby("split").agg(used_days=("room_id", "size"), departure_known=("departure_h", "count"),
                             departure_median_h=("departure_h", "median")).to_string())
print("\ndeparture hour on used days with a known departure, by weekday (quantiles 10 / 50 / 90):")
print(u.dropna(subset=["departure_h"]).groupby("weekday", sort=False).departure_h
      .quantile([.1, .5, .9]).unstack().round(1).to_string())
print(f"\nwritten: {DIR / 's18a_departure_history.csv'}")

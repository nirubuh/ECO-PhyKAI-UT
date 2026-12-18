"""Check for s18 (2026-11-25, read-only): what are the late last-stays? TRAIN period only (2024-08-01 .. 2025-08-31),
so the test season does not shape the departure target.

s18a found the 90th percentile of the departure hour at 23 h on every weekday. Question: is the last stay of a used day
real use, or a short late visit (cleaning / security round) or a sensor that keeps reporting presence?
For every used room-day of s18a (train, known departure) this takes the day's LAST 15-min stay from the 5-min
occupancy, with the same run rule as s08 / s18a (>= 3 consecutive occupied 5-min slots; an unknown slot or a gap
breaks a run; runs per sensor), and reports
    last_len_min      length of that last stay (minutes)
    last_start_h      local start hour of the last stay
    gap_before_min    minutes between the end of the previous stay that day and the start of the last one
                      (missing if the last stay is the only stay of the day)
    late              departure_h >= 22
    short_isolated    last stay <= 30 min AND >= 120 min after the previous stay (a visit, not the end of use)
Split: main (unflagged) vs flagged rooms (room_flags.csv); top rooms by share of late used days.
Reads: data/derived/occupancy_5min.parquet, data/derived/sensor_map.csv, out/s18/s18a_departure_history.csv,
       out/room_flags.csv. Writes: out/s18/s18a_check_late_stays.csv (one row per used train room-day).
"""
from pathlib import Path

import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "s18"

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.register("smap", pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"]))

runs = con.execute("""
    WITH o AS (
        SELECT o.sensor, COALESCE(m.room_id, o.sensor) AS room_id, o.slot_utc, COALESCE(o.occupied, FALSE) AS on_
        FROM 'data/derived/occupancy_5min.parquet' o
        LEFT JOIN smap m ON m.sensor = o.sensor
        WHERE o.family IN ('Elsys', 'RN2483')
          AND o.slot_utc >= TIMESTAMPTZ '2024-07-31 00:00:00+00' AND o.slot_utc < TIMESTAMPTZ '2025-09-02 00:00:00+00'
    ), r AS (
        SELECT *, CASE WHEN lag(on_) OVER w IS NULL OR lag(on_) OVER w <> on_
                         OR epoch(slot_utc - lag(slot_utc) OVER w) <> 300 THEN 1 ELSE 0 END AS new_run
        FROM o WINDOW w AS (PARTITION BY sensor ORDER BY slot_utc)
    ), g AS (
        SELECT *, sum(new_run) OVER (PARTITION BY sensor ORDER BY slot_utc ROWS UNBOUNDED PRECEDING) AS run_id FROM r
    )
    SELECT room_id, min(slot_utc) AS start_utc, max(slot_utc) AS end_utc, count(*) AS n_slots
    FROM g WHERE on_ GROUP BY room_id, sensor, run_id HAVING count(*) >= 3
""").df()
for c in ["start_utc", "end_utc"]:
    runs[c] = pd.to_datetime(runs[c], utc=True).dt.tz_convert("Europe/Amsterdam")
# a stay belongs to the local date of its last slot; the day's last stay = the one ending last that day
runs["local_date"] = pd.to_datetime(runs.end_utc.dt.date)
runs = runs.sort_values(["room_id", "local_date", "end_utc"])
runs["prev_end"] = runs.groupby(["room_id", "local_date"]).end_utc.shift()
last = runs.groupby(["room_id", "local_date"]).tail(1).copy()
last["last_len_min"] = last.n_slots * 5
last["last_start_h"] = last.start_utc.dt.hour + last.start_utc.dt.minute / 60
last["gap_before_min"] = (last.start_utc - last.prev_end).dt.total_seconds() / 60 - 5

D = pd.read_csv(DIR / "s18a_departure_history.csv", parse_dates=["local_date"])
D = D[(D.split == "train") & D.used_after_5 & D.departure_h.notna()]
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
D = D.merge(flags, on="room_id", how="left")
D["group"] = D.flag_always_occupied.astype("boolean").fillna(False).map({True: "flagged", False: "main"})
X = D.merge(last[["room_id", "local_date", "last_len_min", "last_start_h", "gap_before_min"]],
            on=["room_id", "local_date"], how="left")
X["late"] = X.departure_h >= 22
X["short_isolated"] = (X.last_len_min <= 30) & (X.gap_before_min >= 120)
print(f"used train room-days with a known departure: {len(X):,}; last stay found in the 5-min runs: "
      f"{int(X.last_len_min.notna().sum()):,} (a stay that crosses midnight belongs to the next day here)")
X.to_csv(DIR / "s18a_check_late_stays.csv", index=False)


def summary(df):
    late = df[df.late]
    return pd.Series({
        "used_days": len(df), "late_share_pct": 100 * df.late.mean(),
        "late_days": len(late),
        "late_last_len_median_min": late.last_len_min.median(),
        "late_last_len_le30_pct": 100 * (late.last_len_min <= 30).mean(),
        "late_short_isolated_pct": 100 * late.short_isolated.mean(),
        "late_only_stay_pct": 100 * late.gap_before_min.isna().mean(),
        "notlate_last_len_median_min": df[~df.late].last_len_min.median()})


print("\n=== late = departure at or after 22 h (train, used days) ===")
print(X.groupby("group").apply(summary, include_groups=False).round(1).to_string())

print("\n=== main rooms: departure hour quantiles 10 / 50 / 90, all used days vs without short isolated last visits ===")
m = X[X.group == "main"]
q = pd.DataFrame({"all_used_days": m.departure_h.quantile([.1, .5, .9]),
                  "without_short_isolated": m[~m.short_isolated].departure_h.quantile([.1, .5, .9])})
print(q.T.to_string())

print("\n=== rooms with the most late used days (train; share of the room's used days) ===")
r = X.groupby(["room_id", "group"]).agg(used_days=("late", "size"), late_pct=("late", "mean"),
                                        late_short_isolated_pct=("short_isolated", "mean")).reset_index()
r["late_pct"] *= 100
r["late_short_isolated_pct"] *= 100
print(r[r.used_days >= 20].sort_values("late_pct", ascending=False).head(15).round(1).to_string(index=False))
n_rooms_late = int((r[(r.group == "main") & (r.used_days >= 20)].late_pct >= 25).sum())
print(f"\nmain rooms (>= 20 used days) late on >= 25 % of their used days: {n_rooms_late} of "
      f"{int(((r.group == 'main') & (r.used_days >= 20)).sum())}")
print(f"written: {DIR / 's18a_check_late_stays.csv'}")

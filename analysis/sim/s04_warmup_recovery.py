"""Simulation step s04 (read-only check): how fast does each room's heating bring it back to comfort?

Why
---
Pre-heat timing (decision g3, learning optimal start) needs each room's real WARM-UP speed.
M3 (s02) cannot give it: it was fitted on empty hours where the room was already near its usual temperature,
so the heating hardly had to work. Real recoveries exist in the data (Monday mornings, after Christmas,
mornings after night setback). This script finds and measures them. Nothing in data/ is written.

Definitions
-----------
    temp_in_c, temp_out_c, is_empty, hour_utc: as in s01/s02 (temp_in_c = sensor_hourly.temp_last,
        is_empty = any_occupied FALSE and n_slots_known = 12, join on hour_utc = KNMI hour_start_utc).
    is_occupied = occupancy_hourly.any_occupied = TRUE
    heating season = local months Oct..Mar

    comfort_c (decision b) = median temp_in_c over the room's OCCUPIED heating-season hours in the TRAIN months.
        comfort_source = 'train'. If the room has fewer than MIN_COMFORT_H such hours, the test months are used
        instead and comfort_source = 'test' (flagged, so it can be filtered).

    Warm-up episode (heating season, consecutive hours only):
        start  hour i with temp_in_c(i) <= comfort_c - START_BELOW_C, that is a local low
               (temp_in_c(i) <= temp_in_c(i-1)) and is followed by a rise (temp_in_c(i+1) > temp_in_c(i))
        extend hour by hour (max MAX_EPISODE_H) while new highs are reached; stop when
               temp_in_c >= comfort_c - REACHED_C, or no new high for STALL_H hours
        end    the hour of the highest temperature reached
        kept   if rise = end - start >= MIN_RISE_C and duration >= MIN_DURATION_H hours
    Per episode:
        rate_mean_c_per_h   rise / duration
        rate_first2h_c_per_h (temp_in_c(i+2) - temp_in_c(i)) / 2
        hours_to_comfort_minus_0_5   first hour reaching comfort_c - 0.5, empty if not reached
        all_empty           every hour of the episode is_empty (clean heating: no body heat)
        tag                 after_xmas (start in the first 3 days after a break), after_weekend (Monday before
                            12:00 local), ordinary
    Train and test are kept apart (split of the start hour):
        test  -> the "real world" (plant) of the simulation
        train -> what the learner / LLM planner may know in advance

Inputs (read only)
------------------
    data/clean/sensor_hourly.parquet, data/derived/occupancy_hourly.parquet,
    data/external/knmi/knmi_290_hourly.parquet

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s04_recoveries.csv     one row per warm-up episode
    s04_room_warmup.csv    one row per sensor x split: comfort_c, episode counts, warm-up speed statistics
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

HEATING_MONTHS = {10, 11, 12, 1, 2, 3}
BREAK_ENDS = ["2025-01-05", "2026-01-04"]      # last day of each Christmas break (Amsterdam)
MIN_COMFORT_H = 50
START_BELOW_C = 1.0
REACHED_C = 0.3
MAX_EPISODE_H = 12
STALL_H = 2
MIN_RISE_C = 1.0
MIN_DURATION_H = 2
OUT = Path("analysis/sim/out")
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
hourly = con.execute("""
    SELECT h.sensor, h.family, h.hour_utc, h.split, h.local_date, h.local_hour, h.local_weekday,
           month(h.hour_local)                                              AS local_month,
           CASE WHEN h.n_temp > 0 THEN h.temp_last END                      AS temp_in_c,
           w.temp_out_c,
           coalesce(o.any_occupied = FALSE AND o.n_slots_known = 12, FALSE) AS is_empty,
           coalesce(o.any_occupied, FALSE)                                  AS is_occupied
    FROM 'data/clean/sensor_hourly.parquet' h
    JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc
    WHERE h.family IN ('Elsys', 'RN2483')
    ORDER BY h.sensor, h.hour_utc
""").df()
hourly["hour_utc"] = pd.to_datetime(hourly.hour_utc, utc=True)
hourly["local_date"] = pd.to_datetime(hourly.local_date)
hourly["heating"] = hourly.local_month.isin(HEATING_MONTHS)
after_xmas_days = set()
for d in BREAK_ENDS:
    after_xmas_days |= {pd.Timestamp(d) + pd.Timedelta(days=k) for k in (1, 2, 3)}
print(f"hourly rows {len(hourly):,}, sensors {hourly.sensor.nunique()}")

episodes, rooms = [], []
for sensor, g in hourly.groupby("sensor", sort=False):
    g = g.reset_index(drop=True)
    fam = g.family.iloc[0]
    occ_heat = g[g.heating & g.is_occupied & g.temp_in_c.notna()]
    comfort_src = "train"
    base = occ_heat[occ_heat.split == "train"]
    if len(base) < MIN_COMFORT_H:
        base, comfort_src = occ_heat[occ_heat.split == "test"], "test"
    if len(base) < MIN_COMFORT_H:
        rooms.append({"sensor": sensor, "family": fam, "split": None, "comfort_c": np.nan,
                      "comfort_source": "none", "n_episodes": 0})
        continue
    comfort = float(base.temp_in_c.median())

    T = g.temp_in_c.to_numpy(float)
    consecutive = np.append(g.hour_utc.diff().iloc[1:].to_numpy() == np.timedelta64(1, "h"), False)  # i -> i+1
    # plain arrays once per sensor (fast, and the same style a C/C++ port would use)
    heating = g.heating.to_numpy(bool)
    is_empty = g.is_empty.to_numpy(bool)
    is_occupied = g.is_occupied.to_numpy(bool)
    t_out = g.temp_out_c.to_numpy(float)
    l_hour = g.local_hour.to_numpy(int)
    l_wday = g.local_weekday.to_numpy(int)
    l_date = g.local_date.to_numpy()
    split_arr = g.split.to_numpy()
    hour_arr = g.hour_utc.dt.tz_convert(None).to_numpy()   # naive datetime64, values are UTC
    xmas_days = np.array(sorted(after_xmas_days), dtype="datetime64[ns]")
    i, n = 1, len(g)
    while i < n - 2:
        if not (heating[i] and np.isfinite(T[i]) and T[i] <= comfort - START_BELOW_C
                and consecutive[i - 1] and consecutive[i] and np.isfinite(T[i - 1]) and np.isfinite(T[i + 1])
                and T[i] <= T[i - 1] and T[i + 1] > T[i]):
            i += 1
            continue
        best_j, best_t, stall, j = i, T[i], 0, i
        while j + 1 < n and consecutive[j] and np.isfinite(T[j + 1]) and (j + 1 - i) <= MAX_EPISODE_H:
            j += 1
            if T[j] > best_t:
                best_j, best_t, stall = j, T[j], 0
            else:
                stall += 1
            if best_t >= comfort - REACHED_C or stall >= STALL_H:
                break
        rise, dur = best_t - T[i], best_j - i
        if rise >= MIN_RISE_C and dur >= MIN_DURATION_H:
            seg = slice(i, best_j + 1)
            reach = np.flatnonzero(T[i:best_j + 1] >= comfort - 0.5)
            tag = ("after_xmas" if l_date[i] in xmas_days
                   else "after_weekend" if (l_wday[i] == 1 and l_hour[i] < 12)
                   else "ordinary")
            episodes.append({
                "sensor": sensor, "family": fam, "split": split_arr[i], "start_utc": pd.Timestamp(hour_arr[i], tz="UTC"),
                "start_local_hour": int(l_hour[i]), "start_local_weekday": int(l_wday[i]),
                "tag": tag, "comfort_c": round(comfort, 2), "temp_in_start_c": T[i], "temp_in_end_c": best_t,
                "below_comfort_at_start_c": round(comfort - T[i], 2), "rise_c": round(rise, 2), "hours": dur,
                "rate_mean_c_per_h": round(rise / dur, 3),
                "rate_first2h_c_per_h": round((T[i + 2] - T[i]) / 2, 3) if np.isfinite(T[i + 2]) else np.nan,
                "hours_to_comfort_minus_0_5": int(reach[0]) if len(reach) else np.nan,
                "temp_out_mean_c": round(float(np.nanmean(t_out[seg])), 2),
                "all_empty": bool(is_empty[seg].all()),
                "any_occupied": bool(is_occupied[seg].any())})
            i = best_j + 1
        else:
            i += 1

    ep = pd.DataFrame([e for e in episodes if e["sensor"] == sensor])
    for split in ["train", "test"]:
        e = ep[ep.split == split] if len(ep) else ep
        clean = e[e.all_empty] if len(e) else e
        row = {"sensor": sensor, "family": fam, "split": split, "comfort_c": round(comfort, 2),
               "comfort_source": comfort_src, "n_occupied_heating_hours_used": len(base),
               "n_episodes": len(e), "n_episodes_all_empty": len(clean)}
        if len(clean):
            r = clean.rate_mean_c_per_h
            row.update({"rate_median_c_per_h": round(r.median(), 3), "rate_p10_c_per_h": round(r.quantile(.1), 3),
                        "rate_p90_c_per_h": round(r.quantile(.9), 3),
                        "rate_first2h_median_c_per_h": round(clean.rate_first2h_c_per_h.median(), 3),
                        "hours_to_comfort_median": clean.hours_to_comfort_minus_0_5.median(),
                        "share_reached_comfort": round(clean.hours_to_comfort_minus_0_5.notna().mean(), 3),
                        "start_hour_median_local": clean.start_local_hour.median()})
            if len(clean) >= 5 and clean.temp_out_mean_c.nunique() > 1:
                slope = np.polyfit(clean.temp_out_mean_c, clean.rate_mean_c_per_h, 1)[0]
                row["rate_change_per_c_outdoor"] = round(float(slope), 4)
        rooms.append(row)
    print(f"  {sensor} ({fam}) comfort {comfort:5.2f} °C ({comfort_src})  episodes {len(ep):4d}", flush=True)

ep = pd.DataFrame(episodes); ep.to_csv(OUT / "s04_recoveries.csv", index=False)
rm = pd.DataFrame(rooms); rm.to_csv(OUT / "s04_room_warmup.csv", index=False)

print("\n=== comfort temperature (decision b) per family ===")
c = rm.drop_duplicates("sensor")
print(c.groupby(["family", "comfort_source"]).comfort_c.describe(percentiles=[.1, .5, .9]).round(2).to_string())
print("\n=== warm-up episodes by split x family x tag ===")
print(ep.groupby(["split", "family", "tag"]).agg(
    episodes=("sensor", "size"), rooms=("sensor", "nunique"), all_empty=("all_empty", "sum"),
    below_comfort_start_c=("below_comfort_at_start_c", "median"), rise_c=("rise_c", "median"),
    hours=("hours", "median"), rate_c_per_h=("rate_mean_c_per_h", "median"),
    rate_first2h=("rate_first2h_c_per_h", "median"),
    reached_comfort=("hours_to_comfort_minus_0_5", lambda s: round(s.notna().mean(), 3)),
    start_hour=("start_local_hour", "median"), temp_out_c=("temp_out_mean_c", "median")).round(3).to_string())
print("\n=== per room (all-empty episodes only), distribution over rooms ===")
print(rm[rm.n_episodes_all_empty > 0].groupby(["split", "family"]).agg(
    rooms=("sensor", "size"), episodes_median=("n_episodes_all_empty", "median"),
    rate_median=("rate_median_c_per_h", "median"), rate_room_p10=("rate_median_c_per_h", lambda s: s.quantile(.1)),
    rate_room_p90=("rate_median_c_per_h", lambda s: s.quantile(.9)),
    hours_to_comfort=("hours_to_comfort_median", "median"), reached=("share_reached_comfort", "median"),
    start_hour=("start_hour_median_local", "median"),
    rate_change_per_c_outdoor=("rate_change_per_c_outdoor", "median")).round(3).to_string())
print(f"\nwritten: {OUT / 's04_recoveries.csv'}, {OUT / 's04_room_warmup.csv'}")

"""Simulation step s07b (read-only check): why is tau so much larger for long cool-downs, and which rooms
have suspiciously high tau? Also writes the PESSIMISTIC tau for the simulation's three-case band.

Why
---
s07 found that tau grows with the length of the cool-down: 12-24 h stretches have a median of ~200 h, while
25-48 h give ~460 h and 49-96 h ~1,190 h. Two explanations are possible, and they lead to different models:
    (a) heating still partly on during long empty periods  -> the short-stretch tau is the real free cooling,
        and the long-stretch tau is NOT a property of the building
    (b) two time constants (room air cools fast, then the heavy building mass slows the cooling)
        -> a single tau of ~200 h overstates multi-day savings
This script looks at the shape of the long curves to see which explanation the data points to. It does not
change any earlier output and excludes nothing; suspicious rooms are only flagged.

Checks
------
    1  Refit the long free-cooling stretches (>= 25 h) in two halves, with the SAME method and grid as s02:
           tau_first24_h   first 24 hours of the stretch
           tau_rest_h      hour 24 to the end, starting from the measured temperature at hour 24
       Reading: tau_first24 close to the short-stretch median (~200 h) and tau_rest much larger -> the cooling
       slows down over time (both (a) and (b) do that, so check 2 is needed to tell them apart).
    2  Signs of heating inside the long stretches: "clear rises" = indoor temperature up by >= 0.2 °C in one
       hour (twice the 0.1 °C sensor resolution). The room is empty (all 12 slots known and unoccupied), so a
       rise needs a heat source: heating or sun. A building's thermal mass can slow cooling, but it cannot make
       an empty room warmer. Rises at night (solar_wm2 = 0) cannot be the sun.
       Reading: many night-time rises, clustered at the same local hours -> heating schedule (a).
                no rises and a smooth flattening curve -> thermal mass (b) more likely.
    3  Rooms with a high conservative tau (tau_cons_h > HIGH_TAU_H from s07): how long are their stretches,
       and is the temperature signal "stuck"? share_unchanged_steps = share of consecutive heating-season
       hours with the same indoor temperature (fleet median shown for comparison).
    4  Pessimistic tau (decision 2026-11-23, three-case band): family median of free-cooling stretches >= 25 h,
       used only for MULTI-DAY setbacks in the simulation. The room's own long-stretch median is shown for
       information when it has >= MIN_STRETCHES long stretches.

Inputs (read only)
------------------
    analysis/sim/out/s02_decay_stretches.csv, analysis/sim/out/s07_room_tau.csv, data/derived/sensor_map.csv,
    data/clean/sensor_hourly.parquet, data/external/knmi/knmi_290_hourly.parquet

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s07b_long_stretches.csv   one row per long free-cooling stretch:
        sensor, room_id, family, start_utc, hours, is_xmas, tau_h (s02), tau_first24_h, tau_rest_h,
        n_clear_rises, n_clear_rises_night, rise_local_hours (e.g. "5;6;6"), max_rise_c
    s07b_room_tau_check.csv   one row per room:
        room_id, family, tau_cons_h, tau_opt_h (both s07), tau_short_h (median of 12-24 h stretches, >= 3),
        n_long, tau_long_h (median of >= 25 h stretches, >= 3), tau_pess_h (family value, check 4),
        share_unchanged_steps, flag_high_tau
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
TAU_GRID = np.geomspace(2, 5000, 300)   # same grid as s02
LONG_H, FIRST_H = 25, 24
CLEAR_RISE_C = 0.2
HIGH_TAU_H = 500
MIN_STRETCHES = 3
HEATING_MONTHS = (10, 11, 12, 1, 2, 3)


def decay_fit(t_in, t_out):
    """Copied unchanged from s02: fit tau to a whole cool-down curve by simulating it for every tau on the grid."""
    k = 1 - np.exp(-1 / TAU_GRID)
    T = np.full(len(TAU_GRID), t_in[0])
    sse = np.zeros(len(TAU_GRID))
    for j in range(1, len(t_in)):
        T = T - k * (T - t_out[j - 1])
        sse += (T - t_in[j]) ** 2
    i = int(np.argmin(sse))
    return TAU_GRID[i], float(np.sqrt(sse[i] / (len(t_in) - 1))), i in (0, len(TAU_GRID) - 1)


# ---------------------------------------------------------------- load (read only)
s = pd.read_csv(OUT / "s02_decay_stretches.csv", parse_dates=["start_utc"])
m = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
s = s.merge(m, on="sensor", how="left")
s["room_id"] = s.room_id.fillna(s.sensor)
f = s[s.free_cooling.astype(bool)].copy()
f["is_xmas"] = f["break"].notna() & (f["break"].astype(str).str.len() > 0)
tau7 = pd.read_csv(OUT / "s07_room_tau.csv")

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
hourly = con.execute(f"""
    SELECT h.sensor, h.hour_utc, h.local_hour, month(h.hour_local) AS local_month,
           CASE WHEN h.n_temp > 0 THEN h.temp_last END AS temp_in_c, w.temp_out_c, w.solar_wm2
    FROM 'data/clean/sensor_hourly.parquet' h
    JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc
    WHERE h.family IN ('Elsys', 'RN2483')
    ORDER BY h.sensor, h.hour_utc
""").df()
hourly["hour_utc"] = pd.to_datetime(hourly.hour_utc, utc=True)
by_sensor = {k: g.set_index("hour_utc") for k, g in hourly.groupby("sensor")}
print(f"free-cooling stretches: {len(f)}, of which >= {LONG_H} h: {(f.hours >= LONG_H).sum()}")

# ---------------------------------------------------------------- checks 1 and 2: long stretches
rows, n_mismatch = [], 0
for r in f[f.hours >= LONG_H].itertuples():
    g = by_sensor[r.sensor]
    idx = pd.date_range(r.start_utc, periods=r.hours, freq="h")
    seg = g.reindex(idx)
    ti, to = seg.temp_in_c.to_numpy(float), seg.temp_out_c.to_numpy(float)
    if np.isnan(ti).any():          # s02 stretches are consecutive hours with temperature; this should not happen
        n_mismatch += 1
        continue
    tau_all, _, _ = decay_fit(ti, to)
    if abs(tau_all - r.tau_h) > 0.05 * r.tau_h:   # rebuilt curve must reproduce s02's tau
        n_mismatch += 1
    tau1, _, _ = decay_fit(ti[:FIRST_H], to[:FIRST_H])
    tau2, _, _ = decay_fit(ti[FIRST_H - 1:], to[FIRST_H - 1:])
    d = np.diff(ti)
    rise = d >= CLEAR_RISE_C - 1e-9
    night = seg.solar_wm2.to_numpy(float)[1:] == 0
    hours_of_rise = seg.local_hour.to_numpy()[1:][rise]
    rows.append({"sensor": r.sensor, "room_id": r.room_id, "family": r.family, "start_utc": r.start_utc,
                 "hours": r.hours, "is_xmas": r.is_xmas, "tau_h": r.tau_h,
                 "tau_first24_h": round(tau1, 1), "tau_rest_h": round(tau2, 1),
                 "n_clear_rises": int(rise.sum()), "n_clear_rises_night": int((rise & night).sum()),
                 "rise_local_hours": ";".join(str(int(h)) for h in hours_of_rise),
                 "max_rise_c": round(float(d.max()), 2)})
L = pd.DataFrame(rows)
L.to_csv(OUT / "s07b_long_stretches.csv", index=False)
print(f"rebuilt {len(L)} long stretches; curves that did not reproduce s02's tau (or had gaps): {n_mismatch}")

short = f[f.hours < LONG_H]
print(f"\n=== check 1: refit of long stretches in two parts (median tau, h) ===")
print(f"reference: short stretches (12-24 h) median tau = {short.tau_h.median():.0f} h (n = {len(short)})")
L["rest_over_first"] = L.tau_rest_h / L.tau_first24_h
print(L.groupby(["family", "is_xmas"]).agg(n=("tau_h", "size"), tau_whole=("tau_h", "median"),
                                           tau_first24=("tau_first24_h", "median"),
                                           tau_rest=("tau_rest_h", "median"),
                                           rest_over_first=("rest_over_first", "median")).round(1).to_string())

print(f"\n=== check 2: clear rises (>= {CLEAR_RISE_C} °C in one empty hour) inside long stretches ===")
L["has_rise"] = L.n_clear_rises > 0
L["has_night_rise"] = L.n_clear_rises_night > 0
print(L.groupby(["family", "is_xmas"]).agg(n=("tau_h", "size"), share_with_rise=("has_rise", "mean"),
                                           share_with_night_rise=("has_night_rise", "mean"),
                                           rises_per_stretch=("n_clear_rises", "mean")).round(2).to_string())
print("\ntau of stretches with vs without a night-time rise (median, h):")
print(L.groupby("has_night_rise").agg(n=("tau_h", "size"), tau_whole=("tau_h", "median"),
                                      tau_first24=("tau_first24_h", "median"),
                                      tau_rest=("tau_rest_h", "median")).round(1).to_string())
hrs = pd.Series([int(h) for v in L.rise_local_hours if v for h in v.split(";")], dtype=int)
print("\nlocal hour of clear rises (count) - a heating schedule shows up as a peak at fixed hours:")
print(hrs.value_counts().sort_index().to_string() if len(hrs) else "no rises")

# ---------------------------------------------------------------- check 3: high-tau rooms
heat = hourly[hourly.local_month.isin(HEATING_MONTHS)].copy()
heat["prev"] = heat.groupby("sensor").temp_in_c.shift(1)
heat["prev_t"] = heat.groupby("sensor").hour_utc.shift(1)
step = heat[(heat.hour_utc - heat.prev_t == pd.Timedelta(hours=1)) & heat.temp_in_c.notna() & heat.prev.notna()]
unchanged = (step.temp_in_c == step.prev).groupby(step.sensor).mean().rename("share_unchanged_steps")
unchanged = unchanged.reset_index().merge(m, on="sensor", how="left")
unchanged["room_id"] = unchanged.room_id.fillna(unchanged.sensor)
unchanged = unchanged.groupby("room_id").share_unchanged_steps.mean()

def med_if(x):
    return float(x.median()) if len(x) >= MIN_STRETCHES else np.nan

room = tau7[["room_id", "family", "tau_cons_h", "tau_opt_h"]].copy()
room["tau_short_h"] = room.room_id.map(short.groupby("room_id").tau_h.apply(med_if))
long_f = f[f.hours >= LONG_H]
room["n_long"] = room.room_id.map(long_f.groupby("room_id").size()).fillna(0).astype(int)
room["tau_long_h"] = room.room_id.map(long_f.groupby("room_id").tau_h.apply(med_if))
fam_pess = long_f.groupby("family").tau_h.median()
room["tau_pess_h"] = room.family.map(fam_pess)
room["share_unchanged_steps"] = room.room_id.map(unchanged).round(3)
room["flag_high_tau"] = room.tau_cons_h > HIGH_TAU_H
room = room.round(1)
room.to_csv(OUT / "s07b_room_tau_check.csv", index=False)

print(f"\n=== check 3: rooms with tau_cons_h > {HIGH_TAU_H} h ===")
print(f"fleet median share_unchanged_steps: {room.share_unchanged_steps.median():.3f}")
hi = room[room.flag_high_tau].sort_values("tau_cons_h", ascending=False)
med_hours = f.groupby("room_id").hours.median().rename("median_stretch_h")
print(hi.merge(med_hours, left_on="room_id", right_index=True, how="left").to_string(index=False)
      if len(hi) else "none")

print(f"\n=== check 4: pessimistic tau (family median of free-cooling stretches >= {LONG_H} h) ===")
print(long_f.groupby("family").tau_h.agg(n="size", median="median").round(1).to_string())
print(f"rooms with >= {MIN_STRETCHES} long stretches of their own: {room.tau_long_h.notna().sum()} of {len(room)}")
print(f"\nwritten: {OUT / 's07b_long_stretches.csv'}, {OUT / 's07b_room_tau_check.csv'}")

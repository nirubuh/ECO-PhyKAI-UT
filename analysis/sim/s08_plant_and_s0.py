"""Simulation step s08: room parameters, today's operation (S0) per room-hour, and a check of the setback plant.
Design: analysis/sim/DESIGN-simulation.md (sections 4, 5, 8; decisions D1 and D3 accepted 2026-11-23).

Part A - room parameters (one row per room)
-------------------------------------------
    comfort_c, comfort_source      s04 (room's median occupied heating-season train temperature)
    rate_c_per_h, rate_source      s04 test warm-up speed; family test median if the room has none
    rn2483_rate_flag               RN2483 speeds unstable between train and test (s04 decision)
    tau_opt_h, tau_cons_h          s07 (p25 / median of the room's free-cooling stretches; family if < 3)
    tau_pess_h                     s07b family median of free-cooling stretches >= 25 h (multi-day setbacks only)
    tau_source, flag_high_tau      s07 / s07b
    m3_a, m3_k                     s02 M3 (today's operation, fitted on train empty hours); used ONLY to fill gaps
    flag_m3_k_negative             k < 0 is not physical (room would warm towards a colder outdoors); kept, flagged

Part B - S0 per room-hour, test heating season (2025-10-01 .. 2026-03-04 local)  [decision D1]
-------------------------------------------------------------------------------
    temp_s0_c   = measured indoor temperature (sensor_hourly.temp_last where n_temp > 0)
                  where missing: M3 run forward from the last measured hour,
                      T(h+1) = T + a*(S(h+1) - T) - k*(T - T_out(h)),
                  S = the room's median TRAIN heating-season empty-hour temperature per (weekday/weekend, hour).
                  A gap before the first measurement starts from S. Rooms without M3 keep the gap empty.
    s0_source   = 'measured' / 'm3_fill' / 'none';  fill_hours = hours since the last measurement (0 if measured)
    occ_any     = hour has >= 1 occupied 5-min slot (single-slot arrival rule; comfort-safe)
    occ_15min   = hour touches a stay of >= 3 consecutive occupied 5-min slots (an unknown slot breaks the run;
                  the heating target, s05b)
    n_slots_known = 5-min slots with known occupancy in the hour (12 = fully known)

Part C - check of the setback plant (out of sample)
---------------------------------------------------
    Replays every TEST free-cooling stretch from s02 with plant.free_cooling_step, using the room's TRAIN-only tau
    (tau_cons_train_h / tau_opt_train_h from s07, so the stretch did not help choose tau; rooms without train
    values are skipped). Reports bias (predicted - measured) and RMSE at 12, 24 and 48 h per family.
    Reading: bias near 0 with tau_cons = the plant reproduces cooling it has not seen; negative bias = plant
    cools too fast (would overstate savings), positive = too slow.
    The same replay on ALL test empty stretches (also those where heating stayed on) shows how much warmer
    today's operation keeps empty rooms than free cooling would: that difference is what a setback can save.

Inputs (read only): data/clean/sensor_hourly.parquet, data/derived/occupancy_hourly.parquet,
    data/derived/occupancy_5min.parquet, data/external/knmi/knmi_290_hourly.parquet, data/derived/sensor_map.csv,
    analysis/sim/out/{s02_room_models, s02_decay_stretches, s04_room_warmup, s07_room_tau, s07b_room_tau_check}.csv
Outputs (new, analysis/sim/out/): s08_room_params.csv, s08_s0_hourly.parquet, s08_plant_check.csv
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from plant import free_cooling_step  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
TEST_START, TEST_END = "2025-10-01", "2026-03-04"          # local dates, test heating season
HEATING_MONTHS = (10, 11, 12, 1, 2, 3)
HORIZONS = [12, 24, 48]
MIN_STAY_SLOTS = 3

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])

# ================================================================ Part A: room parameters
w = pd.read_csv(OUT / "s04_room_warmup.csv")
t7 = pd.read_csv(OUT / "s07_room_tau.csv")
t7b = pd.read_csv(OUT / "s07b_room_tau_check.csv")
m3 = pd.read_csv(OUT / "s02_room_models.csv", usecols=["sensor", "m3_a", "m3_k"]).merge(smap, on="sensor")

p = t7[["room_id", "family", "tau_opt_h", "tau_cons_h", "tau_source", "tau_opt_train_h", "tau_cons_train_h"]]
p = p.merge(t7b[["room_id", "tau_pess_h", "flag_high_tau"]], on="room_id", how="left")
wr = w.merge(smap, on="sensor")
comfort = wr.drop_duplicates("room_id").set_index("room_id")[["comfort_c", "comfort_source"]]
rate_room = wr[wr.split == "test"].set_index("room_id").rate_median_c_per_h
fam_rate = wr[wr.split == "test"].groupby("family").rate_median_c_per_h.median()
p = p.join(comfort, on="room_id")
p["rate_c_per_h"] = p.room_id.map(rate_room)
p["rate_source"] = np.where(p.rate_c_per_h.notna(), "room_test", "family_test_median")
p["rate_c_per_h"] = p.rate_c_per_h.fillna(p.family.map(fam_rate))
p["rn2483_rate_flag"] = p.family == "RN2483"
p = p.merge(m3.drop(columns="sensor"), on="room_id", how="left")
p["flag_m3_k_negative"] = p.m3_k < 0
p.to_csv(OUT / "s08_room_params.csv", index=False)
print(f"=== Part A: {len(p)} rooms ===")
print(p.groupby("family")[["comfort_c", "rate_c_per_h", "tau_opt_h", "tau_cons_h", "tau_pess_h"]]
      .median().round(2).to_string())
print("missing comfort:", p.comfort_c.isna().sum(), "| rate from family:", (p.rate_source != "room_test").sum(),
      "| no M3:", p.m3_a.isna().sum(), "| M3 k < 0 (flagged):", int(p.flag_m3_k_negative.sum()))

# ================================================================ Part B: S0 per room-hour
h = con.execute(f"""
    SELECT h.sensor, h.family, h.hour_utc, h.local_date, h.local_hour, h.local_weekday, h.split,
           month(h.hour_local) AS local_month,
           CASE WHEN h.n_temp > 0 THEN h.temp_last END AS temp_in_c, w.temp_out_c,
           o.any_occupied, o.n_slots_known
    FROM 'data/clean/sensor_hourly.parquet' h
    JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc
    LEFT JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    WHERE h.family IN ('Elsys', 'RN2483')
    ORDER BY h.sensor, h.hour_utc
""").df()
h["hour_utc"] = pd.to_datetime(h.hour_utc, utc=True)
h["local_date"] = pd.to_datetime(h.local_date)
h = h.merge(smap, on="sensor", how="left")
h["room_id"] = h.room_id.fillna(h.sensor)
h["day_type"] = np.where(h.local_weekday >= 6, "weekend", "weekday")

# setpoint profile S from TRAIN heating-season empty hours (as s02)
emp = h[(h.split == "train") & h.local_month.isin(HEATING_MONTHS) & (h.any_occupied == False)  # noqa: E712
        & (h.n_slots_known == 12) & h.temp_in_c.notna()]
prof = emp.groupby(["room_id", "day_type", "local_hour"]).temp_in_c.median().rename("s_profile_c")

# full hourly grid for the test season (sensor_hourly only has hours with messages)
test = h[h.local_date.between(TEST_START, TEST_END)]
grid_start = test.hour_utc.min()
grid_end = test.hour_utc.max()
grid = pd.DataFrame({"hour_utc": pd.date_range(grid_start, grid_end, freq="h")})
knmi = con.execute("SELECT hour_start_utc AS hour_utc, temp_out_c FROM 'data/external/knmi/knmi_290_hourly.parquet'").df()
knmi["hour_utc"] = pd.to_datetime(knmi.hour_utc, utc=True)
grid = grid.merge(knmi, on="hour_utc", how="left")
loc = grid.hour_utc.dt.tz_convert("Europe/Amsterdam")
grid["local_date"] = pd.to_datetime(loc.dt.date)
grid["local_hour"] = loc.dt.hour
grid["local_weekday"] = loc.dt.day_of_week + 1
grid["day_type"] = np.where(grid.local_weekday >= 6, "weekend", "weekday")
grid = grid[grid.local_date.between(TEST_START, TEST_END)]

rooms = p[["room_id", "family", "m3_a", "m3_k"]]
s0 = rooms.merge(grid, how="cross")
s0 = s0.merge(test[["room_id", "hour_utc", "temp_in_c", "any_occupied", "n_slots_known"]],
              on=["room_id", "hour_utc"], how="left")
s0 = s0.join(prof, on=["room_id", "day_type", "local_hour"])

# 15-min stays from the 5-min occupancy (an unknown slot breaks a run)
occ5 = con.execute(f"""
    SELECT o.sensor, o.slot_utc, o.occupied
    FROM 'data/derived/occupancy_5min.parquet' o
    WHERE o.family IN ('Elsys', 'RN2483')
      AND o.slot_utc >= TIMESTAMPTZ '{grid_start}' AND o.slot_utc <= TIMESTAMPTZ '{grid_end}' + INTERVAL 1 HOUR
    ORDER BY o.sensor, o.slot_utc
""").df()
occ5["slot_utc"] = pd.to_datetime(occ5.slot_utc, utc=True)
occ5 = occ5.merge(smap, on="sensor", how="left")
occ5["room_id"] = occ5.room_id.fillna(occ5.sensor)
on = occ5.occupied.astype("boolean").fillna(False).to_numpy(dtype=bool)  # unknown (NA) -> not occupied, breaks a run
new_run = np.r_[True, (on[1:] != on[:-1]) | (occ5.room_id.to_numpy()[1:] != occ5.room_id.to_numpy()[:-1])
                | (occ5.slot_utc.diff().dt.total_seconds().to_numpy()[1:] != 300)]
run_id = np.cumsum(new_run)
run_len = pd.Series(run_id).map(pd.Series(run_id).value_counts()).to_numpy()
occ5["in_stay"] = on & (run_len >= MIN_STAY_SLOTS)
occ5["hour_utc"] = occ5.slot_utc.dt.floor("h")
stay = occ5.groupby(["room_id", "hour_utc"]).in_stay.any().rename("occ_15min")
s0 = s0.join(stay, on=["room_id", "hour_utc"])
s0["occ_any"] = s0.any_occupied.astype("boolean")
s0["occ_15min"] = s0.occ_15min.astype("boolean")
s0.loc[s0.occ_any.isna(), "occ_15min"] = pd.NA

# fill gaps with M3 run forward from the last measurement
s0 = s0.sort_values(["room_id", "hour_utc"]).reset_index(drop=True)
temp_s0 = s0.temp_in_c.to_numpy(float).copy()
source = np.where(np.isfinite(temp_s0), "measured", "none").astype(object)
fill_h = np.zeros(len(s0), dtype=int)
for room, idx in s0.groupby("room_id").indices.items():
    a, k = s0.m3_a.iloc[idx[0]], s0.m3_k.iloc[idx[0]]
    if not np.isfinite(a):
        continue
    S = s0.s_profile_c.to_numpy(float)[idx]
    tout = s0.temp_out_c.to_numpy(float)[idx]
    T, since = np.nan, 0
    for j, i in enumerate(idx):
        if source[i] == "measured":
            T, since = temp_s0[i], 0
            continue
        since += 1
        if not np.isfinite(T):
            T = S[j]
        elif j > 0:
            s_target = S[j] if np.isfinite(S[j]) else T
            T = T + a * (s_target - T) - k * (T - tout[j - 1])
        if np.isfinite(T):
            temp_s0[i], source[i], fill_h[i] = T, "m3_fill", since
s0["temp_s0_c"] = np.round(temp_s0, 3)
s0["s0_source"] = source
s0["fill_hours"] = fill_h
cols = ["room_id", "family", "hour_utc", "local_date", "local_hour", "local_weekday", "temp_out_c", "temp_s0_c",
        "s0_source", "fill_hours", "occ_any", "occ_15min", "n_slots_known"]
s0 = s0[cols]
duckdb.from_df(s0).write_parquet(str(OUT / "s08_s0_hourly.parquet"))

print(f"\n=== Part B: S0, {s0.room_id.nunique()} rooms x {s0.hour_utc.nunique()} hours = {len(s0):,} rows ===")
print(s0.groupby("family").s0_source.value_counts(normalize=True).unstack().round(3).to_string())
print("fill length (h) of m3_fill hours, quantiles 50/90/99:",
      s0.loc[s0.s0_source == "m3_fill", "fill_hours"].quantile([.5, .9, .99]).tolist())
print("occupied hours: occ_any", int(s0.occ_any.sum()), "| occ_15min", int(s0.occ_15min.sum()),
      "| hours with unknown occupancy", int(s0.occ_any.isna().sum()))
gap = (s0.temp_s0_c - s0.temp_out_c)
print(f"S0 sum(T_in - T_out) over the test season: {gap.sum():,.0f} degree-hours "
      f"({gap[s0.s0_source == 'measured'].sum():,.0f} on measured hours)")

# ================================================================ Part C: plant check
st = pd.read_csv(OUT / "s02_decay_stretches.csv", parse_dates=["start_utc"]).merge(smap, on="sensor", how="left")
st["room_id"] = st.room_id.fillna(st.sensor)
st = st[st.split == "test"].merge(p[["room_id", "tau_cons_train_h", "tau_opt_train_h"]], on="room_id")
hh = h.set_index(["sensor", "hour_utc"])[["temp_in_c", "temp_out_c"]]
rows = []
for r in st.itertuples():
    idx = pd.MultiIndex.from_arrays([[r.sensor] * r.hours, pd.date_range(r.start_utc, periods=r.hours, freq="h")])
    seg = hh.reindex(idx)
    ti, to = seg.temp_in_c.to_numpy(float), seg.temp_out_c.to_numpy(float)
    if np.isnan(ti).any():
        continue
    for case, tau in (("tau_cons_train", r.tau_cons_train_h), ("tau_opt_train", r.tau_opt_train_h)):
        if not np.isfinite(tau):
            continue
        T = ti[0]
        for j in range(1, len(ti)):
            T = free_cooling_step(T, to[j - 1], tau)
            if j in HORIZONS:
                rows.append({"room_id": r.room_id, "family": r.family, "free_cooling": r.free_cooling,
                             "case": case, "horizon_h": j, "error_c": T - ti[j]})
chk = pd.DataFrame(rows)
summ = chk.groupby(["free_cooling", "family", "case", "horizon_h"]).error_c.agg(
    n="size", bias_c="mean", rmse_c=lambda e: float(np.sqrt((e ** 2).mean()))).round(3).reset_index()
summ.to_csv(OUT / "s08_plant_check.csv", index=False)
print("\n=== Part C: free-cooling plant on TEST stretches with TRAIN-only tau (error = plant - measured) ===")
print("free_cooling = True: clean cool-downs (plant validity) | False: heating kept the room warmer (saving room)")
print(summ.to_string(index=False))
print(f"\nwritten: s08_room_params.csv, s08_s0_hourly.parquet, s08_plant_check.csv in {OUT}")

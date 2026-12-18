"""Simulation step s02 (read-only exploration): find free-cooling periods, and compare simple physics models.

Why
---
s01 showed that a 1R1C "empty room cools towards outdoors" fit on ALL empty hours mostly fails
(R² ~ 0.01, many k <= 0 or tau > 500 h, tau unstable). Two likely reasons:
  (1) the heating keeps empty rooms at their usual temperature, so they do not cool freely;
  (2) hour-to-hour changes (~0.1 °C) are about the size of the sensors' 0.1 °C resolution, so a regression
      on hourly differences is mostly fitting rounding noise.
This script (a) looks for periods where rooms DID cool freely (Christmas break, long empty stretches), and
(b) compares a few simple physics models that match these two explanations. Nothing is written to data/.

Part 1 - Christmas break check (per sensor)
-------------------------------------------
    Breaks (Amsterdam dates): 2024-12-21 .. 2025-01-05 (train) and 2025-12-20 .. 2026-01-04 (test).
    Per sensor and break: hours, share of empty hours, indoor temp at start / minimum / end, outdoor mean,
    indoor-outdoor gap, share of falling hourly steps (among steps that changed).

Part 2 - decay stretches = classic building-physics "cool-down test"
--------------------------------------------------------------------
    Candidate stretch: >= 12 consecutive EMPTY hours with temp_in_c, in the heating season (Oct-Mar, local),
    starting with temp_in_c - temp_out_c >= 3 °C.
    Fit ONE number per stretch by simulating the whole curve (not hour differences):
        T(j+1) = T(j) - k * (T(j) - temp_out_c(j)),   k = 1 - exp(-1/tau),  T(0) = measured start
        tau chosen from 300 values 2..5000 h (log-spaced) that minimise the curve's RMSE.
    Whole-curve fitting is robust to the 0.1 °C rounding because the drop over many hours is much larger.
    free_cooling = drop (start - end) >= 0.5 °C AND >= 60 % of changing steps fall AND tau not at the grid edge
                   AND curve RMSE <= 0.3 °C.

Part 3 - simple physics models, compared by free-run on TEST heating-season empty stretches
-------------------------------------------------------------------------------------------
    persistence  T stays at its start value (baseline)
    M1  1R1C free cooling, s01 variant A parameters (k, gain) where fit_ok
    M2  controlled room: relaxes towards the room's usual empty-hour temperature ("setpoint profile")
            T(j+1) = T(j) + a * (S(j+1) - T(j))
        S = median train heating-season empty-hour temp_in_c per (weekday/weekend, local hour).
        Physics: a thermostat-controlled zone behaves like a first-order system around its setpoint.
    M3  controlled room + envelope loss:  T(j+1) = T(j) + a*(S(j+1) - T(j)) - k*(T(j) - temp_out_c(j))
        (M3 nests M1 and M2: k ~ 0 means the heating fully compensates heat loss.)
    M6  free cooling with tau from the TRAIN decay stretches (median tau of the room's free_cooling stretches)
            T(j+1) = T(j) - k6 * (T(j) - temp_out_c(j))
    a, k for M2/M3: least squares on TRAIN heating-season empty hour pairs (same pair rules as s01).
    Horizons 1, 3, 6, 12, 24, 48 h; rmse_c and bias_c (= predicted - measured; negative = too cold).
    Also reported separately for stretches that start in the 2025 Christmas break.

    Role in the simulation (later): M2/M3 describe TODAY's operation (scenario S0); M6 describes how a room
    cools when the heating is set back (scenario S1). M6 is only trustworthy if Part 2 finds free cooling.

Column-name map: as in s01 (temp_in_c = sensor_hourly.temp_last, temp_out_c / solar_wm2 from KNMI,
join on hour_utc = hour_start_utc, is_empty = any_occupied FALSE and n_slots_known = 12). Local columns
(local_date, local_hour, local_weekday) are used only to define Christmas, heating season and day type.

Inputs (read only)
------------------
    data/clean/sensor_hourly.parquet, data/derived/occupancy_hourly.parquet,
    data/external/knmi/knmi_290_hourly.parquet, data/derived/room_thermal_params.parquet (s01, variant A)

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s02_christmas_rooms.csv    per sensor x break
    s02_decay_stretches.csv    per candidate decay stretch (sensor, start, hours, drop, tau, rmse, free_cooling)
    s02_room_models.csv        per sensor: tau_decay train/test, M2 a, M3 a and k, pair counts
    s02_freerun_eval.csv       per sensor x model x subset x horizon: n, rmse_c, bias_c
    s02_summary.csv            per model x subset x horizon: rooms, median rmse_c / bias_c, rooms beating persistence
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

HEATING_MONTHS = {10, 11, 12, 1, 2, 3}
BREAKS = {"xmas_2024": ("2024-12-21", "2025-01-05"), "xmas_2025": ("2025-12-20", "2026-01-04")}
MIN_DECAY_H, MIN_START_GAP_C = 12, 3.0
TAU_GRID = np.geomspace(2, 5000, 300)
HORIZONS = [1, 3, 6, 12, 24, 48]
MIN_PAIRS = 100
OUT = Path("analysis/sim/out")
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---------------------------------------------------------------- load (read only)
hourly = con.execute("""
    SELECT h.sensor, h.family, h.hour_utc, h.split, h.local_date, h.local_hour, h.local_weekday,
           month(h.hour_local)                                              AS local_month,
           CASE WHEN h.n_temp > 0 THEN h.temp_last END                      AS temp_in_c,
           w.temp_out_c, w.solar_wm2,
           coalesce(o.any_occupied = FALSE AND o.n_slots_known = 12, FALSE) AS is_empty
    FROM 'data/clean/sensor_hourly.parquet' h
    JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc
    WHERE h.family IN ('Elsys', 'RN2483')
    ORDER BY h.sensor, h.hour_utc
""").df()
hourly["hour_utc"] = pd.to_datetime(hourly.hour_utc, utc=True)
hourly["local_date"] = pd.to_datetime(hourly.local_date)
hourly["heating"] = hourly.local_month.isin(HEATING_MONTHS)
hourly["day_type"] = np.where(hourly.local_weekday >= 6, "weekend", "weekday")
hourly["break"] = None
for name, (a, b) in BREAKS.items():
    hourly.loc[hourly.local_date.between(a, b), "break"] = name
m1 = con.execute("""SELECT sensor, k_per_h, gain_c_per_h FROM 'data/derived/room_thermal_params.parquet'
                    WHERE variant = 'A' AND fit_ok""").df().set_index("sensor")
print(f"hourly rows {len(hourly):,}, sensors {hourly.sensor.nunique()}, s01 M1 fits usable: {len(m1)}")


# ---------------------------------------------------------------- helpers
def stretches(g):
    """Runs of consecutive empty hours with temp_in_c -> list of positional index arrays (len >= 2)."""
    usable = g.is_empty & g.temp_in_c.notna()
    new_run = ~usable | (g.hour_utc.diff() != pd.Timedelta(hours=1)) | ~usable.shift(1, fill_value=False)
    run_id = new_run.cumsum()
    return [idx.to_numpy() for _, idx in g[usable].groupby(run_id[usable]).groups.items() if len(idx) >= 2]


def decay_fit(t_in, t_out):
    """Fit tau to a whole cool-down curve by simulating it for every tau on the grid (vectorised)."""
    k = 1 - np.exp(-1 / TAU_GRID)
    T = np.full(len(TAU_GRID), t_in[0])
    sse = np.zeros(len(TAU_GRID))
    for j in range(1, len(t_in)):
        T = T - k * (T - t_out[j - 1])
        sse += (T - t_in[j]) ** 2
    i = int(np.argmin(sse))
    return TAU_GRID[i], float(np.sqrt(sse[i] / (len(t_in) - 1))), i in (0, len(TAU_GRID) - 1)


def lstsq(X, y):
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return coef


# ---------------------------------------------------------------- per sensor
xmas_rows, decay_rows, model_rows, evals = [], [], [], []
for sensor, g in hourly.groupby("sensor", sort=False):
    g = g.reset_index(drop=True)
    fam = g.family.iloc[0]
    t_in, t_out = g.temp_in_c.to_numpy(float), g.temp_out_c.to_numpy(float)

    # Part 1: Christmas
    for name in BREAKS:
        b = g[g["break"] == name]
        if b.temp_in_c.notna().sum() < 24:
            continue
        d = b.temp_in_c.diff()
        changed = d[d.notna() & (d != 0)]
        bt = b.dropna(subset=["temp_in_c"])
        xmas_rows.append({"sensor": sensor, "family": fam, "break": name, "hours_with_temp": len(bt),
                          "empty_share": round(b.is_empty.mean(), 3),
                          "temp_in_start_c": bt.temp_in_c.iloc[0], "temp_in_min_c": bt.temp_in_c.min(),
                          "temp_in_end_c": bt.temp_in_c.iloc[-1], "temp_in_mean_c": round(bt.temp_in_c.mean(), 2),
                          "temp_out_mean_c": round(bt.temp_out_c.mean(), 2),
                          "gap_mean_c": round((bt.temp_in_c - bt.temp_out_c).mean(), 2),
                          "falling_share_of_changes": round((changed < 0).mean(), 3) if len(changed) else np.nan})

    # Part 2: decay stretches
    runs = stretches(g)
    taus_train, taus_test = [], []
    for rows in runs:
        r0 = rows[0]
        if len(rows) < MIN_DECAY_H or not g.heating.iloc[r0] or t_in[r0] - t_out[r0] < MIN_START_GAP_C:
            continue
        ti, to = t_in[rows], t_out[rows]
        tau, rmse, at_edge = decay_fit(ti, to)
        d = np.diff(ti)
        ch = d[d != 0]
        falling = float((ch < 0).mean()) if len(ch) else 0.0
        drop = float(ti[0] - ti[-1])
        free = drop >= 0.5 and falling >= 0.6 and not at_edge and rmse <= 0.3
        split = g.split.iloc[r0]
        decay_rows.append({"sensor": sensor, "family": fam, "split": split, "start_utc": g.hour_utc.iloc[r0],
                           "break": g["break"].iloc[r0], "hours": len(rows), "temp_in_start_c": ti[0],
                           "temp_in_end_c": ti[-1], "drop_c": round(drop, 2),
                           "start_gap_c": round(ti[0] - to[0], 2), "falling_share_of_changes": round(falling, 3),
                           "tau_h": round(tau, 1), "curve_rmse_c": round(rmse, 3), "tau_at_grid_edge": at_edge,
                           "free_cooling": free})
        if free:
            (taus_train if split == "train" else taus_test).append(tau)
    tau_decay = float(np.median(taus_train)) if taus_train else np.nan

    # Part 3: setpoint profile and M2 / M3 fits on TRAIN heating-season empty pairs
    trh = g[(g.split == "train") & g.heating & g.is_empty & g.temp_in_c.notna()]
    prof = trh.groupby(["day_type", "local_hour"]).temp_in_c.median()
    S = pd.MultiIndex.from_arrays([g.day_type, g.local_hour]).map(lambda kx: prof.get(kx, np.nan)).to_numpy(float) \
        if len(prof) else np.full(len(g), np.nan)
    nxt = g.shift(-1)
    ok = ((nxt.hour_utc - g.hour_utc) == pd.Timedelta(hours=1)) & g.is_empty & nxt.is_empty.astype(bool) \
        & g.temp_in_c.notna() & nxt.temp_in_c.notna()
    S_next = np.append(S[1:], np.nan)
    pair = ok.fillna(False).to_numpy(bool) & (g.split == "train").to_numpy() & g.heating.to_numpy() & np.isfinite(S_next)
    y = (nxt.temp_in_c - g.temp_in_c).to_numpy(float)[pair]
    gap_s = (S_next - t_in)[pair]
    gap_o = (t_in - t_out)[pair]
    a2 = a3 = k3 = np.nan
    if pair.sum() >= MIN_PAIRS:
        a2 = float(lstsq(gap_s[:, None], y)[0])
        a3, k3 = lstsq(np.column_stack([gap_s, -gap_o]), y)
    model_rows.append({"sensor": sensor, "family": fam, "n_decay_free_train": len(taus_train),
                       "n_decay_free_test": len(taus_test), "tau_decay_train_h": tau_decay,
                       "tau_decay_test_h": float(np.median(taus_test)) if taus_test else np.nan,
                       "n_pairs_train_heating": int(pair.sum()), "m2_a": a2, "m3_a": a3, "m3_k": k3,
                       "m1_available": sensor in m1.index})

    # free-run on TEST heating-season stretches
    models = {"persistence": None}
    if sensor in m1.index:
        models["M1"] = (m1.loc[sensor, "k_per_h"], m1.loc[sensor, "gain_c_per_h"])
    if np.isfinite(a2):
        models["M2"] = a2
        models["M3"] = (a3, k3)
    if np.isfinite(tau_decay):
        models["M6"] = 1 - np.exp(-1 / tau_decay)
    for rows in runs:
        r0 = rows[0]
        if g.split.iloc[r0] != "test" or not g.heating.iloc[r0]:
            continue
        subset = "xmas_2025" if g["break"].iloc[r0] == "xmas_2025" else "other"
        for name, p in models.items():
            T = t_in[r0]
            for j in range(1, min(len(rows), max(HORIZONS) + 1)):
                prev, cur = rows[j - 1], rows[j]
                if name == "M1":
                    T = T - p[0] * (T - t_out[prev]) + p[1]
                elif name == "M2":
                    T = T + p * (S[cur] - T) if np.isfinite(S[cur]) else T
                elif name == "M3":
                    T = T + (p[0] * (S[cur] - T) if np.isfinite(S[cur]) else 0) - p[1] * (T - t_out[prev])
                elif name == "M6":
                    T = T - p * (T - t_out[prev])
                if j in HORIZONS:
                    evals.append({"sensor": sensor, "family": fam, "model": name, "subset": subset,
                                  "horizon_h": j, "err": T - t_in[cur]})
    print(f"  {sensor} ({fam}) decay candidates {sum(1 for d in decay_rows if d['sensor'] == sensor):4d}  "
          f"free-cooling train/test {len(taus_train):3d}/{len(taus_test):3d}  models {list(models)}", flush=True)

# ---------------------------------------------------------------- write + print
xm = pd.DataFrame(xmas_rows); xm.to_csv(OUT / "s02_christmas_rooms.csv", index=False)
dc = pd.DataFrame(decay_rows); dc.to_csv(OUT / "s02_decay_stretches.csv", index=False)
rm = pd.DataFrame(model_rows); rm.to_csv(OUT / "s02_room_models.csv", index=False)
ev = pd.DataFrame(evals)
per = (ev.groupby(["sensor", "family", "model", "subset", "horizon_h"]).err
         .agg(n_stretches="size", rmse_c=lambda e: float(np.sqrt((e ** 2).mean())), bias_c="mean").reset_index())
per.to_csv(OUT / "s02_freerun_eval.csv", index=False)
wide = per.pivot_table(index=["sensor", "subset", "horizon_h"], columns="model", values="rmse_c")
summ = (per.groupby(["model", "subset", "horizon_h"])
           .agg(rooms=("sensor", "nunique"), stretches=("n_stretches", "sum"),
                median_rmse_c=("rmse_c", "median"), median_bias_c=("bias_c", "median")).reset_index())
beats = []
for (subset, H), w in wide.groupby(level=["subset", "horizon_h"]):
    for mdl in [c for c in w.columns if c != "persistence"]:
        both = w[[mdl, "persistence"]].dropna()
        beats.append({"model": mdl, "subset": subset, "horizon_h": H,
                      "rooms_better_than_persistence": int((both[mdl] < both["persistence"]).sum())})
summ = summ.merge(pd.DataFrame(beats), on=["model", "subset", "horizon_h"], how="left")
summ.to_csv(OUT / "s02_summary.csv", index=False)

print("\n=== Part 1: Christmas breaks (median over sensors) ===")
print(xm.groupby(["break", "family"]).agg(
    sensors=("sensor", "size"), empty_share=("empty_share", "median"),
    temp_in_start=("temp_in_start_c", "median"), temp_in_min=("temp_in_min_c", "median"),
    temp_in_end=("temp_in_end_c", "median"), temp_out_mean=("temp_out_mean_c", "median"),
    gap_mean=("gap_mean_c", "median"), falling_share=("falling_share_of_changes", "median")).round(2).to_string())
print("\n=== Part 2: decay stretches (heating season, >= 12 h empty, start gap >= 3 °C) ===")
print(dc.groupby(["split", "family"]).agg(
    candidates=("sensor", "size"), sensors=("sensor", "nunique"), free_cooling=("free_cooling", "sum"),
    median_hours=("hours", "median"), median_drop_c=("drop_c", "median"),
    tau_free_median_h=("tau_h", lambda s: s[dc.loc[s.index, "free_cooling"]].median()),
    tau_free_p10_h=("tau_h", lambda s: s[dc.loc[s.index, "free_cooling"]].quantile(.1)),
    tau_free_p90_h=("tau_h", lambda s: s[dc.loc[s.index, "free_cooling"]].quantile(.9))).round(2).to_string())
print("\n=== Part 2: rooms with free-cooling tau ===")
print(rm.groupby("family").agg(sensors=("sensor", "size"),
                              with_train_tau=("tau_decay_train_h", lambda s: s.notna().sum()),
                              with_test_tau=("tau_decay_test_h", lambda s: s.notna().sum()),
                              tau_train_median_h=("tau_decay_train_h", "median"),
                              tau_test_median_h=("tau_decay_test_h", "median"),
                              m2_a_median=("m2_a", "median"), m3_a_median=("m3_a", "median"),
                              m3_k_median=("m3_k", "median")).round(4).to_string())
print("\n=== Part 3: free-run on TEST heating-season empty stretches (median over rooms) ===")
print(summ.sort_values(["subset", "horizon_h", "model"]).round(3).to_string(index=False))
print(f"\nwritten to {OUT}: s02_christmas_rooms.csv, s02_decay_stretches.csv, s02_room_models.csv, "
      f"s02_freerun_eval.csv, s02_summary.csv")

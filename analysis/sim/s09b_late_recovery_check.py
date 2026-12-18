"""Check s09b: why do even the oracle's plans give 'late recovery' comfort hours? (read-only check of s09)

Question
--------
s09 v1 (central tau) counted 1,528 extra 'occupied on setback' hours for the ORACLE planner, which knows every day's use
and arrival. Suspected cause: the plant never lets a room be warmer than today (T_S1 <= S0). During the warm-up
before the arrival, today's room (S0) is often still cool, so the cap holds the simulated room down; when today's
heating then jumps at the arrival hour, the simulated room trails behind at its warm-up speed and counts as 'late'.

Method (inputs are only read; nothing in s08/s09 changes)
------
    inputs   s08_s0_hourly.parquet (S0, measured flag, occ_15min), s09_hourly_central.parquet (T_S1, mode),
             s08_room_params.csv (comfort_c) for the planners 'oracle' and 'C2_rule', central tau case
    extra cold hour   occ_15min & measured & T_S1 < comfort - 0.5 & S0 >= comfort - 0.5  (the same rule as s09)
    cause of each extra cold hour:
      A  cap_held     mode = recovery, and earlier in the same warm-up the cap was binding (T_S1 = S0 while
                      S0 < comfort - 0.5): today's own cool temperature held the room down -> plant artifact
                      (on s09 v2 output this test only means 'S1 >= S0 earlier in the warm-up'; it then also
                      catches rooms that were warmer than today and were outpaced by today's heating: not an
                      artifact, see the examples)
      B  slow_warmup  mode = recovery, the cap never bound: warm-up started too late or is too slow -> real
      C  before_arr   mode = setback: people were in during hours planned empty on a heat day (before the
                      planned arrival hour) -> real (planning), not recovery
      D  other        anything else (should be 0)
    per cause: hours, share, median shortfall (comfort - 0.5 - T_S1), median jump of S0 in that hour
    examples: the first 3 cap_held events of the oracle (room order), 3 h before to 2 h after the first cold hour
Output (new): analysis/sim/out/s09b_late_hours.csv (one row per extra cold hour, with its cause)
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 200)
OUT = Path("analysis/sim/out")
TOL_C = 0.5
CAP_EPS = 0.002          # tolerance for 'S1 = S0'; T_S1 was stored to 3 decimals in v1, 4 decimals since v2

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
h = con.execute(f"""
    SELECT h.planner, s.room_id, s.family, s.hour_utc, s.local_date, s.local_hour, s.temp_s0_c, s.s0_source,
           s.occ_15min, h.temp_s1_c, h.mode
    FROM '{OUT / 's08_s0_hourly.parquet'}' s
    JOIN '{OUT / 's09_hourly_central.parquet'}' h USING (room_id, hour_utc)
    WHERE h.planner IN ('oracle', 'C2_rule')
    ORDER BY h.planner, s.room_id, s.hour_utc""").df()
prm = pd.read_csv(OUT / "s08_room_params.csv", usecols=["room_id", "comfort_c"])
h = h.merge(prm, on="room_id", how="left")
h["thr"] = h.comfort_c - TOL_C
meas = h.s0_source.eq("measured")
occ = h.occ_15min.astype("boolean").fillna(False).astype(bool)
h["extra_cold"] = occ & meas & (h.temp_s1_c < h.thr) & (h.temp_s0_c >= h.thr)

# warm-up runs: consecutive recovery hours (mode 2) within one planner and room
key_change = (h.planner != h.planner.shift()) | (h.room_id != h.room_id.shift())
h["run"] = ((h["mode"] != 2) | key_change).cumsum()
h["cap_bind"] = (h["mode"] == 2) & (h.temp_s1_c >= h.temp_s0_c - CAP_EPS) & (h.temp_s0_c < h.thr)
h["cap_bound_so_far"] = h.groupby("run").cap_bind.cummax() & (h["mode"] == 2)
h["s0_jump"] = h.temp_s0_c - h.groupby(["planner", "room_id"]).temp_s0_c.shift()
h["cause"] = np.select(
    [(h["mode"] == 2) & h.cap_bound_so_far, h["mode"] == 2, h["mode"] == 1],
    ["A_cap_held", "B_slow_warmup", "C_before_arrival"], "D_other")

x = h[h.extra_cold].copy()
x["shortfall_c"] = x.thr - x.temp_s1_c
x.drop(columns=["run", "cap_bind", "cap_bound_so_far"]).to_csv(OUT / "s09b_late_hours.csv", index=False)

print("extra cold occupied hours (should match occ_on_setback_h in s09_summary.csv, central; +-1 h from rounding):")
print(x.groupby("planner").size().to_string())
t = x.groupby(["planner", "cause"]).agg(hours=("extra_cold", "size"), median_shortfall_c=("shortfall_c", "median"),
                                        median_s0_jump_c=("s0_jump", "median"))
t["share_pct"] = 100 * t.hours / t.groupby(level="planner").hours.transform("sum")
print("\n=== cause of the extra cold hours (central tau) ===")
print(t.round(2).to_string())
print("\nlocal hour of the extra cold hours (oracle):")
print(x[x.planner == "oracle"].local_hour.value_counts().sort_index().to_string())

print("\n=== examples: first 3 oracle cap_held events (S0 = today, S1 = simulated; mode 0 comfort 1 setback 2 "
      "recovery; occ = 15-min stay) ===")
o = h[h.planner == "oracle"].reset_index(drop=True)
starts = o.index[o.extra_cold & o.cause.eq("A_cap_held") & ~o.extra_cold.shift(fill_value=False)][:3]
for i in starts:
    w = o.iloc[max(0, i - 3): i + 3]
    print(f"\nroom {o.room_id[i]}  {o.local_date[i]:%Y-%m-%d}  comfort-0.5 = {o.thr[i]:.2f} °C")
    print(w[["local_hour", "temp_s0_c", "temp_s1_c", "mode", "occ_15min", "extra_cold"]]
          .rename(columns={"temp_s0_c": "S0", "temp_s1_c": "S1"}).round(2).to_string(index=False))
print(f"\nwritten: {OUT / 's09b_late_hours.csv'}")

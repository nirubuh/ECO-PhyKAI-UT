"""Simulation step s07 (read-only): conservative and optimistic cooling time constants (tau) per room, from OUR OWN
measured cool-down curves (decision, 2026-11-23: no literature value; TU Delft's 10-200 h range for Dutch houses
is only a sanity check).

Why
---
How much a setback saves depends on how fast an empty, unheated room cools (tau). s02 fitted one tau per
"decay stretch" (>= 12 empty heating-season hours starting >= 3 °C above outdoors, whole-curve fit) and marked
the clean ones free_cooling. Their median (~185-281 h by family) is the CONSERVATIVE tau (slow cooling ->
small savings). The OPTIMISTIC bound is the faster-cooling end of the SAME measurements: the room's lower
quartile (p25) of free-cooling tau. p10 is reported as a further sensitivity only.

Rules
-----
    stretches       s02_decay_stretches.csv with free_cooling = TRUE (drop >= 0.5 °C, >= 60 % falling steps,
                    tau not at the grid edge, curve RMSE <= 0.3 °C); both splits (tau is a property of the room,
                    and the simulation plant needs the best estimate). Train-only values are reported alongside.
    per room        needs >= MIN_STRETCHES free-cooling stretches; otherwise the family values are used
                    (tau_source = 'family'), so every room gets a value and it is visible where it came from
    family values   median / p25 / p10 over the family's free-cooling stretches
    checks          (1) tau vs stretch length and start gap: are low taus mostly short or small-drop stretches?
                    (2) Christmas stretches vs other stretches
                    (3) share of room values inside the TU Delft 10-200 h range (sanity check only)

Input (read only):  analysis/sim/out/s02_decay_stretches.csv, data/derived/sensor_map.csv
Output (new file):  analysis/sim/out/s07_room_tau.csv   one row per room
    room_id, family, n_free_all, n_free_train, tau_cons_h (median), tau_opt_h (p25), tau_p10_h,
    tau_cons_train_h, tau_opt_train_h, tau_source ('room' / 'family')
"""
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
MIN_STRETCHES = 3
TUDELFT_RANGE = (10, 200)

s = pd.read_csv(OUT / "s02_decay_stretches.csv")
m = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
s = s.merge(m, on="sensor", how="left")
s["room_id"] = s.room_id.fillna(s.sensor)
f = s[s.free_cooling.astype(bool)].copy()
print(f"decay stretches: {len(s)}, of which free cooling: {len(f)} in {f.room_id.nunique()} rooms "
      f"(rooms with any stretch: {s.room_id.nunique()})")


def q(x, p):
    return float(np.quantile(x, p)) if len(x) else np.nan


# ---------------------------------------------------------------- family values
fam = f.groupby("family").tau_h.agg(n="size", median="median",
                                    p25=lambda x: q(x, .25), p10=lambda x: q(x, .10)).round(1)
print("\n=== free-cooling tau per family (h), all stretches ===")
print(fam.to_string())

# ---------------------------------------------------------------- per room
def room(g):
    tr = g[g.split == "train"].tau_h
    return pd.Series({"n_free_all": len(g), "n_free_train": len(tr),
                      "tau_cons_h": g.tau_h.median(), "tau_opt_h": q(g.tau_h, .25), "tau_p10_h": q(g.tau_h, .10),
                      "tau_cons_train_h": tr.median() if len(tr) >= MIN_STRETCHES else np.nan,
                      "tau_opt_train_h": q(tr, .25) if len(tr) >= MIN_STRETCHES else np.nan})


rooms = s[["room_id", "family"]].drop_duplicates()
per = f.groupby(["room_id", "family"]).apply(room, include_groups=False).reset_index()
per = rooms.merge(per, on=["room_id", "family"], how="left")
per[["n_free_all", "n_free_train"]] = per[["n_free_all", "n_free_train"]].fillna(0).astype(int)
own = per.n_free_all >= MIN_STRETCHES
per["tau_source"] = np.where(own, "room", "family")
for col, stat in [("tau_cons_h", "median"), ("tau_opt_h", "p25"), ("tau_p10_h", "p10")]:
    per.loc[~own, col] = per.loc[~own, "family"].map(fam[stat])
per = per.round(1).sort_values(["family", "room_id"])
per.to_csv(OUT / "s07_room_tau.csv", index=False)

print(f"\n=== per room: conservative (median) / optimistic (p25) / p10 tau (h); rooms with >= {MIN_STRETCHES} "
      f"free-cooling stretches use their own values ===")
print(per.groupby(["family", "tau_source"])[["tau_cons_h", "tau_opt_h", "tau_p10_h"]]
      .describe(percentiles=[.5]).round(1).T.to_string())
print("\nrooms per source:", per.groupby(["family", "tau_source"]).size().to_dict())

# ---------------------------------------------------------------- checks
print("\n=== check 1: tau by stretch length and start gap (free-cooling stretches) ===")
f["len_bin"] = pd.cut(f.hours, [11, 24, 48, 96, 10_000], labels=["12-24 h", "25-48 h", "49-96 h", ">96 h"])
f["gap_bin"] = pd.cut(f.start_gap_c, [0, 6, 10, 15, 100], labels=["3-6 °C", "6-10 °C", "10-15 °C", ">15 °C"])
print(f.groupby("len_bin", observed=False).tau_h.describe(percentiles=[.25, .5]).round(1).to_string())
print(f.groupby("gap_bin", observed=False).tau_h.describe(percentiles=[.25, .5]).round(1).to_string())

print("\n=== check 2: Christmas stretches vs others (free cooling) ===")
f["is_xmas"] = f["break"].notna() & (f["break"].astype(str).str.len() > 0)
print(f.groupby(["family", "is_xmas"]).tau_h.describe(percentiles=[.25, .5]).round(1).to_string())

print("\n=== check 3 (sanity only): share of room values inside the TU Delft 10-200 h range for Dutch houses ===")
for col in ["tau_cons_h", "tau_opt_h", "tau_p10_h"]:
    inside = per[col].between(*TUDELFT_RANGE).mean()
    print(f"{col}: {100 * inside:.0f} % of rooms inside {TUDELFT_RANGE[0]}-{TUDELFT_RANGE[1]} h")
print(f"\nwritten: {OUT / 's07_room_tau.csv'}")

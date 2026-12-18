"""Step 3: clipping count, bias and noise in still periods."""
import sys, numpy as np, pandas as pd
d = pd.read_csv(sys.argv[1]); d = d[pd.to_numeric(d.t_ms, errors="coerce").notna()].astype(float).reset_index(drop=True)
d["t"] = (d.t_ms - d.t_ms.iloc[0]) / 1000
G = ["gx_dps", "gy_dps", "gz_dps"]
print("Clipping (|value| >= 499 deg/s):")
for c in G:
    n = (d[c].abs() >= 499).sum(); print(f"  {c}: {n} samples = {n/100:.2f} s")
for name, (a, b) in {"start still": (10.5, 14.0), "end still": (75.1, 76.8)}.items():
    s = d[(d.t >= a) & (d.t <= b)]
    print(f"\n{name} ({a}-{b} s, {len(s)} samples)")
    print("  bias (mean) deg/s :", s[G].mean().round(3).values)
    print("  noise (std) deg/s :", s[G].std().round(3).values)
    print("  acc mean m/s2     :", s[["ax_ms2","ay_ms2","az_ms2"]].mean().round(2).values)

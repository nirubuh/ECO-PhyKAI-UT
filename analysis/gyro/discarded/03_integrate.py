"""Step 4: integrate gyro rate -> angle (raw vs bias-corrected) and show per-axis rotation."""
import sys, pathlib, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
out = pathlib.Path(__file__).parent / "out"
d = pd.read_csv(sys.argv[1]); d = d[pd.to_numeric(d.t_ms, errors="coerce").notna()].astype(float).reset_index(drop=True)
d["t"] = (d.t_ms - d.t_ms.iloc[0]) / 1000
d = d[d.t >= 10.5].reset_index(drop=True)                  # skip the start-up gap
G = ["gx_dps", "gy_dps", "gz_dps"]
bias = d[d.t <= 14.0][G].mean()                            # from the start-still period
dt = d.t_ms.diff().fillna(10) / 1000
for c, n in zip(G, "XYZ"):
    d[f"ang{n}_raw"] = (d[c] * dt).cumsum()
    d[f"ang{n}_cor"] = ((d[c] - bias[c]) * dt).cumsum()

fig, ax = plt.subplots(3, 1, figsize=(14, 9), sharex=True)
for i, n in enumerate("XYZ"):
    ax[i].plot(d.t, d[f"ang{n}_raw"], lw=1, color="tab:red", alpha=.6, label="raw (bias included)")
    ax[i].plot(d.t, d[f"ang{n}_cor"], lw=1.2, color="tab:blue", label="bias-corrected")
    ax[i].set_ylabel(f"angle {n} (°)"); ax[i].grid(alpha=.3); ax[i].legend(loc="upper left")
ax[0].set_title("Integrated gyro angle per axis"); ax[-1].set_xlabel("time (s)")
fig.tight_layout(); fig.savefig(out / "03_angles.png", dpi=110)

# zoom on the last part (small, deliberate moves)
z = d[d.t >= 66]
fig, ax = plt.subplots(2, 1, figsize=(12, 6), sharex=True)
for c, n in zip(G, "XYZ"): ax[0].plot(z.t, z[c] - bias[c], lw=1, label=f"gyro {n}")
for n in "XYZ": ax[1].plot(z.t, z[f"ang{n}_cor"] - z[f"ang{n}_cor"].iloc[0], lw=1.2, label=f"angle {n}")
ax[0].set_ylabel("°/s"); ax[1].set_ylabel("° since 66 s"); ax[1].set_xlabel("time (s)")
for a in ax: a.grid(alpha=.3); a.legend()
fig.tight_layout(); fig.savefig(out / "03_zoom_end.png", dpi=110)

# total rotation per axis in each motion segment (corrected)
print("bias used:", bias.round(3).values)
segs = pd.read_csv(out / "segments.csv")
for _, s in segs[segs.moving].iterrows():
    sub = d[(d.t >= s.start) & (d.t <= s.end)]
    if len(sub) < 2: continue
    net = [sub[f"ang{n}_cor"].iloc[-1] - sub[f"ang{n}_cor"].iloc[0] for n in "XYZ"]
    tot = [((sub[c] - bias[c]).abs() * dt[sub.index]).sum() for c in G]
    print(f"{s.start:5.1f}-{s.end:5.1f}s  net turn X/Y/Z {net[0]:7.1f} {net[1]:7.1f} {net[2]:7.1f}°   total turned {tot[0]:6.0f} {tot[1]:6.0f} {tot[2]:6.0f}°")
end_drift = {n: d[f"ang{n}_raw"].iloc[-1] - d[f"ang{n}_cor"].iloc[-1] for n in "XYZ"}
print(f"session {d.t.iloc[-1]-d.t.iloc[0]:.1f} s: extra angle error from bias X/Y/Z = " + " ".join(f"{v:.1f}°" for v in end_drift.values()))

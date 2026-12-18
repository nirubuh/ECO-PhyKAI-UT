"""Step 2: load the gyro session, check quality, plot overview, find still/moving segments."""
import sys, pathlib
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt

f = pathlib.Path(sys.argv[1]); out = pathlib.Path(__file__).parent / "out"; out.mkdir(exist_ok=True)
d = pd.read_csv(f)
d = d[pd.to_numeric(d.t_ms, errors="coerce").notna()].astype(float).reset_index(drop=True)
d["t"] = (d.t_ms - d.t_ms.iloc[0]) / 1000
dt = d.t_ms.diff().dropna()
print(f"rows {len(d)}, duration {d.t.iloc[-1]:.1f} s, step median {dt.median():.1f} ms, max gap {dt.max():.0f} ms, gaps>15ms: {(dt>15).sum()}")

d["gmag"] = np.sqrt(d.gx_dps**2 + d.gy_dps**2 + d.gz_dps**2)
moving = d.gmag.rolling(25, center=True, min_periods=1).max() > 5      # 0.25 s window
seg_id = (moving != moving.shift()).cumsum()
segs = d.groupby(seg_id).agg(start=("t", "first"), end=("t", "last"), moving=("gmag", lambda s: bool(moving[s.index[0]])),
                              peak=("gmag", "max"))
segs["dur"] = segs.end - segs.start
segs = segs[(segs.dur >= 0.3)]
print("\nsegments (still if peak<5 deg/s):")
for _, s in segs.iterrows():
    sub = d[(d.t >= s.start) & (d.t <= s.end)]
    dom = ["X", "Y", "Z"][int(np.argmax([sub.gx_dps.abs().mean(), sub.gy_dps.abs().mean(), sub.gz_dps.abs().mean()]))]
    print(f"  {s.start:6.1f}-{s.end:6.1f}s  {'MOVING' if s.moving else 'still '}  dur {s.dur:5.1f}s  peak {s.peak:7.1f} deg/s  dominant axis {dom if s.moving else '-'}")
segs.to_csv(out / "segments.csv")

fig, ax = plt.subplots(2, 1, figsize=(14, 7), sharex=True)
for c, n in zip(["gx_dps", "gy_dps", "gz_dps"], "XYZ"): ax[0].plot(d.t, d[c], lw=0.8, label=f"gyro {n}")
ax[0].set_ylabel("°/s"); ax[0].legend(); ax[0].grid(alpha=.3); ax[0].set_title("Gyroscope, whole session")
for c, n in zip(["ax_ms2", "ay_ms2", "az_ms2"], "XYZ"): ax[1].plot(d.t, d[c], lw=0.8, label=f"acc {n}")
ax[1].set_ylabel("m/s²"); ax[1].set_xlabel("time (s)"); ax[1].legend(); ax[1].grid(alpha=.3); ax[1].set_title("Accelerometer")
for a in ax:
    for _, s in segs[segs.moving].iterrows(): a.axvspan(s.start, s.end, color="orange", alpha=.12)
fig.tight_layout(); fig.savefig(out / "01_overview.png", dpi=110)

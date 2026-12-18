"""Step 6 (±500 dataset only - run with GYRO_RANGE=500): what clipping does, shown on real data.
A) Take an UNCLIPPED turn (turn 2, peak 432 °/s) as ground truth and simulate
   smaller ranges by cutting values at the limit, like the chip does.
B) Zoom into a REALLY clipped turn (turn 3) and estimate the lost peak by
   fitting a parabola through the unclipped samples around it."""
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from gyro_common import load, OUT_DIR, CLIP_DPS

bias = pd.read_csv(OUT_DIR / "bias.csv", index_col=0).iloc[:, 0]["gz_dps"]
d = load("turn90")

# ---- A) simulate smaller ranges on turn 2 (7.3 - 8.3 s) -----------------
w = d[(d.t >= 7.3) & (d.t <= 8.3)].copy()
t = w.t - w.t.iloc[0]
true = w.gz_dps - bias
fig, axs = plt.subplots(2, 2, figsize=(13, 8))
print("A) turn 2, simulated ranges:")
for limit, col in [(None, "black"), (250, "tab:orange"), (125, "tab:red")]:
    rate = true if limit is None else true.clip(-limit, limit)    # what a ±limit sensor reports
    angle = (rate * w.dt).cumsum()
    name = "true (no clipping)" if limit is None else f"±{limit} °/s sensor"
    n_clip = 0 if limit is None else int((true.abs() >= limit).sum())
    print(f"   {name:20s} clipped samples {n_clip:3d} ({n_clip*10} ms)  angle {angle.iloc[-1]:6.1f}°"
          + ("" if limit is None else f"  lost {93.4 - angle.iloc[-1]:5.1f}°"))
    axs[0, 0].plot(t, rate, color=col, lw=1.4, label=name)
    axs[0, 1].plot(t, angle, color=col, lw=1.4, label=f"{name}: {angle.iloc[-1]:.1f}°")
axs[0, 0].fill_between(t, true.clip(-250, 250), true, where=true > 250, color="tab:orange", alpha=0.3,
                       label="lost with ±250 (never measured)")
axs[0, 0].set_title("A) rate: everything above the limit is cut off"); axs[0, 0].set_ylabel("°/s")
axs[0, 1].set_title("A) angle = area under the rate curve"); axs[0, 1].set_ylabel("°")

# ---- B) the real clipped turn 3 (10.8 - 11.4 s) ---------------------------
w = d[(d.t >= 10.85) & (d.t <= 11.1)].copy()
t = w.t.values
rate = (w.gz_dps - bias).values
clipped = np.abs(w.gz_dps.values) >= CLIP_DPS
idx = np.flatnonzero(clipped)
print(f"\nB) turn 3: clipped samples at t = {t[idx].round(2)} s, values {w.gz_dps.values[idx]}")
# fit a parabola through the 3 unclipped samples on each side of the clipped ones
around = np.r_[idx[0] - 3:idx[0], idx[-1] + 1:idx[-1] + 4]
coef = np.polyfit(t[around], rate[around], 2)
t_fine = np.linspace(t[around[0]], t[around[-1]], 200)
est = np.polyval(coef, t_fine)
est_at = np.polyval(coef, t[idx])
lost = ((est_at - rate[idx]).clip(min=0) * 0.01).sum()
print(f"   parabola estimate of true values: {est_at.round(0)} °/s, peak ≈ {est.max():.0f} °/s")
print(f"   angle lost ≈ {lost:.2f}° (measured 92.9°, so about {92.9 + lost:.1f}° without clipping)")
axs[1, 0].plot(t, rate, "o-", color="tab:green", ms=4, label="recorded")
axs[1, 0].plot(t[idx], rate[idx], "s", color="red", ms=8, label="clipped samples (stuck at 500)")
axs[1, 0].plot(t_fine, est, "--", color="black", label="parabola through neighbours (estimate)")
axs[1, 0].axhline(500 - bias, color="red", ls=":")
axs[1, 0].set_title("B) real clipping in turn 3 (zoom 0.25 s)"); axs[1, 0].set_ylabel("°/s"); axs[1, 0].set_xlabel("time (s)")

# ---- C) the trade-off table as a picture: step size vs range -----------------
ranges = np.array([125, 250, 500, 1000, 2000])
lsb = ranges / 32767
axs[1, 1].bar([str(r) for r in ranges], lsb * 1000, color="tab:blue")
axs[1, 1].axhline(41, color="grey", ls="--", label="Z noise at rest (41 m°/s)")
for i, v in enumerate(lsb * 1000):
    axs[1, 1].text(i, v + 1, f"{v:.1f}", ha="center")
axs[1, 1].set_title("C) range vs smallest step (16 bits)"); axs[1, 1].set_xlabel("range ± °/s")
axs[1, 1].set_ylabel("one step (milli-°/s)")
for a in axs.flat: a.grid(alpha=0.3); a.legend(fontsize=8)
for a in axs[0]: a.set_xlabel("time within turn 2 (s)")
fig.tight_layout(); fig.savefig(OUT_DIR / "06_clipping.png", dpi=100)
print("saved", OUT_DIR / "06_clipping.png")

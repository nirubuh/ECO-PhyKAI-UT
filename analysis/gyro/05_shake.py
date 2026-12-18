"""Step 5: shake recording - clipping of gyro (range set in gyro_common) and accelerometer (±4 g)."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from gyro_common import load, GYRO, ACC, AXES, CLIP_DPS, RANGE_DPS, magnitude, OUT_DIR

d = load("shake")
ACC_LIMIT = 4 * 9.80665 * 0.99                      # ±4 g range, 1 % margin

def longest_run(mask):
    """Longest number of consecutive True values."""
    runs = mask.ne(mask.shift()).cumsum()[mask]
    return runs.value_counts().max() if mask.any() else 0

print(f"gyro clipping (|rate| >= {CLIP_DPS:.0f} °/s):")
for c, n in zip(GYRO, AXES):
    m = d[c].abs() >= CLIP_DPS
    print(f"   {n}: {m.mean()*100:4.1f}% of samples, longest run {longest_run(m)*10} ms")
any_clip = (d[GYRO].abs() >= CLIP_DPS).any(axis=1)
print(f"   any axis clipped: {any_clip.mean()*100:.1f}% of samples")
print(f"   total rotation speed (vector length) max {magnitude(d, GYRO).max():.0f} °/s "
      f"(can exceed {RANGE_DPS} because 3 axes combine)")

print("\naccelerometer clipping (|acc| >= ±4 g):")
for c, n in zip(ACC, AXES):
    m = d[c].abs() >= ACC_LIMIT
    print(f"   {n}: {m.mean()*100:4.1f}% of samples, max |acc| {d[c].abs().max():.1f} m/s²")

fig, axs = plt.subplots(1, 2, figsize=(13, 4.5))
for c, n in zip(GYRO, AXES):
    axs[0].hist(d[c], bins=np.arange(-RANGE_DPS - 10, RANGE_DPS + 11, 20), histtype="step", lw=1.3, label=f"gyro {n}")
axs[0].set_xlabel("°/s"); axs[0].set_ylabel("number of samples"); axs[0].set_title("shake: value histogram (spikes at ±range = clipping)")
w = d[(d.t >= 2) & (d.t <= 3)]
for c, n in zip(GYRO, AXES):
    axs[1].plot(w.t, w[c], marker=".", ms=3, lw=0.9, label=f"gyro {n}")
axs[1].axhline(RANGE_DPS, color="red", ls=":"); axs[1].axhline(-RANGE_DPS, color="red", ls=":")
axs[1].set_xlabel("time (s)"); axs[1].set_title("shake: 1-second zoom (flat tops = clipped)")
for a in axs: a.grid(alpha=0.3); a.legend(fontsize=8)
fig.tight_layout(); fig.savefig(OUT_DIR / "05_shake.png", dpi=100)
print("saved", OUT_DIR / "05_shake.png")

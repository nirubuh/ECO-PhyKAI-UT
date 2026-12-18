"""Step 4: integrate gyro Z over each deliberate 90° turn."""
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from gyro_common import load, integrate, CLIP_DPS, RANGE_DPS, OUT_DIR

bias = pd.read_csv(OUT_DIR / "bias.csv", index_col=0).iloc[:, 0]
d = load("turn90")
gz = d.gz_dps - bias["gz_dps"]                      # bias-corrected Z rate

# --- 1. detect turns: |gz| > 10 °/s, merge pieces < 0.3 s apart -----------
moving = gz.abs() > 10
starts, ends = [], []
for i in np.flatnonzero(moving.ne(moving.shift()) & moving):        # rising edges
    j = i
    while j < len(d) and moving.iloc[j:j + 30].any():                 # 30 samples = 0.3 s
        j += 1
    if starts and d.t.iloc[i] - d.t.iloc[ends[-1]] < 0.3:
        ends[-1] = j
    else:
        starts.append(i); ends.append(j)
# drop duplicate overlapping detections
turns = []
for s, e in zip(starts, ends):
    if turns and s <= turns[-1][1]:
        turns[-1] = (turns[-1][0], max(e, turns[-1][1]))
    else:
        turns.append((s, e))

# --- 2. measure each turn ------------------------------------------------
pad = 20                                               # 0.2 s before/after
print(f"{'turn':>4s} {'start':>6s} {'dur':>5s} {'peak':>6s} {'clipped':>7s} {'raw':>7s} {'corrected':>9s}")
rows = []
for k, (s, e) in enumerate(turns, 1):
    w = d.iloc[max(s - pad, 0):min(e + pad, len(d))]
    raw = (w.gz_dps * w.dt).sum()
    cor = ((w.gz_dps - bias["gz_dps"]) * w.dt).sum()
    clipped = (w.gz_dps.abs() >= CLIP_DPS).sum()
    rows.append(cor)
    print(f"{k:4d} {d.t.iloc[s]:5.2f}s {d.t.iloc[e-1]-d.t.iloc[s]:4.2f}s {w.gz_dps.abs().max():5.0f}° {clipped:7d}"
          f" {raw:+6.1f}° {cor:+8.1f}°")
# Small bumps (touching the board, settling) also cross 10 °/s for a moment.
# Only movements larger than 20° count as real turns in the statistics.
real = [a for a in rows if abs(a) > 20]
print(f"real turns (> 20°): {len(real)} -> " + ", ".join(f"{a:.1f}°" for a in real))
print(f"sum {sum(real):+.1f}° (ideal {90*len(real)}°); mean {np.mean(real):.1f}°, "
      f"spread (std) {np.std(real):.1f}°, mean error {(np.mean(real)/90-1)*100:+.1f} %")

# --- 3. accumulated angle over the whole recording -----------------------
ang_raw = integrate(d.gz_dps, d.dt)
ang_cor = integrate(d.gz_dps, d.dt, bias["gz_dps"])
print(f"whole recording: raw {ang_raw.iloc[-1]:+.1f}°, corrected {ang_cor.iloc[-1]:+.1f}°")

fig, axs = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
axs[0].plot(d.t, d.gz_dps, color="tab:green", lw=0.9)
axs[0].axhline(RANGE_DPS, color="red", ls=":", label=f"±{RANGE_DPS} °/s range limit"); axs[0].axhline(-RANGE_DPS, color="red", ls=":")
for s, e in turns:
    axs[0].axvspan(d.t.iloc[s], d.t.iloc[e - 1], color="orange", alpha=0.15)
axs[0].set_ylabel("gyro Z (°/s)"); axs[0].set_title("turn90: rotation rate, detected turns shaded"); axs[0].legend()
axs[1].plot(d.t, ang_cor, color="tab:green", label="angle Z (bias-corrected)")
for k in range(1, 5):
    axs[1].axhline(90 * k, color="grey", ls="--", lw=0.8)
axs[1].set_yticks([0, 90, 180, 270, 360]); axs[1].set_ylabel("angle Z (°)")
axs[1].set_xlabel("time since recording start (s)"); axs[1].set_title("turn90: integrated angle vs ideal 90° steps")
for a in axs: a.grid(alpha=0.3)
axs[1].legend()
fig.tight_layout(); fig.savefig(OUT_DIR / "04_turn90.png", dpi=100)
print("saved", OUT_DIR / "04_turn90.png")

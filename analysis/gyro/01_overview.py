"""Step 1: quality check + one overview figure with all six recordings."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from gyro_common import load, LABELS, GYRO, AXES, CLIP_DPS, OUT_DIR

fig, axs = plt.subplots(len(LABELS), 1, figsize=(13, 15))
print(f"{'label':10s} {'rows':>5s} {'secs':>5s} {'step':>5s} {'gaps':>4s} {'clipped':>7s}")
for ax, label in zip(axs, LABELS):
    d = load(label)
    gaps = (d.t_ms.diff() > 15).sum()                  # a step > 15 ms = missing sample(s)
    clipped = (d[GYRO].abs() >= CLIP_DPS).any(axis=1).sum()
    print(f"{label:10s} {len(d):5d} {d.t.iloc[-1]:5.1f} {d.t_ms.diff().median():4.0f}ms {gaps:4d} {clipped:7d}")
    for c, n in zip(GYRO, AXES):
        ax.plot(d.t, d[c], lw=0.9, label=f"gyro {n}")
    ax.set_title(label, loc="left", fontweight="bold")
    ax.set_ylabel("°/s")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", fontsize=8)
axs[-1].set_xlabel("time since recording start (s)")
fig.tight_layout()
fig.savefig(OUT_DIR / "01_overview.png", dpi=100)
print("saved", OUT_DIR / "01_overview.png")

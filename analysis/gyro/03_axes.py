"""Step 3: identify each gyro axis from spin-flat, tilt and roll recordings."""
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from gyro_common import load, integrate, GYRO, AXES, OUT_DIR

bias = pd.read_csv(OUT_DIR / "bias.csv", index_col=0).iloc[:, 0]     # from step 2

print("share of rotation per axis (bias removed) and net angle:")
print(f"{'label':10s} {'X%':>5s} {'Y%':>5s} {'Z%':>5s}   {'netX':>7s} {'netY':>7s} {'netZ':>7s}  (°)")
for label in ["spin-flat", "tilt", "roll"]:
    d = load(label)
    turned = {n: ((d[c] - bias[c]).abs() * d.dt).sum() for c, n in zip(GYRO, AXES)}
    total = sum(turned.values())
    net = {n: integrate(d[c], d.dt, bias[c]).iloc[-1] for c, n in zip(GYRO, AXES)}
    print(f"{label:10s} " + " ".join(f"{turned[n]/total*100:5.0f}" for n in AXES) +
          "   " + " ".join(f"{net[n]:+7.1f}" for n in AXES))

# --- tilt: gyro-Y angle vs gravity-based angle ---------------------------
d = load("tilt")
gyro_angle = integrate(d.gy_dps, d.dt, bias["gy_dps"])
# angle of gravity in the board's X-Z plane; 0° when flat (acc = 0, 0, -g)
acc_angle = np.degrees(np.arctan2(d.ax_ms2, -d.az_ms2))
acc_angle -= acc_angle.iloc[:20].mean()                # start at 0 like the gyro angle
r = np.corrcoef(gyro_angle, acc_angle)[0, 1]
print(f"\ntilt: correlation gyro-Y angle vs gravity angle (from acc X/Z) = {r:+.3f}")
print(f"      gyro-Y angle range {gyro_angle.min():+.1f} .. {gyro_angle.max():+.1f}°,"
      f" gravity angle range {acc_angle.min():+.1f} .. {acc_angle.max():+.1f}°")
print(f"      acc Y moved only {d.ay_ms2.std():.2f} m/s² (std) vs acc X {d.ax_ms2.std():.2f} m/s²")

# --- roll: gyro-X angle vs gravity-based angle (same idea, other axis) ----
dr = load("roll")
roll_gyro = integrate(dr.gx_dps, dr.dt, bias["gx_dps"])
# angle of gravity in the board's Y-Z plane; lifting a side edge moves g into acc Y
roll_acc = np.degrees(np.arctan2(dr.ay_ms2, -dr.az_ms2))
roll_acc -= roll_acc.iloc[:20].mean()
r_roll = np.corrcoef(roll_gyro, roll_acc)[0, 1]
print(f"\nroll: correlation gyro-X angle vs gravity angle (from acc Y/Z) = {r_roll:+.3f}")
print(f"      gyro-X angle range {roll_gyro.min():+.1f} .. {roll_gyro.max():+.1f}°,"
      f" gravity angle range {roll_acc.min():+.1f} .. {roll_acc.max():+.1f}°")
print(f"      acc X moved only {dr.ax_ms2.std():.2f} m/s² (std) vs acc Y {dr.ay_ms2.std():.2f} m/s²")

fig, axs = plt.subplots(3, 1, figsize=(12, 10))
for ax, label in zip(axs[:2], ["spin-flat", "roll"]):
    dd = load(label)
    for c, n in zip(GYRO, AXES):
        ax.plot(dd.t, integrate(dd[c], dd.dt, bias[c]), label=f"angle {n}")
    ax.set_title(f"{label}: integrated angle per axis (bias removed)"); ax.set_ylabel("°")
axs[2].plot(d.t, gyro_angle, label="gyro Y, integrated")
axs[2].plot(d.t, acc_angle, label="from gravity (acc X, Z)", ls="--")
axs[2].set_title(f"tilt: two independent angle estimates (correlation {r:+.3f})"); axs[2].set_ylabel("°")
axs[2].set_xlabel("time since recording start (s)")
for a in axs: a.grid(alpha=0.3); a.legend(fontsize=8)
fig.tight_layout(); fig.savefig(OUT_DIR / "03_axes.png", dpi=100)
print("saved", OUT_DIR / "03_axes.png")

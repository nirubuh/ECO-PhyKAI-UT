"""Step 2: errors of a gyro lying still: bias, noise, resolution, drift."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from gyro_common import load, integrate, GYRO, ACC, AXES, RANGE_DPS, OUT_DIR

d = load("still")

# --- 1. find the truly quiet samples -------------------------------------
# rolling std over 50 samples (0.5 s), centred on each sample
roll_std = d[GYRO].rolling(50, center=True, min_periods=10).std()
quiet = (roll_std < 0.35).all(axis=1)
print(f"quiet samples: {quiet.sum()} of {len(d)} ({quiet.mean()*100:.0f}%)")
# list the quiet stretches as time ranges
edges = quiet.ne(quiet.shift()).cumsum()
for _, grp in d[quiet].groupby(edges[quiet]):
    print(f"   quiet {grp.t.iloc[0]:5.2f} - {grp.t.iloc[-1]:5.2f} s")

q = d[quiet]

# --- 2. bias and noise ----------------------------------------------------
bias = q[GYRO].mean()
noise = q[GYRO].std()
print("\n        bias(°/s)  noise std(°/s)")
for c, n in zip(GYRO, AXES):
    print(f"   {n}   {bias[c]:+8.3f}   {noise[c]:8.3f}")

# --- 3. resolution: is every value a multiple of one step? ----------------
lsb = RANGE_DPS / 32767                       # one 16-bit step in °/s
steps = q[GYRO] / lsb                         # value expressed in steps
off_grid = (steps - steps.round()).abs().max().max()
print(f"\none step (LSB) = {lsb:.4f} °/s; largest distance from a whole step: {off_grid:.3f} steps "
      f"(small = values sit on the grid; firmware prints 3 decimals so ~0.03 is rounding)")
print("noise expressed in steps:", (noise / lsb).round(1).values)

# --- 4. accelerometer: which way is gravity? ------------------------------
print("\naccelerometer mean (m/s²):", q[ACC].mean().round(2).values,
      " length:", round(float(np.linalg.norm(q[ACC].mean())), 2))

# --- 5. drift: integrate the longest quiet stretch ------------------------
longest = max((g for _, g in d[quiet].groupby(edges[quiet])), key=len)
t_rel = longest.t - longest.t.iloc[0]
print(f"\ndrift test on longest quiet stretch ({t_rel.iloc[-1]:.1f} s):")
fig, axs = plt.subplots(2, 1, figsize=(12, 7))
for c, n, col in zip(GYRO, AXES, ["tab:blue", "tab:orange", "tab:green"]):
    raw = integrate(longest[c], longest.dt)
    cor = integrate(longest[c], longest.dt, bias[c])
    print(f"   {n}: raw angle error {raw.iloc[-1]:+7.2f}°  ->  {raw.iloc[-1]/t_rel.iloc[-1]*60:+7.1f}°/min | "
          f"bias-corrected {cor.iloc[-1]:+6.2f}°")
    axs[1].plot(t_rel, raw, color=col, label=f"{n} raw")
    axs[1].plot(t_rel, cor, color=col, ls="--", label=f"{n} bias-corrected")
for c, n in zip(GYRO, AXES):
    axs[0].plot(d.t, d[c], lw=0.7, label=f"gyro {n}")
axs[0].fill_between(d.t, -3, 1.5, where=~quiet, color="red", alpha=0.08, label="not quiet (excluded)")
axs[0].set_ylabel("°/s"); axs[0].set_xlabel("time (s)"); axs[0].set_title("still: raw readings")
axs[1].set_ylabel("angle error (°)"); axs[1].set_xlabel(f"time within quiet stretch (s)")
axs[1].set_title("still: integrated angle = pure error (the board did not move)")
for a in axs: a.grid(alpha=0.3); a.legend(fontsize=8, ncol=2)
fig.tight_layout(); fig.savefig(OUT_DIR / "02_still.png", dpi=100)
bias.to_csv(OUT_DIR / "bias.csv")          # reused by later steps
print("saved", OUT_DIR / "02_still.png", "and bias.csv")

# --- 6. fair calibration test: bias from stretch A, applied to stretch B ----
# A = quiet samples in the first 40 % of the recording, B = quiet samples in the
# last 40 %, so A and B never overlap and B is clearly LATER than A.
t_end = d.t.iloc[-1]
A = d[quiet & (d.t <= 0.4 * t_end)]
B = d[quiet & (d.t >= 0.6 * t_end)]
bias_A = A[GYRO].mean()
tB = B.t.iloc[-1] - B.t.iloc[0]
print(f"\nfair test: bias measured on {A.t.iloc[0]:.1f}-{A.t.iloc[-1]:.1f} s, "
      f"applied to {B.t.iloc[0]:.1f}-{B.t.iloc[-1]:.1f} s ({tB:.1f} s later stretch)")
for c, n in zip(GYRO, AXES):
    raw = integrate(B[c], B.dt).iloc[-1]
    cor = integrate(B[c], B.dt, bias_A[c]).iloc[-1]
    print(f"   {n}: bias A {bias_A[c]:+.3f} vs B {B[c].mean():+.3f} °/s | angle error raw {raw:+7.2f}°  corrected {cor:+6.2f}°"
          f"  ({cor/tB*60:+.2f}°/min left)")

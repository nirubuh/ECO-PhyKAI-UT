# Gyroscope: Step 3, analysis of the six labelled recordings

Date: 2026-11-18. Hardware: Thingy:53, Bosch BMI270, our firmware `firmware/thingy53-gyro/` (100 Hz, gyro ±500 °/s, accelerometer ±4 g).
Data: `data/gyro/{still,spin-flat,tilt,roll,turn90,shake}_*.csv`. (The first, unlabelled trial is in `data/gyro/discarded/` and is **not** used.)
Code: `analysis/gyro/` (run from that folder with `C:\edge-ai\.venv\Scripts\python.exe <script>`). Plots: `analysis/gyro/out/`.

> **Update:** this data now lives in `data/gyro/range500/`, with plots in `analysis/gyro/out/range500/`. To rerun it, set `GYRO_RANGE=500` in the environment. The follow-up round at ±1000 °/s on a flat table is in `gyroscope-step4-range1000.md`. It shows the extra X/Y noise, the −14° X leftovers and the +3% turn error below came from the surface and the hand, not the sensor.

---

## The data format
Each CSV line from the firmware: `t_ms, gx_dps, gy_dps, gz_dps, ax_ms2, ay_ms2, az_ms2`
- `t_ms`: **milliseconds since the Thingy booted** (Zephyr `k_uptime_get()`). That's why times started around 545 s. The analysis subtracts the first value so each recording starts at 0 s. The live graph now does the same.
- `g*`: rotation **rate** in °/s. `a*`: acceleration in m/s², gravity included.

## The code, script by script

### `gyro_common.py`: shared helpers
- `load(label)`: reads the newest CSV for that label and adds `t` (seconds from 0) and `dt` (seconds between samples, 0.01 at 100 Hz).
- `integrate(rate, dt, bias)`: **rate → angle**, `cumsum((rate − bias) × dt)`. It adds up thin rectangles of height = rate and width = 0.01 s (a numerical integral).
- `magnitude(d, cols)`: vector length √(x² + y² + z²), e.g. total rotation speed.
- One shared file means every script loads and integrates the data the same way.

### `01_overview.py`: quality check + overview
- Per recording: rows, duration, median time step, **gaps** (steps > 15 ms) and clipped samples (|value| ≥ 499 °/s).
- Result: all six have exact 10 ms steps and **0 gaps**. Clipping: turn90 4 samples, shake 570.

### `02_still.py`: errors when nothing moves
- **Finds quiet samples automatically:** a rolling standard deviation over 0.5 s; quiet if < 0.35 °/s on every axis. 85% of samples were quiet. 9–14 s was disturbed (probably a bump or typing) and was excluded.
- **Bias** = mean of the quiet samples. **Noise** = their standard deviation.
- **Resolution check:** value ÷ (500/32767) should be a whole number. It is, so the readings are 16-bit.
- **Drift:** integrate the still data. Any angle that appears is pure error.
- **Fair calibration test:** bias from the *first* quiet stretch, applied to a *later* stretch.
- Saves `out/bias.csv`, which the later scripts reuse.

### `03_axes.py`: which axis is which
- **Share of rotation per axis** = Σ|rate − bias|·dt per axis ÷ the sum over all axes.
- **Tilt cross-check:** gyro-Y angle (integrated) vs the angle of gravity, `atan2(acc X, −acc Z)` (two independent sensors and methods), compared by correlation.

### `04_turn90.py`: does integration give the right angle?
- **Turn detection:** |gz − bias| > 10 °/s, pieces < 0.3 s apart merged.
- Each turn is integrated from 0.2 s before to 0.2 s after, raw and bias-corrected.

### `05_shake.py`: beyond the range
- Clipped share and the longest clipped run per axis, a histogram (pile-ups at ±500), a 1 s zoom, and accelerometer clipping at ±4 g.

---

## Results

### 1. Errors at rest (still)
| | X | Y | Z |
|---|---|---|---|
| Bias (°/s) | +0.24 | **−1.34** | +0.11 |
| Noise std (°/s) | 0.10 | 0.13 | 0.04 |
| Noise in 16-bit steps (0.0153 °/s) | 6.6 | 8.5 | 2.7 |
| Drift, no calibration | +14 °/min | **−80 °/min** | +6 °/min |
| Drift, bias from an earlier stretch subtracted | −0.2 °/min | +0.6 °/min | −0.2 °/min |

- A constant bias makes the integrated angle grow in a **straight line**.
- The bias was stable across the recording (Y: −1.346 vs −1.335), so **one calibration while still removed more than 99% of the drift**.
- Noise is larger than one step, so **noise, not resolution, limits accuracy**.

### 2. Axis directions
- **Gravity** reads −9.74 m/s² on acc Z when lying flat. A resting accelerometer reads +g on the axis pointing **up**, so **+Z points down into the table** (if the Thingy was lying top-side up).
- **Z = rotation in the board's flat plane.** spin-flat: 87% Z, +621° in total (≈1.7 turns, 6 pushes). You turned it **clockwise seen from above**, and that gave **positive Z**. By the right-hand rule, that means **+Z points down**, which **confirms the gravity result** from two independent observations.
- The surface was not a flat table, but the **board itself** was close to level: tilt = atan2(√(ax²+ay²), |az|) was 1.1° (still, spin-flat) and 2.8° (turn90). An uneven or soft surface may explain the small disturbances in "still" and the −14° X leftovers.
- **Y = tilt (nodding).** tilt: 71% Y.
- **X = the front-back axis.** While tilting, gravity moved into acc X (std 2.68 m/s²) and hardly into acc Y (0.55).
- "roll" was actually a back-and-forth flat turn (77% Z), because my "steering wheel" instruction was ambiguous. Rotation around X was therefore not tested directly.
- Open point: X ends at about −14° in spin-flat, tilt and roll alike. That doesn't scale with duration, so it isn't bias. It's probably a small tip while picking the board up or putting it down.

### 3. Gyro vs accelerometer for tilt
- The gyro-Y angle and the gravity angle agree (**correlation 0.968**), both peaking at about 30°.
- **Gyro: smooth, but drifts over time. Accelerometer: no drift, but spiky**, because it can't separate hand acceleration from gravity.
- → **Sensor fusion** (complementary filter, Madgwick, Mahony): trust the gyro for fast changes and the accelerometer for the long-term reference.

### 4. Measuring an angle (turn90)
| Turn | Peak | Clipped | Angle |
|---|---|---|---|
| 1 | 388 °/s | 0 | 93.4° |
| 2 | 432 °/s | 0 | 93.4° |
| 3 | 500 °/s | 2 | 92.9° |
| 4 | 500 °/s | 2 | 91.1° |
| Sum | | | **370.7°** (ideal 360°) |

- A clean staircase, flat between turns.
- Consistently about **3% high**: either you turned slightly more than 90° each time, or it's a **scale-factor (sensitivity) error**. This data can't separate them. A turn against a hard stop would.
- ~~The clipped turns (3, 4) came out slightly lower because rotation above 500 °/s was lost.~~ **Corrected (06_clipping_demo.py):** turns 3 and 4 only *touched* the limit. A parabola through the neighbouring samples puts the true peaks at about 502 and 514 °/s, so the loss was ≈ 0.0° and ≈ 0.25°. Their lower angles come from the hand movement, not from clipping.

### 5. Shaking (shake)
- **29% of samples clipped** on at least one axis (longest run 260 ms). The histogram shows pile-ups exactly at ±500. Angles computed from this are wrong.
- The combined rotation speed reached 866 °/s.
- The accelerometer (±4 g) barely clipped (0.1%).

### 6. Clipping explained (`06_clipping_demo.py`, plot `out/06_clipping.png`)
**What it is:** the chip turns rotation into a 16-bit number from −32768 to +32767. The *range* setting decides what the largest number means: at ±500 °/s, 32767 = 500 °/s. A faster rotation has no bigger number available, so the chip reports 32767 (= 500) for as long as the rotation stays above that. The output looks like a **flat top**. This is called clipping, or saturation.

**Why it's permanent:** the chip doesn't store "how far above" the limit the rotation was. Between the moment the true rate crosses 500 and the moment it drops back, every sample says 500. That information never leaves the sensor, so no software can fully recover it. It can only be *estimated*, for example with a curve through the unclipped neighbours.

**Why it hurts the angle:** angle = area under the rate curve. Clipping cuts the top off that area, so the integrated angle comes out **too small**, and that error stays in the sum for good, just like bias.

**Simulation on your unclipped turn 2 (true 93.4°):**
| Sensor range | Samples cut | Angle measured | Lost |
|---|---|---|---|
| ±500 (actual) | 0 | 93.4° | 0° |
| ±250 | 17 (170 ms) | 70.3° | **23.1°** |
| ±125 | 29 (290 ms) | 42.7° | **50.7°** |

A short burst of clipping can lose a quarter of the angle.

**How to spot it in data:** values at exactly ±range, several in a row; flat tops; a histogram spike at ±range (shake: 29% of samples).

**The trade-off (16 bits shared over the range):**
| Range ± °/s | 125 | 250 | 500 | 1000 | 2000 |
|---|---|---|---|---|---|
| One step (m°/s) | 3.8 | 7.6 | 15.3 | 30.5 | 61.0 |

- A bigger range never clips but has coarser steps.
- Our noise at rest (Z 41, Y 129 m°/s) is already about as large as a ±1000–2000 step, so going to ±2000 costs very little precision for hand motion.
- Pick the smallest range the **fastest expected motion** stays under, with a margin.

## Lessons
1. A gyro measures **rate**. Angle = integral of rate, which adds up every error: bias (linear drift), noise (random walk), clipping (lost rotation), scale-factor error (a few % per turn).
2. **Calibrate the bias** while still: the simplest and biggest improvement (80 → 0.6 °/min here).
3. **Pick the range to fit the motion.** Hands and shaking need ±1000–2000 °/s; slow building motion (doors, windows, fans) suits ±125–250 °/s.
4. **Fuse sensors** for a stable orientation: the gyro for short-term detail, the accelerometer for tilt, the magnetometer for heading (Z, which gravity can't correct).
5. **Energy (ECO-PhyKAI):** the gyro has to keep its MEMS structure vibrating, so it draws far more current than the accelerometer. The usual pattern is accelerometer-only standby, waking the gyro on a motion event.

## Possible next experiments
- Rebuild the firmware with **±2000 °/s**, then repeat shake (no clipping?) and turn90 (same ~93°?).
- A turn90 test against a **hard stop**, to separate overshoot from scale-factor error.
- A real roll test around X, to confirm X directly.
- Measure the **current draw** with the gyro on vs off (PPK2), linking to the energy KPIs.

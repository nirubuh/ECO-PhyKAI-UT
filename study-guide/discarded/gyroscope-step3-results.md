# Gyroscope: Step 3, own firmware + first analysis

Date: 2026-11-18. Recording: `data/gyro/explore_20261118-122844.csv` (76.8 s, 100 Hz, ±500 °/s range).
Scripts: `analysis/gyro/01_overview.py`, `02_bias_noise.py`, `03_integrate.py`. Plots are in `analysis/gyro/out/`.

## 1. Why we needed our own firmware
- The Edge Impulse firmware's "Inertial" sensor = accelerometer + **magnetometer**. It never sends the gyroscope.
- In the Zephyr board description, the BMI270 (accelerometer + gyroscope chip) is marked `disabled`. Our `app.overlay` enables it.
- The gyro is powered **off** until a sampling frequency is set. The driver returns rad/s, and we convert to °/s.
- Firmware: `firmware/thingy53-gyro/`. It prints `t_ms,gx,gy,gz,ax,ay,az` at 100 Hz over USB (shows up as COM8, USB ID `2FE3:0004` = Zephyr).
- Flashed with an **app-only** package, so the bootloader and the Bluetooth-core firmware were not touched.
  Restore Edge Impulse: flash `C:\edge-ai\thingy53-firmware\nordic-thingy53-dfu.zip`.

## 2. Data quality
| Check | Result | Lesson |
|---|---|---|
| Sample rate | 10.0 ms steps (100 Hz) | timing is exact |
| Gap | 10.3 s at start (while the plot window opened) | USB serial doesn't wait: if the laptop isn't reading, lines are lost |
| Clipping at ±500 °/s | X 0.9 s, Y 1.8 s, **Z 3.4 s** | fast spins/shakes exceeded the range, so the values are capped (flat tops in `01_overview.png`) |

## 3. Bias and noise (board lying still)
| | X | Y | Z |
|---|---|---|---|
| Bias at start (°/s) | +0.33 | **−1.36** | +0.12 |
| Bias 60 s later (°/s) | +0.27 | **−1.29** | +0.17 |
| Noise, std (°/s) | 0.30 | 0.20 | 0.07 |

- The bias is a **nearly fixed offset** for this chip. Measuring it while still and subtracting it is the simplest calibration.
- Left uncorrected, the Y bias adds **−90° of fake rotation in 66 s** (1.36 °/s × 66 s). Compare the red and blue lines in `03_angles.png`.

## 4. Which axis is which
**Confirmed:** gravity reads −9.74 m/s² on acc Z when the board lies flat, so **Z points straight out of the board's top/bottom face**. A flat spin on the table must therefore show on gyro Z.

**Not confirmed yet:** an earlier version of these notes matched X and Y to "nodding" and "rolling". That assumed the recording followed the planned experiment list, **and it didn't**. Which physical direction X and Y are still needs a controlled test: one motion at a time, with labels.

## 5. Angle by integration, and why it went wrong
angle = Σ (rate − bias) × 0.01 s

- At the end, the board lay flat **exactly as at the start**: the accelerometer reads (0.37, 0.11, −9.74) vs (0.27, 0.17, −9.74). So the true net tilt about X and Y is ≈ 0°.
- The integrated gyro says **X +116°, Y +177°** at the end, even after the bias correction. There are two reasons:
  1. **Clipping:** while capped at 500 °/s, the extra rotation is never measured, so it's lost from the sum for good.
  2. **3D rotations don't add axis by axis.** Adding up X, Y and Z separately is only correct for rotation around **one axis at a time** (or small angles). Mixed shaking needs proper 3D orientation maths (quaternions).
- **Z (yaw) can't be checked with the accelerometer**: turning flat doesn't change the direction of gravity. Only the magnetometer (compass) can correct yaw drift.

## 6. Key takeaways
1. A gyro measures **rate**. Angle needs integration, and integration piles up every error (bias, clipping, noise).
2. **Range trade-off:** ±500 °/s is fine-grained (0.015 °/s steps) but clips hand shakes. ±2000 °/s never clips but has 4× coarser steps.
3. **Sensor fusion:** gyro (fast, smooth, drifts) + accelerometer (fixes tilt X/Y) + magnetometer (fixes heading Z) = a stable orientation. The Madgwick and Mahony filters are the classic algorithms.
4. **Energy link (ECO-PhyKAI T2):** the gyro must stay powered to give useful data, and its bias drifts with temperature, so power it on only when the low-power accelerometer detects motion.

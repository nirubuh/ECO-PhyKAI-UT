# Gyroscope: Step 4, ±1000 °/s on a flat table (compared with ±500)

Date: 2026-11-18. Firmware: `firmware/thingy53-gyro/` with `GYRO_RANGE_DPS 1000` (package `thingy53-gyro-1000dps_app_only.zip`), 100 Hz, accelerometer ±4 g.
Data: `data/gyro/range1000/*_20261118-155920..160235.csv`. Plots: `analysis/gyro/out/range1000/`.
The ±500 results are in `gyroscope-step3-results.md` (plots now in `out/range500/`).

Run any script for one range from `analysis/gyro/`:
`C:\edge-ai\.venv\Scripts\python.exe 01_overview.py` uses ±1000 (the default). Put `GYRO_RANGE=500` in the environment to get the ±500 data.

---

## Script changes made for this round
| Script | Change | Why |
|---|---|---|
| `02_still.py` | Fair calibration test: A = quiet samples in the first 40% of the recording, B = the last 40%. | The old windows (0–9.3 s / 14–25.5 s) were typed in for the ±500 recording. This version works for any recording length. Because the windows moved a little, the ±500 numbers shift slightly (0.47/0.83/0.21 °/min left, was 0.2/0.6/0.2). Same conclusion. |
| `03_axes.py` | Added a roll cross-check: gyro-X angle vs the gravity angle `atan2(acc Y, −acc Z)`. | Rotation around X can now be confirmed by two independent sensors, just like tilt around Y. |
| `04_turn90.py` | Only movements larger than 20° count as real turns in the statistics. | Touching or settling the board briefly crosses 10 °/s and was counted as extra 0–3° "turns". |

## Data quality (`01_overview.py`)
All six recordings: exact 10 ms steps, **0 gaps**. Clipped samples: 0 everywhere except shake (7).

## 1. Still (`02_still.py`)
| | X | Y | Z |
|---|---|---|---|
| Bias ±1000 (°/s) | +0.34 | −1.37 | +0.12 |
| Bias ±500 (°/s) | +0.24 | −1.34 | +0.11 |
| Noise ±1000 (°/s) | **0.039** | **0.043** | 0.042 |
| Noise ±500 (°/s) | 0.101 | 0.129 | 0.041 |
| Noise in steps, ±1000 (1 step = 0.0305 °/s) | 1.3 | 1.4 | 1.4 |
| Drift, no calibration (°/min) | +21 | −83 | +7 |
| Drift after the fair calibration test (°/min) | −0.06 | −0.17 | +0.23 |

- **100% of the samples were quiet** (85% last time). The table gave a clean recording with no bumps.
- **The bias is almost the same** at both ranges. Y is still the worst axis at about −1.37 °/s, which is −83 °/min of drift if you don't calibrate. X moved by +0.1 °/s, probably from temperature or the chip settling after power-on. Bias is a property of the chip, not of the range setting.
- **The noise on X and Y dropped by 2.5–3×, and Z stayed the same (0.04).** If the coarser ±1000 step caused this, Z would have changed too. So the extra X/Y noise at ±500 came from the **surface**: an uneven or soft surface lets the board rock a tiny bit around X and Y (tilting), but hardly around Z (turning in its own plane). On a rigid table all three axes sit at about 0.04 °/s. That is the chip's own noise.
- The values still sit exactly on the 16-bit grid (now 0.0305 °/s per step). The noise is about 1.4 steps, so at ±1000 the **resolution and the noise are now about equal**.
- Calibration worked even better than before: the remaining drift is under 0.25 °/min on every axis.

## 2. Axes (`03_axes.py`)
| Recording | X % | Y % | Z % | Net X | Net Y | Net Z |
|---|---|---|---|---|---|---|
| spin-flat | 2 | 1 | **97** | −2.3° | +0.3° | +132.7° |
| tilt | 4 | **80** | 16 | −0.7° | +0.7° | 0.0° |
| roll | **74** | 9 | 17 | −0.4° | +2.1° | +11.0° |

- **X is now confirmed directly.** Roll (lifting the left edge like a book cover) is 74% X. X goes up and back to 0 each of the 5 times (peaks 36–70°).
- **Roll cross-check:** gyro-X angle vs gravity angle from acc Y, correlation **−0.998**. The minus sign comes from the formula's sign convention: lifting the left edge turns the board positively around +X, which moves gravity toward −Y. Gravity moved strongly into acc Y (std 3.09 m/s², down to −9.55 at the steepest lift, about 76°) and barely into acc X (0.21).
- **Tilt cross-check:** correlation **0.999** (was 0.968). Lifting the back edge gives about −21 to −28° on gyro Y, the same as the gravity angle. It's much better than last time because the board rested on the table edge instead of being held in the air. The accelerometer then saw gravity alone, with almost no hand acceleration.
- **The −14° X leftovers from the ±500 round are gone** (now −2.3, −0.7, −0.4°). That confirms they came from handling and the uneven surface, not from the sensor.
- Roll ends at +11° on Z: the board turned a little on the table while you lifted it.
- Axis map (unchanged, now complete): **X = front-back axis (roll), Y = left-right axis (tilt/nod), Z = vertical, +Z points into the table.**

## 3. 90° turns (`04_turn90.py`)
| Turn | Peak Z rate | Angle |
|---|---|---|
| 1 | 291 °/s | 86.7° |
| 2 | 228 °/s | 88.9° |
| 3 | 288 °/s | 92.3° |
| **Mean** | | **89.3° (−0.8%)** |

- **Only three turns are in the recording** (sum 267.9°, ideal 270°). The small blip at 22.5 s is a 2.7° nudge, not a fourth turn. Maybe the window was closed before the fourth turn finished.
- **The "3% too high" from ±500 is gone.** Then: 92.7° mean (+3.0%). Now: 89.3° (−0.8%). The sensor and the method are the same, but the turns were done differently (against a straight edge). So that 3% was most likely **overshoot by hand**, not a scale-factor error in the gyro. With three turns spreading ±2.3° we can only say any scale-factor error is **smaller than about 1–2%**.
- Each turn shows a small hump in the angle curve: it overshoots, then settles back a few degrees. That's the board being pushed past the edge and moved back.
- Off-axis motion: during the turns gyro X/Y reached 50–180 °/s. The board rocked or tipped while you pressed it against the edge. That rocking can explain the ±2–3° turn-to-turn spread.
- No clipping: the fastest turn reached 291 °/s, well under 1000.

## 4. Shake (`05_shake.py`)
| | ±500 (old shake) | ±1000 (new shake) |
|---|---|---|
| Samples clipped (any axis) | **29.1%** | **0.3%** (7 samples) |
| Longest clipped run | 260 ms | 40 ms (4 samples, X, at 9.23 s) |
| Highest single axis | 500 (limit) | 1000 (limit) on X; Y 911, Z 839 |
| Combined rotation speed max | 866 °/s | 1151 °/s |

- Clipping almost disappeared: 7 samples in 23.7 s, all on X, in 3 short bursts (t = 2.62, 9.23–9.26, 16.38–16.39 s).
- How fast is hand-shaking? Median |rate| per axis is 79–165 °/s. 90% of samples are under 248–469 °/s, and 99% under 530–828 °/s. **±500 is too small, ±1000 is just enough, and ±2000 would give full headroom** for violent shaking.
- If this new shake had been recorded at ±500, 13.5% of samples would have clipped (the old shake clipped 29%). So this shake was somewhat gentler, but it still went past 500 often.
- The accelerometer at ±4 g didn't clip at all (max 29.7 m/s² ≈ 3 g).
- The recording starts mid-shake (144 °/s at t = 0). That doesn't affect the results.

## What changed between the two rounds, and why
| Question | ±500, uneven surface | ±1000, flat table | Conclusion |
|---|---|---|---|
| Bias | Y −1.34 | Y −1.37 | A chip property. Calibrate it every time. |
| Noise X/Y | 0.10 / 0.13 | 0.04 / 0.04 | The extra noise came from the surface rocking. |
| Clipping while shaking | 29% | 0.3% | ±1000 nearly covers hand motion. |
| 90° turn accuracy | +3.0% | −0.8% | The +3% was overshoot by hand, not a sensor error. |
| X leftover after moves | ≈ −14° | ≈ −1° | It came from handling, not the sensor. |
| Precision cost of ±1000 | 1 step 0.015 | 1 step 0.031 | No real cost: noise (0.04) is still larger than one step. |

## Lessons added
1. **Test conditions matter as much as sensor settings.** The rigid table removed noise and leftovers that I had wrongly suspected were sensor behaviour.
2. **To tell "sensor error" from "operator error", change one thing at a time.** The +3% vanished when only the turning method changed. That's what separated overshoot from scale-factor error.
3. **±1000 °/s** is a good default for hand-held motion: almost no clipping and no loss of useful precision. For ECO-PhyKAI building motion (doors, windows, fans), a smaller range (±125–250) still makes sense because those motions are much slower.

## Possible next experiments
- Repeat turn90 with all **4 turns**, ideally against a hard stop on both sides (a corner), to pin the scale-factor error below 1%.
- A one-time **±2000** shake to see the true peaks that ±1000 cut off.
- **Bias vs temperature / warm-up**: record still for 5–10 minutes after power-on and watch whether the bias moves (X changed by 0.1 °/s between the two rounds).
- **Sensor fusion**: a complementary filter that combines gyro Y with the accelerometer tilt angle, using this tilt recording.
- **Current draw** with the gyro on vs off (PPK2), for the ECO-PhyKAI energy KPIs.

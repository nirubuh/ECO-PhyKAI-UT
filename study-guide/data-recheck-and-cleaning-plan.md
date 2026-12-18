# Data recheck (2026-11-19) and the plan for cleaning + aggregation

*Read-only recheck: no data files were changed. The scripts are in `analysis/recheck/` (`r01`–`r04`) and print every number below.*

Agreed beforehand:
- **Train period:** 2024-08 → 2025-08. **Test period:** 2025-09-01 → 2026-03-04 (Amsterdam time).
- **No extra hardware.** No PPK2, no PIR node, no CO₂ sensor.
- **Occupancy must be as correct as possible.**

---

## 1. What the recheck confirmed, corrected or found new

### 1.1 Corrections to the old analysis (17 Nov)

| # | What was wrong | Why it matters | Effect |
|---|---|---|---|
| **K1** | The old replay required a temperature value, so it **dropped every motion/presence event message**: 757 k Elsys and 107 k desk-sensor ("ASCII") messages | Occupancy events were partly invisible, and the occupancy results were built on incomplete data | Fixed in `r03`/`r04`: event messages are now included |
| **K2** | The old "occupancy 0 % wrong" for rule P3 is **true by construction**: P3 sends every time the occupancy value changes, so the receiver can never be wrong about *that* value | It is not evidence of good occupancy detection, only that nothing was dropped | We need an agreed **definition** of occupancy (Section 2, C7) |
| **K3** | **RN2483 motion flickers.** Its occupancy flag changes **117 times per sensor-day** (median 36) in the test period. Elsys changes 14 times | Sending on every change costs a lot for RN2483: P3 keeps 43 % of its messages, not ~30 % | A **15-minute hold** (occupied until 15 min after the last motion) brings RN2483 down to 11.7 % |
| **K4** | The old report called the Feb 2025 change a "batch replacement". It was an **expansion**: 53 new sensors started in Feb 2025, and only 3 stopped in Jan 2025 | Most sensors have only ~7 months of training data (Feb → Aug 2025) and no autumn in the train period | Models trained per sensor have little data. Use pooled models (one model for many sensors) or the physics model |
| **K5** | The old numbers mixed the train and test periods | Not a fair test | All numbers below are from the **test period only** |

### 1.2 Insights confirmed (test period, cleaned)

| Insight | Old (whole period) | **Recheck (test period)** | Verdict |
|---|---|---|---|
| I1: consecutive 5-min readings change < 0.2 °C **and** < 2 % RH | 97.7 % Elsys / 99.5 % RN2483 | **97.6 % / 99.1 %** | Confirmed |
| I1: temperature byte-identical to the previous reading | 64 % Elsys | **63 % Elsys / 21 % RN2483** (RN2483 reports 2 decimals, Elsys 1) | Confirmed |
| I2: median change of the hourly mean temperature | 0.08 °C over 1 h, 0.21 °C over 3 h | **0.09 / 0.23 °C**; 95th percentile 0.66 °C/h | Confirmed: rooms change slowly |
| I3: share of sensor-hours with an occupancy signal | 31 % (all mixed) | **Elsys 31 %, RN2483 54 %, desk sensors 51 %** | Changed: the families differ a lot. RN2483's 54 % is inflated by flicker (K3) |
| I3: weekday nights (23–08) | 17 % occupied, 27 % of messages | **18 % occupied, 25 % of messages** | Confirmed |
| I3: messages sent during empty hours | — | **Elsys 59 %, RN2483 38 %** | New: most Elsys traffic happens while nobody is there |

### 1.3 Send-policy replay, corrected (test period, events included)

The **receiver** (the Pi, in our design) keeps the last value it received. "Occupancy wrong" is the **share of time** the receiver's occupancy differs from the truth.

| Family | Policy | Messages kept | Msgs / sensor-day | Temp MAE | Temp p99 | RH MAE | Occ. wrong (raw truth) | Occ. wrong (held truth) |
|---|---|---|---|---|---|---|---|---|
| Elsys | **P0 always-on (today)** | 100 % | **318** | 0 | 0 | 0 | 0 | 4.8 % |
| Elsys | P1 fixed 15 min | 23 % | 74 | 0.048 °C | 0.40 | 0.14 % | 3.7 % | 4.8 % |
| Elsys | P3 deadband + raw-occupancy changes + 1 h heartbeat | 14.4 % | 46 | 0.052 °C | 0.20 | 0.21 % | 0 | 4.8 % |
| Elsys | **P3h** deadband + **15-min-held** occupancy changes + 1 h | **11.7 %** | **37** | 0.052 °C | 0.20 | 0.21 % | 4.8 % | **0** |
| RN2483 | **P0 always-on (today)** | 100 % | **326** | 0 | 0 | 0 | 0 | 6.7 % |
| RN2483 | P1 fixed 15 min | 27 % | 87 | 0.024 °C | 0.23 | 0.09 % | **19 %** | **22 %** |
| RN2483 | P3 raw occupancy | 43 % | 141 | 0.032 °C | 0.18 | 0.14 % | 0 | 6.7 % |
| RN2483 | **P3h held occupancy** | **11.7 %** | **38** | 0.045 °C | 0.19 | 0.21 % | 6.7 % | **0** |

How to read it:
- **"Send every 15 min" (P1) is ruled out:** RN2483 occupancy is wrong 19–22 % of the time, and the median delay before the Pi learns a room became occupied is ~1 hour.
- **The rule with a 15-min occupancy hold (P3h) removes ~88 % of messages** for both families. Temperature error stays at about 0.05 °C (the sensors themselves report in 0.1 °C steps) and no occupancy start is delayed. This is the new **practical bar** for the AI. It is much stricter than the old "68 %".
- The two "occupancy wrong" columns disagree by **5–7 %** depending only on how occupancy is *defined*. **The definition matters as much as the policy.** Without extra hardware we have no independent ground truth, so "as correct as possible" means: pick one clear definition, use the same one for every policy, and never delay an occupancy start.

### 1.4 What the Elsys presence values mean

For our Elsys sensors the data matches the Elsys "ERS Eye" coding:
- `0` = nobody;
- `1` = motion (PIR) triggered: 75 % of these rows also have motion;
- `2` = heat triggered, i.e. someone sitting still: only 7 % have motion.

So **presence ≥ 1 means someone is there**, including people who sit still. This makes Elsys occupancy more reliable than RN2483, which only has a motion yes/no flag.

### 1.5 Data-quality facts (whole period)

| Issue | Where | Size |
|---|---|---|
| Temperature 615.36 °C (error code) | ASCII sensor `353431366B377A04`, 2025-01-06 → 01-17, then it died | 191 rows |
| Humidity 0 (error) | ASCII family (likely the same sensor; to confirm while cleaning) | 187 rows |
| Humidity > 90 % for 4 months, up to 255 | RN2483 sensor `0004A30B001E4019`, 2025-05-25 → 2025-09-21 (mean temp 21 °C, so not a wet room) | 6,469 rows |
| Presence = 254 | 1 Elsys row | 1 row |
| Temperatures 13–15 °C | Elsys and RN2483 | ~6 k rows: **plausible** (cold rooms), keep |
| Low battery | ASCII 32.7 k rows < 3.0 V (all 18 sensors); Elsys 4.2 k (13 sensors); RN2483 342 k rows with status 0 (15 sensors) | Flag, don't drop: values look normal |
| Duplicates (same sensor, same time) | — | **0** |
| Days when the whole platform was down | — | **0**: no day with < 80 % of the expected sensors |
| Daylight-saving double hour | 2024-10-27 and 2025-10-26, 02:00 local | Store UTC; use local time only for "hour of day" |
| Light scale differs by family | Elsys integer lux (p99 264), RN2483 decimal lux (p99 104) | Don't use one lux threshold for both |
| Gaps > 6 h (outages) | ASCII 168 days total, Elsys 71, RN2483 22 | Leave as gaps (NaN + flag); no interpolation |

---

## 2. Proposed cleaning rules (for your approval)

| Rule | What we do | Why |
|---|---|---|
| C1 | Remove config (16.6 k) and version (4.2 k) messages from the readings; keep their info in the sensor table | They are settings, not measurements |
| C2 | Set temperature > 45 °C to empty (NaN) | Error code |
| C3 | Set humidity 0 or > 100 % to NaN | Physically impossible |
| C4 | Set RN2483 `0004A30B001E4019` humidity to NaN for 2025-05-25 → 2025-09-21 and flag it | Faulty RH sensor. Its temperature looks normal, so keep that |
| C5 | Exclude ASCII sensor `353431366B377A04` completely | Faulty, and it died before the test period |
| C6 | Set presence 254 to NaN | Invalid code |
| C7 | **Occupancy:** keep `occ_raw` (per-message state) **and** `occ_held` (occupied until **15 min** after the last occupancy signal). `occ_held` is the official definition | Removes RN2483 flicker; standard PIR hold practice; every policy uses the same truth |
| C8 | Keep low-battery rows; add a `battery_low` flag | Values look normal, and battery health is a KPI |
| C9 | Never fill gaps; add `is_gap` flags; each sensor only within its own active period | Invented data would flatter the models |
| C10 | Time: store UTC, add Amsterdam local time, hour, weekday, `split` (train/test) | Avoids the DST double hour |

## 3. Proposed coding-ready format

All files in a new folder `data/clean/`, as **Parquet** (fast, small, typed). The raw Parquet stays untouched.

| File | One row = | Used for |
|---|---|---|
| `sensors.parquet` | one sensor | family, what it measures, active window, train/test days available, quality flags, excluded yes/no |
| `messages.parquet` | one cleaned message (climate + event) | **Send-policy replays** and Thingy simulation, which need the real event timing |
| `sensor_5min.parquet` | one sensor × 5-min slot, on a regular grid | **Forecasting / TinyML models**: last temp and RH, max light, motion sum, `occ_raw`, `occ_held`, message count, `is_gap` |
| `sensor_hourly.parquet` | one sensor × hour (all families) | Occupancy forecasting, waste signals, **summaries for the LLM agent**: mean/min/max temp and RH, occupied share, light max, coverage |
| `README.md` in `data/clean/` | — | Column dictionary and the cleaning rules applied |

Building energy (`data/building_energy_hourly.parquet`) stays separate and is not linked to the sensors.

## 4. Questions before cleaning starts

1. Approve the cleaning rules C1–C10?
2. Is the **15-minute occupancy hold** okay? (We can also produce 5 / 10 / 30 min and compare.)
3. Are the four files above (event-level + 5-min grid + hourly + sensor table) the right set?

## Sources (Elsys presence coding)
- [Elsys LoRa payload v10](https://cdn.shopify.com/s/files/1/0067/0249/7890/files/Elsys-LoRa-payload_v10.pdf)
- [ERS Eye operating manual](https://cdn.shopify.com/s/files/1/0435/3399/2089/files/Operating_Manual_ERS_Eye.pdf)
- [ERS Desk datasheet](https://cdn.shopify.com/s/files/1/0435/3399/2089/files/ERS_Desk_datasheet.pdf)

# Cleaned CFM sensor data (`data/clean/`)

This folder holds the cleaned, coding-ready tables built from the raw CFM room-sensor export (`data/eemcs-ecokai.parquet`, 12,547,533 rows; never modified). Each file is made by one script in `analysis/clean/`. **This README is updated every time a step is run.**

## Principles (agreed with the user, 2026-11-19)

- **Faithful:** only physically impossible values are blanked. No sensor is excluded, no suspicious period is removed, nothing is filled in.
- **No interpretation in the clean layer:** occupancy definitions, battery thresholds and "faulty" labels are **not** in these files. They come later, as separate agreed steps.
- **Time:** every table keeps UTC (`*_utc`, timezone-aware) plus Amsterdam local time (`*_local`, no timezone). UTC avoids the daylight-saving double hour on 2024-10-27 and 2025-10-26.
- **Train/test split:** `train` = before 2025-09-01 00:00 Amsterdam, `test` = from then until the end of the data (2026-03-04 UTC).
- **Families** (from the sensor ID prefix): `Elsys` = `A81758FFFE…` (50 sensors), `RN2483` = `0004A30B00…` (40), `ASCII` = `35343136…` (desk sensors, 18).

## Files and status

| Step | Script | File | Rows | Size | Run on |
|---|---|---|---|---|---|
| 1 | `analysis/clean/c01_messages.py` | `messages.parquet` | 12,526,806 | 168 MB | 2026-11-19 |
| 2 | `analysis/clean/c02_sensors.py` | `sensors.parquet` | 108 | 25 kB | 2026-11-19 |
| 3 | `analysis/clean/c03_grid_5min.py` | `sensor_5min.parquet` | 10,734,812 | 93 MB | 2026-11-19 |
| 4 | `analysis/clean/c04_hourly.py` | `sensor_hourly.parquet` | 1,135,819 | 19 MB | 2026-11-19 |
| 7 | `analysis/clean/c07_building_energy.py` | `building_energy_hourly.parquet` | 292,845 | 2.4 MB | 2026-11-23 |

Interpretations built on these files (occupancy, step 5 onwards) are in `data/derived/`, documented in `data/derived/README.md`.

---

## Step 1: `messages.parquet`

**One row = one measurement message from one sensor**, in faithful form. Sorted by `sensor`, `ts_utc`.

What was done:
- **Removed:** 16,555 config messages and 4,172 version messages (device settings, not measurements; their content is in `sensors.parquet`).
- **Blanked**, 387 values in total:
  - temperature outside −40…+85 °C: 191 values, all 615.36 °C from desk sensor `353431366B377A04`;
  - humidity ≤ 0 or > 100 %: 187 zeros from the same sensor (in the same messages as the 615.36 values) and 8 values of 255 from `0004A30B001E4019`;
  - presence not in {0, 1, 2}: 1 value of 254 from `A81758FFFE0362BA`.

| Column | Type | Meaning |
|---|---|---|
| `sensor` | VARCHAR | Sensor ID (LoRaWAN DevEUI) |
| `family` | VARCHAR | `Elsys`, `RN2483` or `ASCII` (from the ID prefix) |
| `ts_utc` | TIMESTAMPTZ | Time the message was received, UTC |
| `ts_local` | TIMESTAMP | Same time on the Amsterdam clock |
| `split` | VARCHAR | `train` / `test` |
| `msg_type` | VARCHAR | `climate` = has a temperature; `event` = no temperature (motion/presence/activity only) |
| `temp_c` | DOUBLE | Temperature, °C (blank if impossible) |
| `rh` | BIGINT | Relative humidity, % (blank if impossible) |
| `light` | DOUBLE | Light, lux. Elsys reports whole numbers, RN2483 decimals; the scales differ |
| `motion` | BIGINT | Elsys: number of movements since the last message. RN2483: 0/1 flag |
| `presence` | BIGINT | Elsys and desk: 0 = nobody; 1, 2 = someone. The Elsys docs say 1 = PIR triggered, 2 = heat triggered, but in this data the codes don't map cleanly to that (see `data/derived/README.md`) |
| `activity_level` | BIGINT | Desk sensors only, 0–255 |
| `co2` | BIGINT | CO₂, ppm (1 Elsys sensor) |
| `sound_avg`, `sound_peak` | BIGINT | Sound level, dB (2 Elsys sensors) |
| `ir_internal_temp`, `ir_external_temp` | BIGINT | Thermopile readings of 1 Elsys sensor, raw units as sent |
| `batt_mv` | BIGINT | Battery, mV (Elsys, desk) |
| `batt_status` | BIGINT | Battery status 0/1 (RN2483) |
| `debug_info` | BIGINT | Elsys diagnostic code, raw |
| `flag_temp_impossible` | BOOLEAN | TRUE where `temp_c` was blanked |
| `flag_rh_impossible` | BOOLEAN | TRUE where `rh` was blanked |
| `flag_presence_invalid` | BOOLEAN | TRUE where `presence` was blanked |
| `line_no` | BIGINT | Line number in the raw JSON file (for tracing back) |

---

## Step 2: `sensors.parquet`

**One row = one sensor (108 rows).** Facts only: counts, dates, min/median/max, and settings copied from the device's own messages.

| Column | Type | Meaning |
|---|---|---|
| `sensor`, `family` | VARCHAR | As in `messages` |
| `n_msgs`, `n_climate_msgs`, `n_event_msgs` | BIGINT | Number of messages: all, climate, event |
| `n_temp`, `n_rh`, `n_light`, `n_motion`, `n_presence`, `n_activity`, `n_co2`, `n_sound`, `n_ir`, `n_batt_mv`, `n_batt_status` | BIGINT | Number of non-empty values per field. A sensor "reports" a field if this is > 0 |
| `first_ts_utc`, `last_ts_utc` | TIMESTAMPTZ | First and last message |
| `first_local_date`, `last_local_date` | DATE | Same, as Amsterdam dates |
| `span_days` | BIGINT | Days from first to last local date, inclusive |
| `active_days` | BIGINT | Days with at least one message |
| `n_msgs_train`, `n_msgs_test` | BIGINT | Messages per split |
| `active_days_train`, `active_days_test` | BIGINT | Active days per split |
| `median_climate_interval_s` | DOUBLE | Median seconds between consecutive climate messages |
| `longest_gap_hours` | DOUBLE | Longest time without any message |
| `temp_min`, `temp_median`, `temp_max` | DOUBLE | Temperature range, °C |
| `rh_min`, `rh_max` | BIGINT | Humidity range, % |
| `rh_median` | DOUBLE | Median humidity, % |
| `light_min`, `light_max` | DOUBLE | Light range |
| `motion_max` | BIGINT | 1 = yes/no flag (RN2483); > 1 = a count (Elsys) |
| `batt_mv_min`, `batt_mv_max` | BIGINT | Battery range, mV |
| `batt_mv_median` | DOUBLE | Median battery, mV |
| `n_batt_status_0` | BIGINT | RN2483 messages with battery status 0 |
| `n_temp_blanked`, `n_rh_blanked`, `n_presence_blanked` | DOUBLE | Values blanked in step 1 |
| `n_config_msgs`, `n_version_msgs` | BIGINT | Config (Elsys) / version (desk) messages in the raw data |
| `cfg_sample_period_s_latest` | BIGINT | Elsys sample period (`SplPer`) in the latest config message, s |
| `cfg_sample_periods_seen` | BIGINT[] | All sample periods ever seen |
| `cfg_pir_latest` | BIGINT | Elsys PIR setting (`PirCfg`). Each sensor only ever reports one value: 12 sensors = 1 (older), 31 = 5 (Feb 2025 batch), 2 = 2. Meaning of the values not yet checked |
| `cfg_sensor_type_latest` | BIGINT | Elsys sensor type code |
| `cfg_firmware_latest` | BIGINT | Elsys firmware version, latest |
| `cfg_firmware_seen` | BIGINT[] | All firmware versions seen |
| `ver_hw`, `ver_sw`, `ver_pcb_id` | BIGINT, VARCHAR, VARCHAR | Desk-sensor hardware, software and board ID |

Facts to remember:
- 53 sensors started in Feb 2025, so the typical Elsys or RN2483 sensor has only ~200 training days.
- `A81758FFFE0362A7` was silent for 53.9 days (2025-05-23 → 2025-07-16).
- Desk-sensor batteries normally run at about 2.0–2.9 V.

---

## Step 3: `sensor_5min.parquet`

**One row = one sensor × one 5-minute slot**, for the 90 Elsys + RN2483 sensors. Every slot from a sensor's first to its last message is present, also slots with no message (`n_msgs = 0`, values empty). Nothing is filled in. Sorted by `sensor`, `slot_utc`.

Slots are clock-aligned in UTC: [00:00, 00:05), [00:05, 00:10), … All 12,175,225 Elsys and RN2483 messages land in exactly one slot.

| Column | Type | Meaning |
|---|---|---|
| `sensor`, `family` | VARCHAR | As in `messages` |
| `slot_utc` | TIMESTAMPTZ | Slot start, UTC |
| `slot_local` | TIMESTAMP | Slot start, Amsterdam clock |
| `local_hour` | BIGINT | 0–23, Amsterdam |
| `local_weekday` | BIGINT | 1 = Monday … 7 = Sunday |
| `split` | VARCHAR | `train` / `test` (by slot start) |
| `pir_setting` | BIGINT | Elsys PIR setting of the sensor (1 / 2 / 5); empty for RN2483 and for Elsys sensors without config messages |
| `n_msgs`, `n_climate_msgs`, `n_event_msgs` | BIGINT | Messages in the slot |
| `temp_c` | DOUBLE | **Last** temperature reported in the slot |
| `rh` | BIGINT | **Last** humidity in the slot |
| `light` | DOUBLE | **Last** light value in the slot |
| `light_max` | DOUBLE | **Maximum** light in the slot |
| `motion` | DOUBLE | Elsys: **sum** of movement counts. RN2483: **maximum** of the 0/1 flag |
| `presence_max` | BIGINT | **Maximum** presence code in the slot (Elsys) |
| `co2` | BIGINT | Last CO₂ |
| `sound_avg` | BIGINT | Last average sound level |
| `sound_peak_max` | BIGINT | Maximum sound peak |
| `batt_mv`, `batt_status` | BIGINT | Last battery value |

How full the grid is:

| Family | Split | Slots | No message | Exactly 1 climate reading | 2+ climate readings |
|---|---|---|---|---|---|
| Elsys | train | 3,722,877 | 5.8 % | 93.9 % | 0.04 % |
| Elsys | test | 2,373,811 | 4.3 % | 95.3 % | 0.03 % |
| RN2483 | train | 3,041,077 | 7.4 % | 67.5 % | 25.1 % |
| RN2483 | test | 1,597,047 | 8.5 % | 74.9 % | 16.6 % |

RN2483 has more empty and double slots for two reasons: it reports every ~306 s rather than 300 s, so readings drift across slot boundaries, and it sends an extra message when it detects motion.

---

## Step 4: `sensor_hourly.parquet`

**One row = one sensor × one UTC hour**, for **all 108 sensors** (including the hourly desk sensors). Built directly from `messages.parquet`, so no 5-minute choices carry over.
- Every hour from a sensor's first to its last message is present, also hours without messages. In those hours the count columns are 0 and the value columns are empty. Nothing is filled in.
- All 12,526,806 messages land in exactly one hour.
- Sorted by `sensor`, `hour_utc`.
- **Occupancy is not decided here.** The desk sensors send presence only when it changes, so hours without a message have no presence value.

| Column | Type | Meaning |
|---|---|---|
| `sensor`, `family` | VARCHAR | As in `messages` |
| `hour_utc` | TIMESTAMPTZ | Hour start, UTC (the key) |
| `hour_local` | TIMESTAMP | Hour start, Amsterdam clock. In October one local hour appears twice, with different `hour_utc` |
| `local_date` | DATE | Amsterdam date |
| `local_hour` | BIGINT | 0–23, Amsterdam |
| `local_weekday` | BIGINT | 1 = Monday … 7 = Sunday |
| `split` | VARCHAR | `train` / `test` (by hour start) |
| `pir_setting` | BIGINT | Elsys PIR setting (1 / 2 / 5); empty otherwise |
| `n_msgs`, `n_climate_msgs`, `n_event_msgs` | BIGINT | Messages in the hour (0 if none) |
| `n_temp` | BIGINT | Number of temperature readings in the hour |
| `temp_mean`, `temp_min`, `temp_max` | DOUBLE | Mean / min / max of those readings, °C |
| `temp_last` | DOUBLE | Last temperature in the hour |
| `n_rh` | BIGINT | Number of humidity readings |
| `rh_mean` | DOUBLE | Mean humidity, % |
| `rh_min`, `rh_max`, `rh_last` | BIGINT | Min / max / last humidity, % |
| `light_mean`, `light_max` | DOUBLE | Mean / max light (Elsys, RN2483) |
| `n_motion` | BIGINT | Number of motion values in the hour |
| `motion_sum` | DOUBLE | Sum of motion values. Elsys: total movement count. RN2483: number of messages with motion flag 1 |
| `presence_max` | BIGINT | Highest presence code in the hour (Elsys, desk) |
| `n_presence_0`, `n_presence_1`, `n_presence_2` | BIGINT | Messages with presence code 0 / 1 / 2 |
| `activity_mean` | DOUBLE | Mean desk activity level (0–255) |
| `activity_max` | BIGINT | Max desk activity level |
| `co2_mean` | DOUBLE | Mean CO₂, ppm (1 sensor) |
| `co2_max` | BIGINT | Max CO₂, ppm |
| `sound_avg_mean` | DOUBLE | Mean of the average sound level, dB (2 sensors) |
| `sound_peak_max` | BIGINT | Max sound peak, dB |
| `batt_mv_last` | BIGINT | Last battery voltage, mV |
| `batt_status_last` | BIGINT | Last battery status (RN2483) |

How full the hours are:

| Family | Split | Sensors | Sensor-hours | Hours with no message | Hours with no temperature | Median messages per hour |
|---|---|---|---|---|---|---|
| ASCII | train | 18 | 165,692 | 3.4 % | 4.0 % | 1 |
| ASCII | test | 17 | 75,514 | 0.8 % | 0.9 % | 1 |
| Elsys | train | 50 | 310,259 | 0.7 % | 0.7 % | 12 |
| Elsys | test | 45 | 197,821 | 0.1 % | 0.1 % | 12 |
| RN2483 | train | 40 | 253,443 | 0.4 % | 0.4 % | 12 |
| RN2483 | test | 34 | 133,090 | 0.0 % | 0.0 % | 12 |

Fact found in this step: `A81758FFFE03629D` sends 6 climate messages per hour, which is the Elsys sensor with a 600 s (10-min) sample period.

---

## Step 7: `building_energy_hourly.parquet` (UT Energy API)

**Source (raw, never modified):** `data/building_energy_hourly.parquet`, downloaded by `analysis/02_fetch_building_energy.py` from the open UT Energy API (energyapi.utwente.nl).
- 292,824 rows, SHA-256 `d8e58c6245e6cc3604669013b91b7f14c4d194ddda8e9e53f836c40a4181c09e`.
- 21 series: 8 buildings (Carré, Citadel, Cubicus, Horst, Ravelijn, Technohal, Vrijhof, Zilverling) × electricity (kWh) and heat (GJ), plus cold (GJ) for 5 of them.
- Period: 1 Aug 2024 – 4 Mar 2026, Amsterdam time.
- The fetch script converted the API's timestamp text to UTC and did not keep the text. The first hour is 2024-07-31 22:00 UTC = 1 Aug 00:00 Amsterdam, so the offsets were read correctly.

**One row = one building × energy type × UTC hour.** The grid is complete, with no gaps.

**Rules (user decision 2026-11-23: flag the negatives; blank only impossible values, and none were found):**
- **E1, duplicate hour.** Every series had two rows for 2025-02-28 23:00 UTC (1 Mar 00:00 local, where the February and March downloads meet). The first row has a normal value and the second is 0.
  - The first row in file order is kept.
  - The other value goes into `value_duplicate_other`, with `flag_duplicate_ts` set.
- **E2, end of daylight saving.** On 2024-10-27 and 2025-10-26, the API merged the two local 02:00 hours into one row at 00:00 UTC. Electricity there is about twice a normal hour, and the API often marks it `corrected`.
  - That row keeps its value and gets `flag_dst_two_hours`, so totals stay right.
  - The absent 01:00 UTC hour is added with an empty value and `flag_hour_not_in_source`. No value is split or made up.
- **E3, negative values are kept** and flagged with `flag_negative`, 809 in total:
  - Ravelijn electricity: 792 h, −1 to −10 kWh, mostly winter nights;
  - Ravelijn heat: 6 h of −1 GJ;
  - Zilverling heat: 11 h of −1 GJ.

  They are probably meter arithmetic (whole-unit differences of a meter register, or one meter subtracted from another), not impossible readings. Blanking them would push totals upwards.
- **E4.** The API's `corrected` flag is kept unchanged.
- **E5, heat and cold are whole GJ per hour** (1 GJ = 277.8 kWh), so single hours are coarse. Use sums over days or longer. `value_kwh` is added for every series (electricity keeps the same number).
- **No series is excluded,** and no zero run is labelled as an outage. Usability is judged in a later step.

| Column | Type | Meaning |
|---|---|---|
| `building` | VARCHAR | Building name as the API spells it |
| `energy_type` | VARCHAR | `electricity`, `heat`, `cold` |
| `unit` | VARCHAR | `kWh` (electricity) or `GJ` (heat, cold) |
| `hour_utc` | TIMESTAMPTZ | Hour start, UTC. **Join key** with `sensor_hourly.hour_utc` and KNMI `hour_start_utc` |
| `hour_local` | TIMESTAMP | Hour start, Amsterdam |
| `local_date` | DATE | Amsterdam date |
| `local_hour` | INT | Amsterdam hour 0–23 |
| `split` | VARCHAR | `train` (before 2025-09-01 Amsterdam) / `test` |
| `value` | BIGINT | Energy in the hour, as in the source (empty only on added hours) |
| `value_kwh` | DOUBLE | `value` in kWh (GJ × 277.78) |
| `corrected` | BOOLEAN | API flag: value corrected by the source (empty on added hours) |
| `flag_negative` | BOOLEAN | `value` < 0 (E3) |
| `flag_dst_two_hours` | BOOLEAN | Row holds the two merged hours of the end of daylight saving (E2) |
| `flag_duplicate_ts` | BOOLEAN | The source had two rows for this hour (E1) |
| `value_duplicate_other` | BIGINT | The second, dropped value (E1) |
| `flag_hour_not_in_source` | BOOLEAN | Hour added to complete the grid; `value` empty (E2) |

**Result of the run (2026-11-23):**
- 292,845 rows: 21 series × 13,945 hours.
- 21 duplicate hours resolved, 42 hours added, 42 merged DST rows flagged, 809 negatives flagged.

| Building | Heat, total | Heat, zero hours | Electricity, total | Notes |
|---|---|---|---|---|
| Horst | 6,513 MWh | 34 % | 7,831 MWh | |
| Carré | 4,924 MWh | 28 % | 4,610 MWh | Cold 4,212 MWh |
| Zilverling | 1,521 MWh | 68 % | 781 MWh | Cold all zero |
| Vrijhof | 1,418 MWh | 66 % | 946 MWh | |
| Ravelijn | 869 MWh | 78 % | 272 MWh | Electricity corrected in 1,868 h |
| Technohal | 738 MWh | 81 % | 1,044 MWh | |
| Citadel | 265 MWh | 93 % | 199 MWh | Electricity corrected in 1,149 h |
| Cubicus | 31 MWh | 99 % | 28 MWh | Electricity corrected in 13,209 of 13,945 h, so almost no real data |

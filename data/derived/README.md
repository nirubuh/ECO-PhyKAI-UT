# Derived data (`data/derived/`): interpretations built on the clean layer

These files **interpret** the cleaned data, for example by deciding what "occupied" means. They are kept apart from `data/clean/`, which stays a faithful copy of the raw data (see `data/clean/README.md`).

Every derived file is a **new copy**: its inputs are only read. On 2026-11-20 the SHA-256 fingerprints of `data/eemcs-ecokai.parquet` and all files in `data/clean/` were checked before and after step 5 and were identical. **This README is updated every time a step is run.**

Principle: wherever a value is **inferred** rather than reported (carried forward, held), the file says so in a column. Inferred values can then be filtered out later instead of being baked in.

## Files and status

| Step | Script | File | Rows | Size | Run on |
|---|---|---|---|---|---|
| 5 | `analysis/clean/c05_occupancy.py` | `occupancy_5min.parquet` | 13,629,091 | 173 MB | 2026-11-20 |
| 5 | `analysis/clean/c05_occupancy.py` | `occupancy_hourly.parquet` | 1,135,819 | 12 MB | 2026-11-20 |
| s01 | `analysis/sim/s01_thermal_fit.py` | `room_thermal_params.parquet` | 180 (90 sensors × 2 variants) | 16 kB | 2026-11-23 |
| c06 | `analysis/clean/c06_sensor_map.py` | `sensor_map.csv` | 108 | 8 kB | 2026-11-23 |

---

## Step 5: occupancy

### Rules (agreed with the user, 2026-11-19/20)

| Rule (`occ_rule`) | Sensors | Occupied when … |
|---|---|---|
| `presence` | 43 Elsys with presence + 18 desk (ASCII) | the highest presence code reported in the slot is ≥ 1 (codes 1 and 2 both = someone). A slot without a report **carries the last reported state** forward. Before a sensor's first report the state is unknown |
| `motion_hold_5min` | 40 RN2483 + 7 Elsys without presence | motion > 0 in this slot **or the previous slot**. Empty if there were motion readings but no motion. Unknown if neither slot had any motion reading |

How the hold time was chosen (`analysis/recheck/r07_hold_calibration.py`, train months, read-only):
- The 43 Elsys presence sensors served as an answer key: their motion, with holds of 0–60 min applied, was compared with their own presence.
- In the main group (PIR setting 5, 31 sensors), a 5-min hold agreed best (97.7 %), with 1.0 % wrongly empty and 1.3 % wrongly occupied.
- In the older PIR-1 group, motion misses about 60 % of the time those sensors' presence says occupied. So **their motion field alone is not a reliable occupancy signal.**

Note on the Elsys presence codes: in this data, codes 1 and 2 do **not** map cleanly to "motion-triggered" and "heat-triggered". Both are treated as "someone is there".

### `occupancy_5min.parquet`

One row = one sensor × one 5-minute slot (UTC-aligned), for **all 108 sensors**, from each sensor's first to its last message. All 12,526,806 messages land in exactly one slot.

| Column | Type | Meaning |
|---|---|---|
| `sensor`, `family` | VARCHAR | As in the clean tables |
| `slot_utc` | TIMESTAMPTZ | Slot start, UTC |
| `slot_local` | TIMESTAMP | Slot start, Amsterdam clock |
| `split` | VARCHAR | `train` / `test` |
| `occ_rule` | VARCHAR | `presence` or `motion_hold_5min` |
| `occupied` | BOOLEAN | TRUE / FALSE; **NULL = unknown** |
| `occ_source` | VARCHAR | Where the answer comes from, for filtering. Presence rule: `reported` (report in this slot), `carried` (last state carried forward), `unknown`. Motion rule: `motion_this_slot`, `motion_hold` (motion only in the previous slot), `no_motion`, `unknown` |
| `state_age_min` | DOUBLE | Minutes from the information behind the answer to the end of the slot. Presence rule: since the last presence report. Motion rule: since the last motion reading |
| `presence_reported` | BIGINT | Highest presence code reported **in** this slot (NULL if none) |
| `motion_in_slot` | BOOLEAN | Motion > 0 reported **in** this slot (NULL if no motion reading) |
| `n_msgs` | BIGINT | Messages in this slot |

Filtering examples:
- Only directly observed answers: `occ_source IN ('reported', 'motion_this_slot', 'no_motion')`.
- Drop stale carried states: `state_age_min <= 60`.

### `occupancy_hourly.parquet`

One row = one sensor × one UTC hour, summarising the 12 slots of that hour.

| Column | Type | Meaning |
|---|---|---|
| `sensor`, `family` | VARCHAR | |
| `hour_utc` | TIMESTAMPTZ | Hour start, UTC |
| `hour_local` | TIMESTAMP | Hour start, Amsterdam clock |
| `local_date` | DATE | |
| `local_hour` | BIGINT | 0–23 |
| `local_weekday` | BIGINT | 1 = Monday … 7 = Sunday |
| `split`, `occ_rule` | VARCHAR | |
| `n_slots` | BIGINT | Slots in the hour (12, fewer at a sensor's first/last hour) |
| `n_slots_known` | BIGINT | Slots where `occupied` is not NULL |
| `n_slots_occupied` | BIGINT | Slots with `occupied` = TRUE |
| `occupied_share` | DOUBLE | `n_slots_occupied / n_slots_known` (NULL if none known) |
| `any_occupied` | BOOLEAN | At least one occupied slot in the hour |
| `n_slots_inferred` | BIGINT | Slots whose answer is `carried` or `motion_hold` |
| `n_slots_occupied_inferred` | BIGINT | Of those, how many are occupied. Subtract these to get an hour based only on direct observations |
| `max_state_age_min` | DOUBLE | Oldest `state_age_min` in the hour |

### Results of the run

| Family | Rule | Split | Slots | Occupied | Empty | Unknown |
|---|---|---|---|---|---|---|
| Elsys | presence | train | 3,103,356 | 20.9 % | 79.1 % | 0 % |
| Elsys | presence | test | 2,000,686 | 21.8 % | 78.2 % | 0 % |
| Elsys | motion_hold_5min | train | 619,521 | 17.3 % | 82.7 % | 4.9 % |
| Elsys | motion_hold_5min | test | 373,125 | 21.7 % | 78.3 % | 5.6 % |
| RN2483 | motion_hold_5min | train | 3,041,077 | 42.7 % | 57.3 % | 1.3 % |
| RN2483 | motion_hold_5min | test | 1,597,047 | 42.5 % | 57.5 % | 0.6 % |
| ASCII | presence | train | 1,988,211 | 5.3 % | 94.7 % | 0.08 % |
| ASCII | presence | test | 906,068 | 5.4 % | 94.6 % | 0 % |

Occupied and empty are shares of the **known** slots.

Where the answers come from (all slots):

| Rule | Source | Share of the rule's slots | Occupied |
|---|---|---|---|
| presence | reported | 62.6 % | 22.1 % |
| presence | carried | 37.4 % | 4.5 % |
| presence | unknown | 0.02 % | — |
| motion_hold_5min | motion_this_slot | 32.1 % | 100 % |
| motion_hold_5min | motion_hold | 5.8 % | 100 % |
| motion_hold_5min | no_motion | 60.3 % | 0 % |
| motion_hold_5min | unknown | 1.8 % | — |

Age of carried presence states: desk sensors median 275 min, 90th percentile 622 min, max 1.6 days. Elsys median 9 min, 90th percentile 37 min, max 2.8 days. Desk sensors report presence only now and then, so 97 % of their slots are carried; most of those are "empty" states (nights, weekends).

Other facts from this run:
- The 7 Elsys motion-only sensors have mixed PIR settings: 1, 2, 5 and unknown.
- RN2483 rooms are occupied about twice as often as Elsys rooms (42.5 % vs 21.8 % in the test months). The data can't tell whether that reflects the rooms or RN2483's motion sensor.

---

## Step s01: room thermal parameters (`room_thermal_params.parquet`)

Written by `analysis/sim/s01_thermal_fit.py` on 2026-11-23. It is an interpretation: a fitted 1R1C (first-order RC) model per room. Inputs (only read): `data/clean/sensor_hourly.parquet`, `data/derived/occupancy_hourly.parquet`, `data/external/knmi/knmi_290_hourly.parquet`. Method and results are in `analysis/sim/README.md`.

Model, one step = one hour: `temp_in(h+1) − temp_in(h) = −k · (temp_in(h) − temp_out(h)) + heat terms`, with `tau_h = −1 / ln(1 − k)`.
- **Variant A ("dark")**: heat terms = one constant `gain`, fitted on empty **and** dark hour pairs.
- **Variant B ("with sun")**: heat terms = `gain_night` / `gain_day` + `s · solar_wm2`, fitted on all empty hour pairs.

A pair (h → h+1) is used only if both hours exist, are exactly 1 h apart, both are empty (`any_occupied` = FALSE and `n_slots_known` = 12) and both have `temp_in_c`. Nothing is dropped silently: rooms that fail get `fit_ok` = FALSE and a reason.

| Column | Type | Meaning |
|---|---|---|
| `sensor`, `family` | VARCHAR | As in the clean tables (Elsys / RN2483 only) |
| `variant` | VARCHAR | `A` (dark) or `B` (with sun) |
| `n_pairs_train` | BIGINT | Usable empty hour pairs in the train months |
| `n_day_pairs_train` | BIGINT | Of those, pairs with sun (`solar_wm2` > 0); B needs ≥ 30 |
| `n_pairs_fit70` | BIGINT | Pairs in the first 70 % of train (used for validation) |
| `n_pairs_test` | BIGINT | Usable pairs in the test months |
| `k_per_h` | DOUBLE | Fraction of the indoor–outdoor gap lost per hour |
| `tau_h` | DOUBLE | Time constant in hours, `−1 / ln(1 − k)` |
| `gain_c_per_h` | DOUBLE | A only: constant warming while empty, °C/h |
| `gain_night_c_per_h`, `gain_day_c_per_h` | DOUBLE | B only: constant warming at night / in daylight, °C/h |
| `solar_c_per_h_per_wm2` | DOUBLE | B only: warming per W/m² of KNMI solar radiation |
| `r2_train` | DOUBLE | R² of the fit on all train pairs |
| `tau_fit70_h` | DOUBLE | τ fitted on the first 70 % of train |
| `tau_test_refit_h` | DOUBLE | τ refitted on the test months alone (stability check) |
| `fit_ok` | BOOLEAN | ≥ 100 pairs, 0 < k < 1, 5 h ≤ τ ≤ 500 h (B also ≥ 30 day pairs) |
| `fit_reason` | VARCHAR | Why the fit is not ok (empty if ok) |
| `flag_tau_outside_typical` | BOOLEAN | τ outside 10–200 h; for inspection only, does not change `fit_ok` |

**Result and status:** only 38 (A) / 33 (B) of 90 rooms have a usable fit, median R² is 0.01 / 0.05, and the free-run test shows both variants lose to "temperature stays the same" at 24 h. The reason is that the heating keeps empty rooms warm (see s02/s03), so these empty-hour fits do **not** measure free cooling. **This file is kept for the record but is not used by the simulation**; the simulation uses M3 and the decay τ from s02 (see `analysis/sim/README.md`).

---

## Step c06: sensor → room / building map (`sensor_map.csv`), placeholder

Written by `analysis/clean/c06_sensor_map.py` on 2026-11-23. Input (only read): `data/clean/sensor_hourly.parquet`.

**Why:** the raw data identifies sensors only by DevEUI. There is no room, floor or building anywhere in it. Until the real mapping arrives (pending campus facilities mapping from CFM), **every sensor is treated as its own room**. New analysis scripts join on this file and group by `room_id`. Getting the real map then means replacing this one file and re-running. The script refuses to overwrite an existing file, so a real map can't be lost by accident.

| Column | Type | Meaning |
|---|---|---|
| `sensor` | VARCHAR | DevEUI, as in the clean tables |
| `family` | VARCHAR | `Elsys` (50), `RN2483` (40), `ASCII` (18) |
| `room_id` | VARCHAR | Room identifier; placeholder = the sensor ID itself (one sensor = one room) |
| `building` | VARCHAR | Empty until known |
| `room_type` | VARCHAR | Empty until known (office, meeting room, lecture hall, …) |
| `map_source` | VARCHAR | `placeholder_identity` here; the real map will say where it came from |

**Assumption in force:** s01–s05b were written before this file and work per sensor. Every "room" in those results means one sensor.

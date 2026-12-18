# Overview of the cleaned data (as of 2026-11-20)

This note is a map of the cleaned and derived data: what exists, how the tables connect, and which table to use for what. Full column lists are in [`data/clean/README.md`](../data/clean/README.md) and [`data/derived/README.md`](../data/derived/README.md).

---

## 1. From raw to coding-ready

```
 data/eemcs-ecokai.parquet   (raw, 12,547,533 rows, never changed)
        │
        │ step 1  c01_messages.py   remove config/version msgs; blank 387 impossible values
        ▼
 data/clean/messages.parquet ──────────────────────────────┐   one row = one message
        │                     │                │           │
        │ step 2              │ step 3         │ step 4    │ step 5 (interpretation)
        ▼                     ▼                ▼           ▼
 sensors.parquet      sensor_5min.parquet  sensor_hourly   data/derived/
 one row = sensor     sensor × 5 min       sensor × hour   occupancy_5min.parquet   sensor × 5 min
 (facts, settings)    (Elsys + RN2483)     (all sensors)   occupancy_hourly.parquet sensor × hour
```

- **`data/clean/`** = faithful. Only impossible values blanked; no interpretation.
- **`data/derived/`** = interpretation (occupancy). Every inferred value is marked so it can be filtered.
- The inputs were checked with SHA-256 fingerprints before and after step 5: unchanged.

## 2. The six tables at a glance

| Table | One row = | Rows | Size | Key | Sensors |
|---|---|---|---|---|---|
| `clean/messages` | one message | 12,526,806 | 168 MB | `sensor`, `ts_utc` | 108 |
| `clean/sensors` | one sensor | 108 | 25 kB | `sensor` | 108 |
| `clean/sensor_5min` | sensor × 5-min slot | 10,734,812 | 93 MB | `sensor`, `slot_utc` | 90 (Elsys + RN2483) |
| `clean/sensor_hourly` | sensor × hour | 1,135,819 | 19 MB | `sensor`, `hour_utc` | 108 |
| `derived/occupancy_5min` | sensor × 5-min slot | 13,629,091 | 173 MB | `sensor`, `slot_utc` | 108 |
| `derived/occupancy_hourly` | sensor × hour | 1,135,819 | 12 MB | `sensor`, `hour_utc` | 108 |

## 3. How the tables connect

```
                    sensors  (1 row per sensor)
                       │ sensor
     ┌─────────────────┼──────────────────────────┬──────────────────────────┐
     ▼                 ▼                          ▼                          ▼
  messages      sensor_5min ◀── sensor, slot_utc ──▶ occupancy_5min
  (many/sensor) (many/sensor)                       (many/sensor)
                sensor_hourly ◀── sensor, hour_utc ──▶ occupancy_hourly
```

- **`sensor`** links everything to the sensor table (family, active window, PIR setting, …).
- **`sensor_5min` ↔ `occupancy_5min`** join on `sensor` + `slot_utc`. They match one-to-one for Elsys and RN2483; `occupancy_5min` additionally has the desk sensors.
- **`sensor_hourly` ↔ `occupancy_hourly`** join on `sensor` + `hour_utc`, one-to-one (both have 1,135,819 rows).
- **Always join on the UTC columns** (`*_utc`). Local times repeat one hour each October.

## 4. Which table for which job

| Job (from the project plan) | Use | Why |
|---|---|---|
| **Send / no-send replay** (benchmarks B0–B2, rule P3) | `messages` + `occupancy_5min` | Needs the real message timing, including event messages |
| **Temperature / humidity forecasting**, physics (RC) model | `sensor_5min` (or `sensor_hourly`) | Regular time steps; gaps are visible as empty slots |
| **Occupancy forecasting** (e.g. "will this room be empty next hour?") | `occupancy_hourly` (or `occupancy_5min`) | One occupancy answer per hour, with known/inferred counts |
| **Waste signals** (light on while empty, warm while empty) | `sensor_hourly` ⋈ `occupancy_hourly` | Values and occupancy in the same hour |
| **LLM agent summaries** (short JSON per room) | `sensor_hourly` + `occupancy_hourly` + `sensors` | Already compact; the 2048-token limit rules out raw messages |
| **Sensor health / data quality** | `sensors` | Silences, battery ranges, blanked counts, settings |

## 5. What the fleet looks like

| Family | Sensors | Reports | Interval | Occupancy rule | Train days (median) |
|---|---|---|---|---|---|
| **Elsys** | 50 | T, RH, light, motion count; 43 also presence; 1 CO₂, 2 sound, 1 IR | 300 s (one at 600 s) | presence (43) / motion + 5-min hold (7) | 202 |
| **RN2483** | 40 | T, RH, light (decimal lux), motion yes/no, battery status | ~306 s + extra on motion | motion + 5-min hold | 201 |
| **ASCII (desk)** | 18 | T, RH, presence, activity, battery mV | 3,600 s + presence on change | presence (carried forward) | 396 |

## 6. Key facts and caveats to remember

**Data quality**
- Only 387 values were blanked (impossible): 191 temperatures of 615.36 °C plus 187 humidities of 0 % from one desk sensor (in the same error messages), 8 humidities of 255, and 1 presence code of 254.
- One RN2483 sensor (`…1E4019`) reads humidity 11–16 points above the others in summer. It's **kept**: it may be real.
- One Elsys sensor (`…0362A7`) was silent for 54 days (2025-05-23 → 07-16, train period).
- Several sensors went quiet in the same week, 22–30 Jan 2025.
- No day where the whole platform was down. No duplicate messages.

**Fleet history**
- 53 sensors joined in Feb 2025, an **expansion**, not a replacement. Most Elsys/RN2483 sensors have only ~200 train days and no autumn in the train period.
- Elsys sensors form two fixed groups by PIR setting: **12 older (setting 1)** and **31 newer (setting 5)** (plus 2 on setting 2). No sensor ever changed its setting.

**Occupancy**
- The older PIR-1 Elsys sensors' motion field misses ~60 % of the time their presence says occupied, so their motion alone isn't reliable.
- Elsys codes 1 and 2 do **not** map cleanly to "motion" and "heat" in this data. Both are treated as "someone".
- RN2483 rooms look occupied ~2× as often as Elsys rooms (42.5 % vs 21.8 %, test months). We can't tell whether it's the rooms or the sensor.
- Desk occupancy is per desk (5.4 % occupied) and relies on carried states: median age 4.6 h.

**Values**
- Light scales differ by family (Elsys whole lux, p99 264; RN2483 decimal lux, p99 104). Don't use one lux threshold for both.
- Motion: Elsys = count of movements; RN2483 = 0/1 flag.
- Battery: desk sensors normally run at 2.0–2.9 V; RN2483 only reports status 0/1.

**Time**
- Train = before 2025-09-01 (Amsterdam), test = 2025-09-01 → 2026-03-04.
- Store and join in UTC. Local time is for "hour of day" and "weekday" only.

## 7. Loading the data in code

```python
import duckdb
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# Hourly values + occupancy for one sensor, test months, directly observed answers only
df = con.execute("""
    SELECT h.hour_local, h.temp_mean, h.rh_mean, h.light_max,
           o.occupied_share, o.n_slots_known, o.n_slots_inferred
    FROM 'data/clean/sensor_hourly.parquet'    h
    JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    WHERE h.sensor = 'A81758FFFE03629D' AND h.split = 'test'
    ORDER BY h.hour_utc
""").df()

# 5-min occupancy without inferred slots
direct = con.execute("""
    SELECT * FROM 'data/derived/occupancy_5min.parquet'
    WHERE occ_source IN ('reported', 'motion_this_slot', 'no_motion')
""").df()
```

## 8. Still open

- **The baseline replay** on the cleaned data: B0 always-on, B1 every 15 min, B2 rule P3. These are the numbers the AI has to beat.
- What the Elsys PIR settings 1 / 2 / 5 mean (Elsys documentation).
- No energy measurements (no PPK2). Energy figures will come from datasheet estimates.

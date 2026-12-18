"""Cleaning step 1: build data/clean/messages.parquet, a FAITHFUL copy of every sensor measurement message.

Input : data/eemcs-ecokai.parquet  (raw, 12,547,533 rows; never modified)
Output: data/clean/messages.parquet

Principle (user, 2026-11-19): parse as faithfully as possible, assume nothing, blank only impossible values.
So this step does NOT exclude sensors, does NOT blank suspicious periods and does NOT add interpretations
(occupancy definitions, battery thresholds). Those come later, as separate, agreed steps.

Rules applied:
  R1  keep only measurement messages: config messages (SendPer filled) and version messages (hw_ver filled)
      are device settings, not measurements. They are used later for the sensor table.
  R2  temperature outside -40 .. +85 °C -> blank. This is the measuring range of common electronic
      temperature sensors; a value outside it cannot be a real reading. (In this data only 615.36 occurs.)
  R3  humidity < 0 or > 100 %   -> blank (impossible by definition of relative humidity)
      humidity = 0 % exactly     -> blank (indoor air with zero water vapour cannot exist)
  R4  presence not in {0, 1, 2}  -> blank (not a valid code in the Elsys payload format)
  Every blanked value gets a flag column, so nothing is changed silently.
  Added columns that are pure bookkeeping (no interpretation):
      family (from the sensor ID prefix), msg_type (climate = has temperature, else event),
      ts_local (Amsterdam clock time), split (train before 2025-09-01 Amsterdam midnight, else test).

Run from the project root:  .venv/Scripts/python.exe analysis/clean/c01_messages.py
"""
from pathlib import Path

import duckdb

RAW = "data/eemcs-ecokai.parquet"
OUT_DIR = Path("data/clean")
OUT = OUT_DIR / "messages.parquet"

TEMP_MIN_C, TEMP_MAX_C = -40, 85               # R2: physical measuring range
SPLIT_DATE = "2025-09-01 00:00:00+02"          # agreed train/test split (Amsterdam midnight)

OUT_DIR.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")              # all timestamps are handled in UTC unless converted explicitly

# ---- Stage A: measurement messages, impossible values blanked + flagged ---------------------------
con.execute(f"""
CREATE TABLE a AS
SELECT
  line_no,                                                        -- link back to the raw file line
  sensor,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys'
       WHEN sensor LIKE '0004A30B00%' THEN 'RN2483'
       WHEN sensor LIKE '35343136%'   THEN 'ASCII' END AS family,
  time_received AS ts_utc,
  CASE WHEN temp_c IS NOT NULL THEN 'climate' ELSE 'event' END AS msg_type,

  -- R2: temperature outside the physical range
  CASE WHEN temp_c NOT BETWEEN {TEMP_MIN_C} AND {TEMP_MAX_C} THEN NULL ELSE temp_c END AS temp_c,
  coalesce(temp_c NOT BETWEEN {TEMP_MIN_C} AND {TEMP_MAX_C}, FALSE)                AS flag_temp_impossible,

  -- R3: humidity impossible
  CASE WHEN humidity <= 0 OR humidity > 100 THEN NULL ELSE humidity END AS rh,
  coalesce(humidity <= 0 OR humidity > 100, FALSE)                      AS flag_rh_impossible,

  -- R4: presence code not defined by the payload format
  CASE WHEN presence NOT IN (0, 1, 2) THEN NULL ELSE presence END AS presence,
  coalesce(presence NOT IN (0, 1, 2), FALSE)                      AS flag_presence_invalid,

  -- all other measurement fields, unchanged
  light, motion, activity_level, co2, sound_avg, sound_peak,
  ir_internal_temp, ir_external_temp, batt_mv, batt_status, debug_info
FROM '{RAW}'
WHERE SendPer IS NULL AND hw_ver IS NULL          -- R1
""")

# ---- Stage B: time bookkeeping and write ----------------------------------------------------------
con.execute(f"""
COPY (
  SELECT
    sensor, family, ts_utc,
    timezone('Europe/Amsterdam', ts_utc) AS ts_local,               -- wall-clock time in Enschede
    CASE WHEN ts_utc < TIMESTAMPTZ '{SPLIT_DATE}' THEN 'train' ELSE 'test' END AS split,
    msg_type, temp_c, rh, light, motion, presence, activity_level, co2, sound_avg, sound_peak,
    ir_internal_temp, ir_external_temp, batt_mv, batt_status, debug_info,
    flag_temp_impossible, flag_rh_impossible, flag_presence_invalid,
    line_no
  FROM a
  ORDER BY sensor, ts_utc
) TO '{OUT.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

# ---- Stage C: checks printed for the user -----------------------------------------------------------
def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

show("1. Rows: raw vs kept", f"""
SELECT (SELECT count(*) FROM '{RAW}') raw_rows,
       (SELECT count(*) FROM '{RAW}' WHERE SendPer IS NOT NULL) config_rows_removed,
       (SELECT count(*) FROM '{RAW}' WHERE hw_ver IS NOT NULL) version_rows_removed,
       (SELECT count(*) FROM '{OUT.as_posix()}') kept_rows,
       (SELECT count(DISTINCT sensor) FROM '{OUT.as_posix()}') sensors""")

show("2. Values blanked, per sensor (every blanked value is listed here)", f"""
SELECT sensor, family,
  sum(flag_temp_impossible::INT) temp_blanked, sum(flag_rh_impossible::INT) rh_blanked,
  sum(flag_presence_invalid::INT) presence_blanked,
  sum((flag_temp_impossible AND flag_rh_impossible)::INT) temp_and_rh_in_same_msg,
  min(ts_local) FILTER (flag_temp_impossible OR flag_rh_impossible OR flag_presence_invalid) first_blanked,
  max(ts_local) FILTER (flag_temp_impossible OR flag_rh_impossible OR flag_presence_invalid) last_blanked
FROM '{OUT.as_posix()}'
WHERE flag_temp_impossible OR flag_rh_impossible OR flag_presence_invalid
GROUP BY ALL ORDER BY 1""")

show("3. Messages per family and split", f"""
SELECT family, split, count(*) msgs, count(DISTINCT sensor) sensors,
       sum((msg_type='climate')::INT) climate_msgs, sum((msg_type='event')::INT) event_msgs
FROM '{OUT.as_posix()}' GROUP BY ALL ORDER BY 1, 2""")

show("4. Value ranges after cleaning", f"""
SELECT family, min(temp_c) t_min, max(temp_c) t_max, min(rh) rh_min, max(rh) rh_max,
       min(presence) pres_min, max(presence) pres_max, min(ts_local) first_local, max(ts_local) last_local
FROM '{OUT.as_posix()}' GROUP BY 1 ORDER BY 1""")

print(f"\nwritten: {OUT}  ({OUT.stat().st_size/1e6:.0f} MB)")

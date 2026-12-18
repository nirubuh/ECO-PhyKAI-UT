"""Cleaning step 2: build data/clean/sensors.parquet, one row per sensor, facts only.

Inputs : data/clean/messages.parquet  (step 1 output: measurement messages)
         data/eemcs-ecokai.parquet    (raw: only its config and version messages are read here)
Output : data/clean/sensors.parquet

Principle: every column is a count, a date, a min/median/max or a value copied from the device's own
config/version messages. No thresholds, no judgements ("faulty", "good", "low battery") are added.

Run from the project root:  .venv/Scripts/python.exe analysis/clean/c02_sensors.py
"""
from pathlib import Path

import duckdb

RAW = "data/eemcs-ecokai.parquet"
MSG = "data/clean/messages.parquet"
OUT = Path("data/clean/sensors.parquet")

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---- Part A: facts from the measurement messages -------------------------------------------------
con.execute(f"""
CREATE TABLE facts AS
WITH m AS (
  SELECT *, ts_local::DATE AS local_date,
         -- seconds since this sensor's previous message (any type)
         epoch(ts_utc - lag(ts_utc) OVER (PARTITION BY sensor ORDER BY ts_utc)) AS gap_any_s
  FROM '{MSG}'
),
c AS (   -- seconds between consecutive CLIMATE messages of the same sensor
  SELECT sensor, epoch(ts_utc - lag(ts_utc) OVER (PARTITION BY sensor ORDER BY ts_utc)) AS gap_climate_s
  FROM '{MSG}' WHERE msg_type = 'climate'
),
cg AS (SELECT sensor, median(gap_climate_s) AS median_climate_interval_s FROM c GROUP BY 1)
SELECT
  sensor, any_value(family) AS family,

  -- volume
  count(*)                                   AS n_msgs,
  count(*) FILTER (msg_type = 'climate')     AS n_climate_msgs,
  count(*) FILTER (msg_type = 'event')       AS n_event_msgs,

  -- which fields this sensor actually reports (number of non-empty values per field)
  count(temp_c) AS n_temp, count(rh) AS n_rh, count(light) AS n_light, count(motion) AS n_motion,
  count(presence) AS n_presence, count(activity_level) AS n_activity, count(co2) AS n_co2,
  count(sound_avg) AS n_sound, count(ir_internal_temp) AS n_ir, count(batt_mv) AS n_batt_mv,
  count(batt_status) AS n_batt_status,

  -- active window
  min(ts_utc) AS first_ts_utc, max(ts_utc) AS last_ts_utc,
  min(local_date) AS first_local_date, max(local_date) AS last_local_date,
  datediff('day', min(local_date), max(local_date)) + 1 AS span_days,
  count(DISTINCT local_date)                            AS active_days,

  -- train / test coverage
  count(*) FILTER (split = 'train')                      AS n_msgs_train,
  count(*) FILTER (split = 'test')                       AS n_msgs_test,
  count(DISTINCT local_date) FILTER (split = 'train')    AS active_days_train,
  count(DISTINCT local_date) FILTER (split = 'test')     AS active_days_test,

  -- reporting rhythm
  any_value(cg.median_climate_interval_s)               AS median_climate_interval_s,
  max(gap_any_s) / 3600.0                               AS longest_gap_hours,

  -- value ranges (after step 1)
  min(temp_c) AS temp_min, median(temp_c) AS temp_median, max(temp_c) AS temp_max,
  min(rh) AS rh_min, median(rh) AS rh_median, max(rh) AS rh_max,
  min(light) AS light_min, max(light) AS light_max,
  max(motion) AS motion_max,                            -- 1 = yes/no flag, >1 = a count
  min(batt_mv) AS batt_mv_min, median(batt_mv) AS batt_mv_median, max(batt_mv) AS batt_mv_max,
  count(*) FILTER (batt_status = 0)                     AS n_batt_status_0,

  -- what step 1 blanked
  sum(flag_temp_impossible::INT)  AS n_temp_blanked,
  sum(flag_rh_impossible::INT)    AS n_rh_blanked,
  sum(flag_presence_invalid::INT) AS n_presence_blanked
FROM m LEFT JOIN cg USING (sensor)
GROUP BY sensor
""")

# ---- Part B: device settings, copied from the raw config (Elsys) and version (ASCII) messages -------
con.execute(f"""
CREATE TABLE settings AS
SELECT sensor,
  count(*) FILTER (SendPer IS NOT NULL)                 AS n_config_msgs,
  count(*) FILTER (hw_ver IS NOT NULL)                  AS n_version_msgs,
  -- latest config message values (Elsys)
  arg_max(SplPer, time_received)  FILTER (SendPer IS NOT NULL) AS cfg_sample_period_s_latest,
  list(DISTINCT SplPer)           FILTER (SendPer IS NOT NULL) AS cfg_sample_periods_seen,
  arg_max(PirCfg, time_received)  FILTER (SendPer IS NOT NULL) AS cfg_pir_latest,
  arg_max(SensorType, time_received) FILTER (SendPer IS NOT NULL) AS cfg_sensor_type_latest,
  arg_max(Version, time_received) FILTER (SendPer IS NOT NULL) AS cfg_firmware_latest,
  list(DISTINCT Version)          FILTER (SendPer IS NOT NULL) AS cfg_firmware_seen,
  -- version message values (ASCII)
  arg_max(hw_ver, time_received)  FILTER (hw_ver IS NOT NULL) AS ver_hw,
  arg_max(sw_ver, time_received)  FILTER (hw_ver IS NOT NULL) AS ver_sw,
  arg_max(pcb_id, time_received)  FILTER (hw_ver IS NOT NULL) AS ver_pcb_id
FROM '{RAW}'
GROUP BY sensor
""")

con.execute(f"""
COPY (SELECT f.*, s.* EXCLUDE (sensor) FROM facts f LEFT JOIN settings s USING (sensor) ORDER BY family, sensor)
TO '{OUT.as_posix()}' (FORMAT parquet)
""")

# ---- Part C: checks printed for the user ---------------------------------------------------------
def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

S = OUT.as_posix()
show("1. Totals must match step 1", f"""
SELECT count(*) sensors, sum(n_msgs) msgs_in_table, (SELECT count(*) FROM '{MSG}') msgs_in_step1,
       sum(n_config_msgs) config_msgs, sum(n_version_msgs) version_msgs FROM '{S}'""")

show("2. Sensors per family, and which fields they report (number of sensors with >= 1 value)", f"""
SELECT family, count(*) sensors,
  sum((n_temp>0)::INT) temp, sum((n_rh>0)::INT) rh, sum((n_light>0)::INT) light, sum((n_motion>0)::INT) motion,
  sum((n_presence>0)::INT) presence, sum((n_activity>0)::INT) activity, sum((n_co2>0)::INT) co2,
  sum((n_sound>0)::INT) sound, sum((n_ir>0)::INT) ir, sum((n_batt_mv>0)::INT) batt_mv, sum((n_batt_status>0)::INT) batt_status
FROM '{S}' GROUP BY 1 ORDER BY 1""")

show("3. Active windows and train/test coverage per family", f"""
SELECT family, min(first_local_date) earliest, max(last_local_date) latest,
  round(median(span_days)) median_span_days, round(median(active_days)) median_active_days,
  sum((active_days_train > 0)::INT) sensors_with_train, sum((active_days_test > 0)::INT) sensors_with_test,
  round(median(active_days_train)) median_train_days, round(median(active_days_test)) median_test_days
FROM '{S}' GROUP BY 1 ORDER BY 1""")

show("4. Reporting rhythm per family", f"""
SELECT family, min(median_climate_interval_s) min_interval_s, median(median_climate_interval_s) typical_interval_s,
  max(median_climate_interval_s) max_interval_s, round(median(longest_gap_hours),1) median_longest_gap_h,
  round(max(longest_gap_hours),1) max_longest_gap_h, max(motion_max) motion_max
FROM '{S}' GROUP BY 1 ORDER BY 1""")

show("5. Device settings seen in config messages (Elsys)", f"""
SELECT cfg_sample_period_s_latest, cfg_pir_latest, cfg_sensor_type_latest, cfg_firmware_latest, count(*) sensors
FROM '{S}' WHERE n_config_msgs > 0 GROUP BY ALL ORDER BY sensors DESC""")

print(f"\nwritten: {OUT}  ({OUT.stat().st_size/1e3:.0f} kB, one row per sensor)")

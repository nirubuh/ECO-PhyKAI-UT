"""Cleaning step 4: build data/clean/sensor_hourly.parquet, one row per sensor per hour (all 108 sensors).

Inputs : data/clean/messages.parquet  (step 1: faithful messages)
         data/clean/sensors.parquet   (step 2: active window + PIR setting per sensor)
Output : data/clean/sensor_hourly.parquet

Design (agreed 2026-11-19):
  - built directly from messages.parquet (not from the 5-minute grid)
  - hours: UTC hours [hh:00, hh+1:00). Every hour from the hour of a sensor's first message to the hour of
    its last message is a row, also hours without messages (n_msgs = 0, values empty). Nothing is filled in.
  - values per hour are facts only: counts, mean/min/max/last of what was reported.
  - motion_sum: Elsys = total movement count; RN2483 = number of messages with motion flag 1
    (the sum of 0/1 flags equals that count).
  - occupancy is NOT decided here (step 5).

Schema of the output (also documented in data/clean/README.md):
  sensor VARCHAR, family VARCHAR, hour_utc TIMESTAMPTZ, hour_local TIMESTAMP, local_date DATE,
  local_hour BIGINT, local_weekday BIGINT (1 = Mon .. 7 = Sun), split VARCHAR, pir_setting BIGINT,
  n_msgs, n_climate_msgs, n_event_msgs BIGINT,
  n_temp BIGINT, temp_mean/temp_min/temp_max/temp_last DOUBLE,
  n_rh BIGINT, rh_mean DOUBLE, rh_min/rh_max/rh_last BIGINT,
  light_mean/light_max DOUBLE,
  n_motion BIGINT, motion_sum,
  presence_max, n_presence_0, n_presence_1, n_presence_2 BIGINT,
  activity_mean DOUBLE, activity_max BIGINT,
  co2_mean DOUBLE, co2_max BIGINT, sound_avg_mean DOUBLE, sound_peak_max BIGINT,
  batt_mv_last BIGINT, batt_status_last BIGINT

Run from the project root:  .venv/Scripts/python.exe analysis/clean/c04_hourly.py
"""
from pathlib import Path

import duckdb

MSG = "data/clean/messages.parquet"
SENSORS = "data/clean/sensors.parquet"
OUT = Path("data/clean/sensor_hourly.parquet")
SPLIT_DATE = "2025-09-01 00:00:00+02"          # agreed train/test split (Amsterdam midnight)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")              # hour boundaries are computed in UTC

# ---- Stage A: the empty hour grid, one row per sensor per hour of its active window ----------------
con.execute(f"""
CREATE TABLE grid AS
SELECT sensor, family, cfg_pir_latest AS pir_setting,
       unnest(generate_series(date_trunc('hour', first_ts_utc),
                              date_trunc('hour', last_ts_utc),
                              INTERVAL 1 HOUR)) AS hour_utc
FROM '{SENSORS}'
""")

# ---- Stage B: summarise the messages in each hour ----------------------------------------------------
con.execute(f"""
CREATE TABLE agg AS
SELECT sensor, date_trunc('hour', ts_utc) AS hour_utc,
  -- counts
  count(*)                                   AS n_msgs,
  count(*) FILTER (msg_type = 'climate')     AS n_climate_msgs,
  count(*) FILTER (msg_type = 'event')       AS n_event_msgs,
  -- temperature
  count(temp_c) AS n_temp, avg(temp_c) AS temp_mean, min(temp_c) AS temp_min, max(temp_c) AS temp_max,
  arg_max(temp_c, ts_utc) FILTER (temp_c IS NOT NULL) AS temp_last,
  -- humidity
  count(rh) AS n_rh, avg(rh) AS rh_mean, min(rh) AS rh_min, max(rh) AS rh_max,
  arg_max(rh, ts_utc) FILTER (rh IS NOT NULL) AS rh_last,
  -- light
  avg(light) AS light_mean, max(light) AS light_max,
  -- motion (see header for the meaning per family)
  count(motion) AS n_motion, sum(motion) AS motion_sum,
  -- presence: highest code and how many messages had each code
  max(presence) AS presence_max,
  count(*) FILTER (presence = 0) AS n_presence_0,
  count(*) FILTER (presence = 1) AS n_presence_1,
  count(*) FILTER (presence = 2) AS n_presence_2,
  -- desk-sensor activity
  avg(activity_level) AS activity_mean, max(activity_level) AS activity_max,
  -- CO2 and sound (few sensors)
  avg(co2) AS co2_mean, max(co2) AS co2_max,
  avg(sound_avg) AS sound_avg_mean, max(sound_peak) AS sound_peak_max,
  -- battery: last reported value
  arg_max(batt_mv, ts_utc)     FILTER (batt_mv IS NOT NULL)     AS batt_mv_last,
  arg_max(batt_status, ts_utc) FILTER (batt_status IS NOT NULL) AS batt_status_last
FROM '{MSG}'
GROUP BY ALL
""")

# ---- Stage C: grid + summaries + time columns, then write -------------------------------------------
con.execute(f"""
COPY (
  SELECT
    g.sensor, g.family, g.hour_utc,
    timezone('Europe/Amsterdam', g.hour_utc)                 AS hour_local,
    timezone('Europe/Amsterdam', g.hour_utc)::DATE           AS local_date,
    hour(timezone('Europe/Amsterdam', g.hour_utc))           AS local_hour,
    isodow(timezone('Europe/Amsterdam', g.hour_utc))         AS local_weekday,   -- 1 = Monday ... 7 = Sunday
    CASE WHEN g.hour_utc < TIMESTAMPTZ '{SPLIT_DATE}' THEN 'train' ELSE 'test' END AS split,
    g.pir_setting,
    coalesce(a.n_msgs, 0)          AS n_msgs,
    coalesce(a.n_climate_msgs, 0)  AS n_climate_msgs,
    coalesce(a.n_event_msgs, 0)    AS n_event_msgs,
    coalesce(a.n_temp, 0)          AS n_temp, a.temp_mean, a.temp_min, a.temp_max, a.temp_last,
    coalesce(a.n_rh, 0)            AS n_rh,   a.rh_mean, a.rh_min, a.rh_max, a.rh_last,
    a.light_mean, a.light_max,
    coalesce(a.n_motion, 0)        AS n_motion, a.motion_sum,
    a.presence_max,
    coalesce(a.n_presence_0, 0)    AS n_presence_0,
    coalesce(a.n_presence_1, 0)    AS n_presence_1,
    coalesce(a.n_presence_2, 0)    AS n_presence_2,
    a.activity_mean, a.activity_max, a.co2_mean, a.co2_max, a.sound_avg_mean, a.sound_peak_max,
    a.batt_mv_last, a.batt_status_last
  FROM grid g LEFT JOIN agg a USING (sensor, hour_utc)
  ORDER BY g.sensor, g.hour_utc
) TO '{OUT.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

# ---- Stage D: checks printed for the user ---------------------------------------------------------
def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

H = OUT.as_posix()
show("1. Every message must land in exactly one hour", f"""
SELECT (SELECT count(*) FROM '{MSG}') msgs_in_step1,
       (SELECT sum(n_msgs) FROM '{H}') msgs_in_hourly,
       (SELECT count(*) FROM agg a ANTI JOIN grid g USING (sensor, hour_utc)) hours_outside_grid,
       (SELECT count(*) FROM '{H}') rows_total""")

show("2. How full the hours are, per family and split", f"""
SELECT family, split, count(DISTINCT sensor) sensors, count(*) sensor_hours,
  round(avg((n_msgs = 0)::INT), 4)  AS share_hours_no_message,
  round(avg((n_temp = 0)::INT), 4)  AS share_hours_no_temp,
  round(median(n_msgs), 1)          AS median_msgs_per_hour
FROM '{H}' GROUP BY ALL ORDER BY 1, 2""")

show("3. Value ranges (must stay inside the step 1 ranges)", f"""
SELECT family, min(temp_min) t_min, max(temp_max) t_max, min(rh_min) rh_min, max(rh_max) rh_max,
  max(light_max) light_max, max(motion_sum) motion_sum_max, max(presence_max) presence_max,
  max(activity_max) activity_max
FROM '{H}' GROUP BY 1 ORDER BY 1""")

show("4a. Example: 6 hours of one Elsys sensor (from its first full day)", f"""
SELECT sensor, hour_local, n_msgs, n_climate_msgs, n_event_msgs, n_temp, round(temp_mean,2) temp_mean,
  temp_min, temp_max, temp_last, n_motion, motion_sum, presence_max, n_presence_0, n_presence_1, n_presence_2
FROM '{H}' WHERE sensor = (SELECT min(sensor) FROM '{H}' WHERE family = 'Elsys')
  AND local_date = (SELECT min(local_date) + 1 FROM '{H}' WHERE sensor = (SELECT min(sensor) FROM '{H}' WHERE family = 'Elsys'))
  AND local_hour BETWEEN 9 AND 14
ORDER BY hour_utc""")

show("4b. Example: 6 hours of one desk (ASCII) sensor", f"""
SELECT sensor, hour_local, n_msgs, n_climate_msgs, n_event_msgs, n_temp, round(temp_mean,2) temp_mean,
  presence_max, n_presence_0, n_presence_1, n_presence_2, round(activity_mean,1) activity_mean, activity_max
FROM '{H}' WHERE sensor = (SELECT min(sensor) FROM '{H}' WHERE family = 'ASCII')
  AND local_date = DATE '2024-08-05' AND local_hour BETWEEN 9 AND 14
ORDER BY hour_utc""")

print(f"\nwritten: {OUT}  ({OUT.stat().st_size/1e6:.0f} MB)")

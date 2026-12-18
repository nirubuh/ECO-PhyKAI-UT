"""Cleaning step 3: build data/clean/sensor_5min.parquet, a regular 5-minute grid per sensor.

Inputs : data/clean/messages.parquet  (step 1: faithful messages)
         data/clean/sensors.parquet   (step 2: active window + PIR setting per sensor)
Output : data/clean/sensor_5min.parquet

Design (approved 2026-11-19):
  - sensors: Elsys + RN2483 (they report every ~5 min). ASCII desk sensors (hourly) go to step 4.
  - slots: 5 minutes, clock-aligned in UTC (00:00, 00:05, ...). Slot = [slot_start, slot_start + 5 min).
  - rows: every slot from the slot of a sensor's first message to the slot of its last message,
          also slots without any message (n_msgs = 0). Nothing is filled in.
  - values per slot (facts only, no interpretation):
        temp_c, rh, light, co2, sound_avg, batt_mv, batt_status : LAST reported value in the slot
        light_max, sound_peak_max                               : MAXIMUM in the slot
        motion : Elsys  -> SUM   (Elsys motion is a count of movements)
                 RN2483 -> MAX   (RN2483 motion is a 0/1 flag)
        presence_max : maximum presence code in the slot (Elsys only; 0/1/2)
        n_msgs, n_climate_msgs, n_event_msgs : how many messages fell in the slot
  - extra columns: split, ts_local / local hour / weekday of the slot start, PIR setting of the sensor.
  - occupancy is NOT decided here.

Run from the project root:  .venv/Scripts/python.exe analysis/clean/c03_grid_5min.py
"""
from pathlib import Path

import duckdb

MSG = "data/clean/messages.parquet"
SENSORS = "data/clean/sensors.parquet"
OUT = Path("data/clean/sensor_5min.parquet")
SPLIT_DATE = "2025-09-01 00:00:00+02"          # agreed train/test split (Amsterdam midnight)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")              # time_bucket and slot boundaries are computed in UTC

# ---- Stage A: the empty grid, one row per sensor per 5-min slot of its active window ---------------
con.execute(f"""
CREATE TABLE grid AS
SELECT sensor, family, cfg_pir_latest AS pir_setting,
       unnest(generate_series(time_bucket(INTERVAL 5 MINUTE, first_ts_utc),
                              time_bucket(INTERVAL 5 MINUTE, last_ts_utc),
                              INTERVAL 5 MINUTE)) AS slot_utc
FROM '{SENSORS}'
WHERE family IN ('Elsys', 'RN2483')
""")

# ---- Stage B: summarise the messages that fall in each slot ---------------------------------------
con.execute(f"""
CREATE TABLE agg AS
SELECT sensor, time_bucket(INTERVAL 5 MINUTE, ts_utc) AS slot_utc,
  count(*)                                   AS n_msgs,
  count(*) FILTER (msg_type = 'climate')     AS n_climate_msgs,
  count(*) FILTER (msg_type = 'event')       AS n_event_msgs,
  -- last reported value in the slot (rows without that value are skipped)
  arg_max(temp_c, ts_utc)      FILTER (temp_c IS NOT NULL)      AS temp_c,
  arg_max(rh, ts_utc)          FILTER (rh IS NOT NULL)          AS rh,
  arg_max(light, ts_utc)       FILTER (light IS NOT NULL)       AS light,
  arg_max(co2, ts_utc)         FILTER (co2 IS NOT NULL)         AS co2,
  arg_max(sound_avg, ts_utc)   FILTER (sound_avg IS NOT NULL)   AS sound_avg,
  arg_max(batt_mv, ts_utc)     FILTER (batt_mv IS NOT NULL)     AS batt_mv,
  arg_max(batt_status, ts_utc) FILTER (batt_status IS NOT NULL) AS batt_status,
  -- maximum in the slot
  max(light)      AS light_max,
  max(sound_peak) AS sound_peak_max,
  max(presence)   AS presence_max,
  -- motion: count (Elsys) is summed, flag (RN2483) takes the maximum
  CASE WHEN any_value(family) = 'Elsys' THEN sum(motion) ELSE max(motion) END AS motion
FROM '{MSG}'
WHERE family IN ('Elsys', 'RN2483')
GROUP BY ALL
""")

# ---- Stage C: grid + summaries + time columns, then write -----------------------------------------
con.execute(f"""
COPY (
  SELECT
    g.sensor, g.family, g.slot_utc,
    timezone('Europe/Amsterdam', g.slot_utc)              AS slot_local,
    hour(timezone('Europe/Amsterdam', g.slot_utc))        AS local_hour,
    isodow(timezone('Europe/Amsterdam', g.slot_utc))      AS local_weekday,   -- 1 = Monday ... 7 = Sunday
    CASE WHEN g.slot_utc < TIMESTAMPTZ '{SPLIT_DATE}' THEN 'train' ELSE 'test' END AS split,
    g.pir_setting,
    coalesce(a.n_msgs, 0)          AS n_msgs,
    coalesce(a.n_climate_msgs, 0)  AS n_climate_msgs,
    coalesce(a.n_event_msgs, 0)    AS n_event_msgs,
    a.temp_c, a.rh, a.light, a.light_max, a.motion, a.presence_max,
    a.co2, a.sound_avg, a.sound_peak_max, a.batt_mv, a.batt_status
  FROM grid g LEFT JOIN agg a USING (sensor, slot_utc)
  ORDER BY g.sensor, g.slot_utc
) TO '{OUT.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

# ---- Stage D: checks printed for the user ---------------------------------------------------------
def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

G = OUT.as_posix()
show("1. Every Elsys/RN2483 message must land in exactly one slot", f"""
SELECT (SELECT count(*) FROM '{MSG}' WHERE family IN ('Elsys','RN2483')) msgs_in_step1,
       (SELECT sum(n_msgs) FROM '{G}') msgs_in_grid,
       (SELECT count(*) FROM agg a ANTI JOIN grid g USING (sensor, slot_utc)) slots_outside_grid""")

show("2. Grid size and how full it is, per family and split", f"""
SELECT family, split, count(DISTINCT sensor) sensors, count(*) slots,
  round(avg((n_msgs = 0)::INT), 4)          AS share_slots_no_message,
  round(avg((n_climate_msgs = 0)::INT), 4)  AS share_slots_no_climate,
  round(avg((n_climate_msgs = 1)::INT), 4)  AS share_slots_1_climate,
  round(avg((n_climate_msgs >= 2)::INT), 4) AS share_slots_2plus_climate
FROM '{G}' GROUP BY ALL ORDER BY 1, 2""")

show("3. Value ranges in the grid (must stay within the step 1 ranges)", f"""
SELECT family, min(temp_c) t_min, max(temp_c) t_max, min(rh) rh_min, max(rh) rh_max,
  max(light_max) light_max, max(motion) motion_max, max(presence_max) presence_max
FROM '{G}' GROUP BY 1 ORDER BY 1""")

show("4. Example: the first 6 slots of one Elsys sensor", f"""
SELECT sensor, slot_local, n_msgs, n_climate_msgs, n_event_msgs, temp_c, rh, light, motion, presence_max
FROM '{G}' WHERE sensor = (SELECT min(sensor) FROM '{G}' WHERE family = 'Elsys')
ORDER BY slot_utc LIMIT 6""")

print(f"\nwritten: {OUT}  ({OUT.stat().st_size/1e6:.0f} MB)")

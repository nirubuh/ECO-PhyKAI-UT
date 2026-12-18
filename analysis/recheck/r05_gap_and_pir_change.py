"""Recheck 5 (read-only): (1) the longest silences per sensor, (2) the Elsys PIR setting change over time,
(3) whether motion/presence values look different before and after that change.

Reads data/clean/messages.parquet and the raw config messages. Writes nothing.
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 200)

RAW = "data/eemcs-ecokai.parquet"
MSG = "data/clean/messages.parquet"
con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")


def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))


# ---- 1. Longest silences ------------------------------------------------------------------------
show("1. The 10 longest silences (any message type), with start and end in Amsterdam time", f"""
WITH g AS (
  SELECT sensor, family, lag(ts_local) OVER w AS silence_start, ts_local AS silence_end,
         epoch(ts_utc - lag(ts_utc) OVER w) / 3600.0 AS gap_hours
  FROM '{MSG}' WINDOW w AS (PARTITION BY sensor ORDER BY ts_utc))
SELECT sensor, family, silence_start, silence_end, round(gap_hours, 1) AS gap_hours, round(gap_hours / 24, 1) AS gap_days
FROM g WHERE gap_hours IS NOT NULL ORDER BY gap_hours DESC LIMIT 10""")

# ---- 2. PIR setting timeline --------------------------------------------------------------------
con.execute(f"""
CREATE TABLE cfg AS
SELECT sensor, time_received AS ts, PirCfg AS pir
FROM '{RAW}' WHERE SendPer IS NOT NULL""")

show("2a. Config messages per month and PIR value (how many messages, how many sensors)", """
SELECT strftime(ts, '%Y-%m') AS mon, pir, count(*) msgs, count(DISTINCT sensor) sensors
FROM cfg GROUP BY ALL ORDER BY 1, 2""")

con.execute("""
CREATE TABLE changes AS
SELECT sensor, ts, lag(pir) OVER (PARTITION BY sensor ORDER BY ts) AS pir_before, pir AS pir_after
FROM cfg QUALIFY pir_before IS DISTINCT FROM pir_after AND pir_before IS NOT NULL""")

show("2b. Every change of the PIR value in a sensor's config messages", """
SELECT sensor, ts AS changed_at, pir_before, pir_after FROM changes ORDER BY ts, sensor""")

show("2c. Sensors whose config messages only ever show one PIR value", """
SELECT pir, count(*) sensors FROM (SELECT sensor, any_value(pir) pir FROM cfg GROUP BY 1 HAVING count(DISTINCT pir) = 1)
GROUP BY 1 ORDER BY 1""")

# ---- 3. Motion/presence before vs after the first change to 5 -------------------------------------
show("3. Motion and presence in the 30 days before vs after each sensor's first change to PIR = 5", f"""
WITH first5 AS (SELECT sensor, min(ts) AS t5 FROM changes WHERE pir_after = 5 GROUP BY 1),
w AS (
  SELECT m.sensor, CASE WHEN m.ts_utc < f.t5 THEN 'before' ELSE 'after' END AS period,
         m.motion, m.presence, m.msg_type
  FROM '{MSG}' m JOIN first5 f USING (sensor)
  WHERE m.ts_utc BETWEEN f.t5 - INTERVAL 30 DAY AND f.t5 + INTERVAL 30 DAY)
SELECT period, count(DISTINCT sensor) sensors, count(*) msgs,
  round(avg((msg_type = 'event')::INT), 3)        AS share_event_msgs,
  round(avg((motion > 0)::INT), 3)                AS share_motion_gt0,
  round(avg(motion) FILTER (motion > 0), 2)       AS mean_motion_when_gt0,
  round(avg((presence >= 1)::INT), 3)             AS share_presence_ge1,
  round(count(*) / count(DISTINCT sensor) / 30.0, 1) AS msgs_per_sensor_day
FROM w GROUP BY 1 ORDER BY 1 DESC""")

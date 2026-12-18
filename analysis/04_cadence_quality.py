"""Reporting cadence, coverage gaps and data-quality issues per sensor family."""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

con = duckdb.connect()
con.execute("CREATE VIEW profile AS SELECT * FROM read_csv('analysis/out/sensor_profile.csv')")
con.execute("""
CREATE TABLE readings AS
SELECT r.*, p.family || ' / ' || p.signature AS kind
FROM 'data/eemcs-ecokai.parquet' r JOIN profile p USING (sensor)
WHERE r.SendPer IS NULL AND r.hw_ver IS NULL
""")
con.execute("""
CREATE TABLE gaps AS
SELECT kind, sensor, time_received,
       epoch(time_received - lag(time_received) OVER (PARTITION BY sensor ORDER BY time_received)) AS gap_s
FROM readings
""")

print("== Inter-message interval (seconds) per sensor kind")
print(con.execute("""
SELECT kind,
  round(quantile_cont(gap_s, 0.10)) p10, round(quantile_cont(gap_s, 0.5)) median,
  round(quantile_cont(gap_s, 0.90)) p90, round(quantile_cont(gap_s, 0.99)) p99,
  round(avg((gap_s < 60)::INT), 3)        AS share_lt_1min,
  round(avg((gap_s > 3600)::INT), 4)      AS share_gt_1h,
  round(sum(CASE WHEN gap_s > 6*3600 THEN gap_s END)/86400) AS outage_days_total
FROM gaps WHERE gap_s IS NOT NULL GROUP BY kind ORDER BY kind
""").df().to_string())

print("\n== Messages per sensor per active day, and day coverage")
print(con.execute("""
WITH days AS (SELECT kind, sensor, time_received::DATE d, count(*) n FROM readings GROUP BY ALL),
span AS (SELECT kind, sensor, count(*) active_days, avg(n) msgs_per_day,
                datediff('day', min(d), max(d)) + 1 span_days FROM days GROUP BY ALL)
SELECT kind, count(*) sensors, round(avg(msgs_per_day)) msgs_per_day,
       round(avg(active_days / span_days), 3) day_coverage
FROM span GROUP BY kind ORDER BY kind
""").df().to_string())

print("\n== Data-quality flags")
print(con.execute("""
SELECT kind,
  count(*) rows,
  sum((temp_c < 5 OR temp_c > 45)::INT)       AS temp_out_of_range,
  sum((humidity <= 0 OR humidity > 100)::INT) AS rh_out_of_range,
  sum((light > 2000)::INT)                    AS light_gt_2000,
  sum((presence > 2)::INT)                    AS presence_invalid,
  sum((activity_level = 255)::INT)            AS activity_255,
  sum((batt_mv < 3000)::INT)                  AS low_battery_rows,
  sum((batt_status = 0)::INT)                 AS batt_status_0
FROM readings GROUP BY kind ORDER BY kind
""").df().to_string())
print("\nexact duplicate (sensor, time_received) rows:",
      con.execute("SELECT count(*) - count(DISTINCT (sensor, time_received)) FROM readings").fetchone()[0])

print("\n== Motion value distribution per kind (is it a count or a flag?)")
print(con.execute("""
SELECT kind, round(avg((motion=0)::INT),3) zero, round(avg((motion=1)::INT),3) one,
       round(avg((motion>1)::INT),3) gt1, max(motion) max_motion,
       round(avg((presence=0)::INT),3) pres0, round(avg((presence=1)::INT),3) pres1, round(avg((presence=2)::INT),3) pres2
FROM readings WHERE motion IS NOT NULL OR presence IS NOT NULL GROUP BY kind ORDER BY kind
""").df().to_string())

print("\n== Message types inside Elsys presence sensors (periodic vs event uplinks)")
print(con.execute("""
SELECT (temp_c IS NOT NULL) has_climate, count(*) n,
       round(quantile_cont(gap_s,0.5)) median_gap_s
FROM gaps g JOIN readings r USING (sensor, time_received)
WHERE r.kind LIKE 'Elsys / T/RH+light+motion+presence' GROUP BY 1
""").df().to_string())

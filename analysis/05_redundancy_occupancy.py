"""How redundant is the periodic climate data, how slowly does it change, and when are rooms empty?"""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")
con.execute("CREATE VIEW profile AS SELECT * FROM read_csv('analysis/out/sensor_profile.csv')")
con.execute("""
CREATE TABLE climate AS
SELECT r.sensor, p.family, r.time_received, r.temp_c, r.humidity, r.light, r.motion, r.presence, r.co2,
       r.temp_c - lag(r.temp_c) OVER w AS d_temp,
       r.humidity - lag(r.humidity) OVER w AS d_rh,
       epoch(r.time_received - lag(r.time_received) OVER w) AS gap_s
FROM 'data/eemcs-ecokai.parquet' r JOIN profile p USING (sensor)
WHERE r.temp_c BETWEEN 5 AND 45 AND r.humidity BETWEEN 1 AND 100
WINDOW w AS (PARTITION BY r.sensor ORDER BY r.time_received)
""")

print("== 1. How much does climate change between consecutive climate messages?")
print(con.execute("""
SELECT family,
  round(avg((d_temp = 0)::INT),3)               AS temp_identical,
  round(avg((abs(d_temp) < 0.2)::INT),3)         AS temp_change_lt_0_2C,
  round(avg((abs(d_rh) < 1)::INT),3)             AS rh_change_lt_1pct,
  round(avg((abs(d_temp) < 0.2 AND abs(d_rh) < 2)::INT),3) AS both_below_deadband,
  round(quantile_cont(abs(d_temp),0.99),2)       AS p99_abs_dT
FROM climate WHERE gap_s BETWEEN 240 AND 360 GROUP BY family ORDER BY family
""").df().to_string())

print("\n== 2. Thermal timescale: |dT| over increasing horizons (Elsys + RN2483, hourly-resampled)")
con.execute("""
CREATE TABLE hourly AS
SELECT sensor, family, time_bucket(INTERVAL 1 HOUR, time_received) AS hour,
       avg(temp_c) temp, avg(humidity) rh, max(light) light_max,
       sum(coalesce(motion,0)) motion_sum, max(coalesce(presence,0)) presence_max,
       count(*) msgs, avg(co2) co2
FROM climate GROUP BY ALL
""")
print(con.execute("""
WITH lagged AS (
  SELECT family, temp,
    temp - lag(temp, 1) OVER w AS d1, temp - lag(temp, 3) OVER w AS d3,
    temp - lag(temp, 6) OVER w AS d6
  FROM hourly WHERE family <> 'ASCII-EUI (5416...)' WINDOW w AS (PARTITION BY sensor ORDER BY hour))
SELECT 'median |dT| (C)' stat, round(median(abs(d1)),2) h1, round(median(abs(d3)),2) h3, round(median(abs(d6)),2) h6 FROM lagged
UNION ALL
SELECT 'p95 |dT| (C)', round(quantile_cont(abs(d1),.95),2), round(quantile_cont(abs(d3),.95),2), round(quantile_cont(abs(d6),.95),2) FROM lagged
""").df().to_string())

print("\n== 3. Occupancy: share of sensor-hours with any motion/presence, by day type and hour band")
con.execute("""
CREATE TABLE occ AS
SELECT *, (motion_sum > 0 OR presence_max >= 1) AS occupied,
       isodow(hour) >= 6 AS weekend, hour(hour) AS hod
FROM hourly
""")
print(con.execute("""
SELECT CASE WHEN weekend THEN 'weekend' ELSE 'weekday' END AS day_type,
  CASE WHEN hod BETWEEN 8 AND 17 THEN '08-18' WHEN hod BETWEEN 18 AND 22 THEN '18-23' ELSE '23-08' END AS band,
  round(avg(occupied::INT),3) occupied_share, count(*) sensor_hours,
  round(sum(msgs) / sum(sum(msgs)) OVER (), 3) AS share_of_all_messages
FROM occ GROUP BY ALL ORDER BY 1, 2
""").df().to_string())
print("overall share of sensor-hours unoccupied:",
      con.execute("SELECT round(1-avg(occupied::INT),3) FROM occ").fetchone()[0])

print("\n== 4. Waste proxies per family")
print(con.execute("""
SELECT family,
  round(avg((NOT occupied AND light_max > 50)::INT),4)                AS light_on_empty_share,
  round(avg((NOT occupied AND (hod < 7 OR hod > 21 OR weekend) AND light_max > 50)::INT),4) AS light_on_empty_offhours,
  round(avg((NOT occupied AND temp > 22.5)::INT),4)                    AS warm_while_empty,
  round(avg((occupied AND temp < 19)::INT),4)                          AS cold_while_occupied
FROM occ GROUP BY family ORDER BY family
""").df().to_string())
print("\nTop 10 sensors: light >50 lux while empty off-hours (share of their off-hours)")
print(con.execute("""
SELECT sensor, family, round(avg((NOT occupied AND light_max > 50)::INT),3) light_on_empty, count(*) offhours
FROM occ WHERE (hod < 7 OR hod > 21 OR weekend) GROUP BY ALL ORDER BY 3 DESC LIMIT 10
""").df().to_string())
con.execute("COPY occ TO 'analysis/out/sensor_hourly.parquet' (FORMAT parquet)")

print("\n== 5. CO2 sensor: how often is ventilation demand real?")
print(con.execute("""
SELECT round(avg((co2 > 800)::INT),4) share_gt_800ppm, round(avg((co2 > 1000)::INT),4) share_gt_1000,
       round(avg(CASE WHEN occupied THEN co2 END)) mean_co2_occupied, round(avg(CASE WHEN NOT occupied THEN co2 END)) mean_co2_empty,
       round(corr(co2, motion_sum),3) corr_co2_motion
FROM occ WHERE co2 IS NOT NULL
""").df().to_string())

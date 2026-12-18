"""Recheck 1 (read-only): raw data quality, message types and field meanings per sensor family.

Nothing is written to disk; every result is printed.
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.execute("""
CREATE VIEW raw AS
SELECT *,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys'
       WHEN sensor LIKE '0004A30B00%' THEN 'RN2483'
       WHEN sensor LIKE '35343136%'   THEN 'ASCII'
       ELSE 'other' END AS family,
  CASE WHEN SendPer IS NOT NULL THEN 'config'
       WHEN hw_ver  IS NOT NULL THEN 'version'
       WHEN temp_c  IS NOT NULL THEN 'climate'
       ELSE 'event_only' END AS msg_type
FROM 'data/eemcs-ecokai.parquet'
""")

def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

show("1. Message types per family", """
SELECT family, msg_type, count(*) rows, count(DISTINCT sensor) sensors
FROM raw GROUP BY ALL ORDER BY 1, 2""")

show("2. What do 'event_only' rows contain? (share of rows with each field filled)", """
SELECT family, count(*) rows,
  round(avg((motion IS NOT NULL)::INT),3) motion, round(avg((presence IS NOT NULL)::INT),3) presence,
  round(avg((light IS NOT NULL)::INT),3) light, round(avg((activity_level IS NOT NULL)::INT),3) activity,
  round(avg((batt_mv IS NOT NULL OR batt_status IS NOT NULL)::INT),3) battery,
  round(avg((co2 IS NOT NULL)::INT),3) co2, round(avg((debug_info IS NOT NULL)::INT),3) debug
FROM raw WHERE msg_type='event_only' GROUP BY 1 ORDER BY 1""")

show("3. Temperature tails per family (climate rows)", """
SELECT family, count(*) rows,
  sum((temp_c < 10)::INT) lt10, sum((temp_c BETWEEN 10 AND 15)::INT) t10_15,
  sum((temp_c > 35 AND temp_c <= 45)::INT) t35_45, sum((temp_c > 45)::INT) gt45,
  min(temp_c) min_t, quantile_cont(temp_c,0.001) p0_1, median(temp_c) med,
  quantile_cont(temp_c,0.999) p99_9, max(temp_c) max_t
FROM raw WHERE msg_type='climate' GROUP BY 1 ORDER BY 1""")

show("4. Humidity tails per family", """
SELECT family, sum((humidity = 0)::INT) rh0, sum((humidity BETWEEN 1 AND 9)::INT) rh1_9,
  sum((humidity BETWEEN 91 AND 100)::INT) rh91_100, sum((humidity > 100)::INT) gt100,
  min(humidity) min_rh, median(humidity) med_rh, max(humidity) max_rh
FROM raw WHERE msg_type='climate' GROUP BY 1 ORDER BY 1""")

show("5. Which sensors produce the bad temperatures (>45 or <10 °C)?", """
SELECT sensor, family, count(*) bad_rows, min(temp_c), max(temp_c),
  min(time_received)::DATE first_bad, max(time_received)::DATE last_bad
FROM raw WHERE msg_type='climate' AND (temp_c > 45 OR temp_c < 10) GROUP BY ALL ORDER BY 3 DESC""")

show("6. Motion: value distribution per family (count or flag?)", """
SELECT family, msg_type, count(*) rows, round(avg((motion=0)::INT),3) m0, round(avg((motion=1)::INT),3) m1,
  round(avg((motion>1)::INT),3) m_gt1, max(motion) max_m
FROM raw WHERE motion IS NOT NULL GROUP BY ALL ORDER BY 1,2""")

show("7. Presence values per family and message type", """
SELECT family, msg_type, presence, count(*) rows FROM raw WHERE presence IS NOT NULL GROUP BY ALL ORDER BY 1,2,3""")

show("8. Do motion and presence agree? (Elsys climate rows that have both)", """
SELECT presence, count(*) rows, round(avg((motion>0)::INT),3) share_motion_gt0, round(avg(motion),2) mean_motion
FROM raw WHERE family='Elsys' AND msg_type='climate' AND presence IS NOT NULL AND motion IS NOT NULL
GROUP BY 1 ORDER BY 1""")

show("9. Exact duplicates and same-timestamp rows", """
SELECT count(*) - count(DISTINCT (sensor, time_received)) same_sensor_same_time FROM raw""")

show("10. Light: units/scale per family (climate rows)", """
SELECT family, round(avg((light=0)::INT),3) zero, median(light) med, quantile_cont(light,0.99) p99, max(light) mx,
  round(avg((light <> round(light))::INT),3) non_integer
FROM raw WHERE msg_type='climate' AND light IS NOT NULL GROUP BY 1 ORDER BY 1""")

"""Recheck 2 (read-only): reporting rhythm, gaps, active windows, humidity outliers, battery, DST."""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.execute("""
CREATE TABLE r AS
SELECT sensor, time_received, temp_c, humidity, motion, presence, batt_mv, batt_status,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys' WHEN sensor LIKE '0004A30B00%' THEN 'RN2483'
       WHEN sensor LIKE '35343136%' THEN 'ASCII' END AS family,
  CASE WHEN temp_c IS NOT NULL THEN 'climate' ELSE 'event_only' END AS msg_type
FROM 'data/eemcs-ecokai.parquet' WHERE SendPer IS NULL AND hw_ver IS NULL
""")

def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

show("1. Gap between consecutive CLIMATE messages (seconds)", """
WITH g AS (SELECT family, epoch(time_received - lag(time_received) OVER (PARTITION BY sensor ORDER BY time_received)) gap
           FROM r WHERE msg_type='climate')
SELECT family, round(quantile_cont(gap,.05)) p5, round(median(gap)) med, round(quantile_cont(gap,.95)) p95,
  round(avg((gap<240)::INT),3) lt4min, round(avg((gap BETWEEN 240 AND 360)::INT),3) about5min,
  round(avg((gap>3600)::INT),4) gt1h, round(sum(CASE WHEN gap>6*3600 THEN gap END)/86400) outage_days
FROM g WHERE gap IS NOT NULL GROUP BY 1 ORDER BY 1""")

show("2. Active window per sensor: how many cover the train and test periods?", """
WITH s AS (SELECT sensor, family, min(time_received)::DATE first_day, max(time_received)::DATE last_day,
                  count(DISTINCT time_received::DATE) active_days FROM r GROUP BY ALL)
SELECT family, count(*) sensors,
  sum((first_day <= DATE '2024-09-01' AND last_day >= DATE '2025-08-31')::INT) full_train,
  sum((first_day <= DATE '2025-09-30' AND last_day >= DATE '2026-03-01')::INT) full_test,
  sum((last_day < DATE '2025-09-01')::INT) train_only,
  sum((first_day >= DATE '2025-09-01')::INT) test_only
FROM s GROUP BY 1 ORDER BY 1""")

show("3. When do sensors start and stop? (count of sensors by first/last month)", """
WITH s AS (SELECT sensor, family, date_trunc('month', min(time_received))::DATE f, date_trunc('month', max(time_received))::DATE l FROM r GROUP BY ALL)
SELECT 'start' what, family, f AS month, count(*) n FROM s WHERE f > DATE '2024-08-01' GROUP BY ALL
UNION ALL
SELECT 'stop', family, l, count(*) FROM s WHERE l < DATE '2026-03-01' GROUP BY ALL ORDER BY 1,3,2""")

show("4. RN2483 humidity > 90 %: which sensors, how long?", """
SELECT sensor, count(*) rows, min(time_received)::DATE first, max(time_received)::DATE last, max(humidity) max_rh,
  round(avg(temp_c),1) mean_temp
FROM r WHERE family='RN2483' AND humidity > 90 GROUP BY 1 ORDER BY 2 DESC LIMIT 10""")

show("5. Battery: low readings per family", """
SELECT family, count(*) rows, sum((batt_mv < 3000)::INT) mv_lt_3000, sum((batt_mv < 2800)::INT) mv_lt_2800,
  sum((batt_status = 0)::INT) status_0, count(DISTINCT CASE WHEN batt_mv < 3000 OR batt_status=0 THEN sensor END) sensors_affected
FROM r GROUP BY 1 ORDER BY 1""")

show("6. Do low-battery rows look different? (temp/RH of RN2483 by batt_status)", """
SELECT batt_status, count(*) rows, round(avg(temp_c),2) mean_t, round(stddev(temp_c),2) sd_t, round(avg(humidity),1) mean_rh
FROM r WHERE family='RN2483' AND msg_type='climate' GROUP BY 1""")

show("7. Daylight-saving: hours that appear twice when converted to Amsterdam time", """
WITH h AS (SELECT DISTINCT date_trunc('hour', time_received) utc_hour FROM r)
SELECT strftime(timezone('Europe/Amsterdam', utc_hour), '%Y-%m-%d %H:00') local_hour, count(*) utc_hours
FROM h GROUP BY 1 HAVING count(*) > 1 ORDER BY 1""")

show("8. Days where fewer than 80 % of the sensors that should be active actually reported (Amsterdam dates)", """
WITH loc AS (SELECT sensor, timezone('Europe/Amsterdam', time_received)::DATE AS d_day FROM r),
win AS (SELECT sensor, min(d_day) f, max(d_day) l FROM loc GROUP BY 1),
cal AS (SELECT unnest(generate_series(DATE '2024-08-01', DATE '2026-03-04', INTERVAL 1 DAY))::DATE AS d_day),
expected AS (SELECT cal.d_day, count(*) n_expected FROM cal JOIN win ON cal.d_day BETWEEN win.f AND win.l GROUP BY 1),
seen AS (SELECT d_day, count(DISTINCT sensor) n_seen FROM loc GROUP BY 1)
SELECT e.d_day, e.n_expected, coalesce(s.n_seen,0) n_seen, round(coalesce(s.n_seen,0)/e.n_expected,2) share
FROM expected e LEFT JOIN seen s USING (d_day)
WHERE coalesce(s.n_seen,0) < 0.8*e.n_expected ORDER BY 1""")

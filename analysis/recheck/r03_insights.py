"""Recheck 3 (read-only): insights I1-I3 recomputed on the agreed TEST period (2025-09-01 -> 2026-03-04),
with event-only messages included for occupancy and known-faulty rows excluded.

Provisional cleaning used here (to be agreed before the real cleaning step):
  - drop config/version messages
  - drop ASCII sensor 353431366B377A04 rows with temp 615.36 or RH 0
  - drop RN2483 sensor 0004A30B001E4019 humidity while it reads > 90 % (2025-05-25 .. 2025-09-21) and RH > 100 anywhere
Occupancy per message: Elsys -> presence >= 1 if presence present, else motion > 0; RN2483 -> motion = 1; ASCII -> presence >= 1.
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)

con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")
con.execute("""
CREATE TABLE r AS
SELECT sensor, time_received AS ts,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys' WHEN sensor LIKE '0004A30B00%' THEN 'RN2483' ELSE 'ASCII' END AS family,
  CASE WHEN temp_c > 45 THEN NULL ELSE temp_c END AS temp_c,
  CASE WHEN humidity = 0 OR humidity > 100 OR (sensor = '0004A30B001E4019' AND humidity > 90) THEN NULL ELSE humidity END AS rh,
  motion, presence, light
FROM 'data/eemcs-ecokai.parquet'
WHERE SendPer IS NULL AND hw_ver IS NULL
  AND time_received >= TIMESTAMPTZ '2025-09-01 00:00:00+02' AND time_received < TIMESTAMPTZ '2026-03-05 00:00:00+01'
""")
con.execute("""
ALTER TABLE r ADD COLUMN occ BOOLEAN;
UPDATE r SET occ = CASE
  WHEN family = 'Elsys'  THEN coalesce(presence >= 1, motion > 0)
  WHEN family = 'RN2483' THEN motion = 1
  ELSE presence >= 1 END;
""")

def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

show("0. Test-period size", """
SELECT family, count(*) msgs, count(temp_c) climate_msgs, count(*) - count(temp_c) event_msgs, count(DISTINCT sensor) sensors
FROM r GROUP BY 1 ORDER BY 1""")

show("I1. Change between consecutive climate messages 4-6 min apart", """
WITH c AS (SELECT family, temp_c - lag(temp_c) OVER w dT, rh - lag(rh) OVER w dRH,
                  epoch(ts - lag(ts) OVER w) gap
           FROM r WHERE temp_c IS NOT NULL WINDOW w AS (PARTITION BY sensor ORDER BY ts))
SELECT family, count(*) pairs,
  round(avg((dT = 0)::INT),3) temp_identical,
  round(avg((abs(dT) < 0.2)::INT),3) dT_lt_0_2,
  round(avg((abs(dRH) < 2)::INT),3) dRH_lt_2,
  round(avg((abs(dT) < 0.2 AND abs(dRH) < 2)::INT),3) both_below_deadband
FROM c WHERE gap BETWEEN 240 AND 360 AND dRH IS NOT NULL GROUP BY 1 ORDER BY 1""")

con.execute("""
CREATE TABLE hourly AS
SELECT sensor, family, date_trunc('hour', ts) AS hr, avg(temp_c) temp, avg(rh) rh,
  bool_or(occ) occupied, count(*) msgs, count(temp_c) climate_msgs
FROM r GROUP BY ALL""")

show("I2. Thermal speed: |change of hourly mean temperature| over 1, 3, 6 h (Elsys + RN2483)", """
WITH l AS (SELECT temp - lag(temp,1) OVER w d1, temp - lag(temp,3) OVER w d3, temp - lag(temp,6) OVER w d6
           FROM hourly WHERE family <> 'ASCII' WINDOW w AS (PARTITION BY sensor ORDER BY hr))
SELECT 'median' stat, round(median(abs(d1)),2) h1, round(median(abs(d3)),2) h3, round(median(abs(d6)),2) h6 FROM l
UNION ALL SELECT 'p95', round(quantile_cont(abs(d1),.95),2), round(quantile_cont(abs(d3),.95),2), round(quantile_cont(abs(d6),.95),2) FROM l
UNION ALL SELECT 'p99', round(quantile_cont(abs(d1),.99),2), round(quantile_cont(abs(d3),.99),2), round(quantile_cont(abs(d6),.99),2) FROM l""")

show("I3a. Share of sensor-hours with any occupancy signal, per family", """
SELECT family, count(*) sensor_hours, round(avg(occupied::INT),3) occupied_share FROM hourly GROUP BY 1 ORDER BY 1""")

show("I3b. Occupied share and share of all messages by day type / time band (Elsys + RN2483)", """
SELECT CASE WHEN isodow(hr) >= 6 THEN 'weekend' ELSE 'weekday' END day_type,
  CASE WHEN hour(hr) BETWEEN 8 AND 17 THEN '08-18' WHEN hour(hr) BETWEEN 18 AND 22 THEN '18-23' ELSE '23-08' END band,
  round(avg(occupied::INT),3) occupied_share,
  round(sum(msgs) / sum(sum(msgs)) OVER (), 3) share_of_messages,
  round(sum(CASE WHEN NOT occupied THEN msgs END) / sum(sum(msgs)) OVER (), 3) share_of_messages_in_empty_hours
FROM hourly WHERE family <> 'ASCII' GROUP BY ALL ORDER BY 1, 2""")

show("I3c. Messages sent while the room is empty (whole test period)", """
SELECT family, round(sum(CASE WHEN NOT occupied THEN msgs END)/sum(msgs),3) msgs_in_empty_hours FROM hourly GROUP BY 1 ORDER BY 1""")

show("Extra: how often does the occupancy state flip per sensor-day?", """
WITH f AS (SELECT sensor, family, ts, (occ <> lag(occ) OVER (PARTITION BY sensor ORDER BY ts))::INT flip FROM r WHERE occ IS NOT NULL),
d AS (SELECT family, sensor, ts::DATE dd, sum(flip) flips, count(*) msgs FROM f GROUP BY ALL)
SELECT family, round(avg(flips),1) flips_per_sensor_day, round(median(flips),1) median_flips, round(avg(msgs),1) msgs_per_sensor_day
FROM d GROUP BY 1 ORDER BY 1""")

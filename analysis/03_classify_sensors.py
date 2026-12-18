"""Group the 108 sensors into device families by EUI prefix and the fields they report."""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

con = duckdb.connect()
con.execute("CREATE VIEW raw AS SELECT * FROM 'data/eemcs-ecokai.parquet'")
con.execute("""
CREATE TABLE sensor_profile AS
WITH data_rows AS (
  SELECT * FROM raw WHERE SendPer IS NULL AND hw_ver IS NULL   -- drop config/status uplinks
),
per_sensor AS (
  SELECT
    sensor,
    CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys'
         WHEN sensor LIKE '0004A30B00%' THEN 'RN2483-based'
         WHEN sensor LIKE '35343136%'   THEN 'ASCII-EUI (5416...)'
         ELSE 'other' END                                AS family,
    count(*)                                             AS messages,
    min(time_received)::DATE AS first_day, max(time_received)::DATE AS last_day,
    avg((temp_c IS NOT NULL)::INT)    AS has_temp,
    avg((light IS NOT NULL)::INT)     AS has_light,
    avg((motion IS NOT NULL)::INT)    AS has_motion,
    avg((presence IS NOT NULL)::INT)  AS has_presence,
    avg((co2 IS NOT NULL)::INT)       AS has_co2,
    avg((sound_avg IS NOT NULL)::INT) AS has_sound,
    avg((activity_level IS NOT NULL)::INT) AS has_activity,
    avg((ir_internal_temp IS NOT NULL)::INT) AS has_ir,
    avg((batt_mv IS NOT NULL)::INT)   AS has_batt_mv
  FROM data_rows GROUP BY sensor
)
SELECT per_sensor.*, totals.all_messages, totals.config_messages, totals.version_messages,
  concat_ws('+',
    CASE WHEN has_temp     > .1 THEN 'T/RH' END,
    CASE WHEN has_light    > .1 THEN 'light' END,
    CASE WHEN has_motion   > .1 THEN 'motion' END,
    CASE WHEN has_presence > .1 THEN 'presence' END,
    CASE WHEN has_co2      > .1 THEN 'CO2' END,
    CASE WHEN has_sound    > .1 THEN 'sound' END,
    CASE WHEN has_activity > .1 THEN 'activity' END,
    CASE WHEN has_ir       > .01 THEN 'IR-temp' END) AS signature
FROM per_sensor
JOIN (SELECT sensor, count(*) AS all_messages,                       -- every row, nothing filtered
             count(SendPer) AS config_messages, count(hw_ver) AS version_messages
      FROM raw GROUP BY sensor) totals USING (sensor)
""")
print("rows covered by catalogue:", con.execute("SELECT sum(all_messages) FROM sensor_profile").fetchone()[0])
con.execute("COPY sensor_profile TO 'analysis/out/sensor_profile.csv' (HEADER)")
print(con.execute("""
SELECT family, signature, count(*) AS sensors, sum(messages) AS messages,
       min(first_day) AS first_seen, max(last_day) AS last_seen
FROM sensor_profile GROUP BY ALL ORDER BY family, sensors DESC
""").df().to_string())
print()
print("config/status uplinks:", con.execute(
  "SELECT count(*) FILTER (SendPer IS NOT NULL), count(*) FILTER (hw_ver IS NOT NULL) FROM raw").fetchall())
print(con.execute("""
SELECT SensorType, count(DISTINCT sensor) sensors, min(SplPer) min_spl, max(SplPer) max_spl,
       list(DISTINCT PirCfg) pir_cfg FROM raw WHERE SensorType IS NOT NULL GROUP BY 1 ORDER BY 1""").df().to_string())

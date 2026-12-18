"""Create small, browsable sample files of the CFM sensor data for Data Wrangler / Rainbow CSV."""
import duckdb

con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")
FULL = "data/eemcs-ecokai.parquet"
PROFILE = "analysis/out/sensor_profile.csv"

# One ordinary teaching week (Mon 10 - Sun 16 March 2025), every sensor, every field
con.execute(f"""
COPY (
  SELECT r.sensor, p.family, r.* EXCLUDE (sensor)
  FROM '{FULL}' r LEFT JOIN read_csv('{PROFILE}') p USING (sensor)
  WHERE r.time_received >= TIMESTAMPTZ '2025-03-10 00:00:00+01' AND r.time_received < TIMESTAMPTZ '2025-03-17 00:00:00+01'
  ORDER BY r.sensor, r.time_received
) TO 'data/samples/one_week_all_sensors_2025-03-10.csv' (HEADER)
""")

# One example sensor of each type for that week: easiest way to see how each device behaves
con.execute(f"""
COPY (
  WITH pick AS (SELECT family, signature, min(sensor) AS sensor FROM read_csv('{PROFILE}') GROUP BY ALL)
  SELECT p.family, p.signature, r.*
  FROM '{FULL}' r JOIN pick p USING (sensor)
  WHERE r.time_received >= TIMESTAMPTZ '2025-03-10 00:00:00+01' AND r.time_received < TIMESTAMPTZ '2025-03-17 00:00:00+01'
  ORDER BY p.family, p.signature, r.time_received
) TO 'data/samples/one_sensor_per_type_one_week.csv' (HEADER)
""")

# Sensor catalogue: which device, which fields, active from/to
con.execute(f"""
COPY (
  SELECT sensor, family, signature AS fields_reported, first_day, last_day,
         all_messages, messages AS measurement_messages, config_messages, version_messages
  FROM read_csv('{PROFILE}') ORDER BY family, signature, sensor
) TO 'data/samples/sensor_catalogue.csv' (HEADER)
""")

for name in ["one_week_all_sensors_2025-03-10.csv", "one_sensor_per_type_one_week.csv", "sensor_catalogue.csv"]:
    rows = con.execute(f"SELECT count(*) FROM 'data/samples/{name}'").fetchone()[0]
    print(f"{name}: {rows:,} rows")

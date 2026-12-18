"""Relate campus occupancy (from the room sensors) to hourly building energy use."""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)

con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")
con.execute("CREATE VIEW occ AS SELECT * FROM 'analysis/out/sensor_hourly.parquet'")
con.execute("""
CREATE TABLE campus_occ AS
SELECT hour, avg(occupied::INT) AS occupied_share, avg(temp) AS mean_room_temp, count(*) sensors
FROM occ GROUP BY hour HAVING count(*) >= 20
""")
con.execute("""
CREATE TABLE energy AS
SELECT building, energy_type, unit, ts AS hour, value
FROM 'data/building_energy_hourly.parquet'
""")

print("== Data health of building series (share of zero hours)")
print(con.execute("""
SELECT building, energy_type, unit, round(avg((value = 0)::INT),3) zero_share, round(avg(value),2) mean
FROM energy GROUP BY ALL ORDER BY building, energy_type
""").df().to_string(index=False))

print("\n== Correlation of hourly energy with sensor-measured occupancy (non-zero hours)")
print(con.execute("""
SELECT e.building, e.energy_type,
  round(corr(e.value, o.occupied_share),3) AS corr_occupancy,
  round(corr(e.value, o.mean_room_temp),3) AS corr_room_temp,
  count(*) n_hours
FROM energy e JOIN campus_occ o USING (hour)
WHERE e.value > 0
GROUP BY ALL ORDER BY e.energy_type, corr_occupancy DESC
""").df().to_string(index=False))

print("\n== Energy used while the sensed rooms are mostly empty (<10% sensors occupied)")
print(con.execute("""
SELECT e.building, e.energy_type, any_value(e.unit) unit,
  round(sum(CASE WHEN o.occupied_share < 0.10 THEN e.value END) / sum(e.value), 3) AS share_energy_in_empty_hours,
  round(avg((o.occupied_share < 0.10)::INT), 3) AS share_of_hours_empty,
  round(avg(CASE WHEN o.occupied_share < 0.10 THEN e.value END) / avg(CASE WHEN o.occupied_share >= 0.30 THEN e.value END), 2) AS empty_to_busy_load_ratio
FROM energy e JOIN campus_occ o USING (hour)
WHERE e.energy_type IN ('electricity','heat')   -- every building downloaded by 02_fetch_building_energy.py
GROUP BY e.building, e.energy_type ORDER BY 2, 1
""").df().to_string(index=False))

print("\n== Lights on in empty rooms at night (23:00-05:00, light > 50 lux, no motion)")
print(con.execute("""
SELECT family, round(avg((NOT occupied AND light_max > 50)::INT),4) share_night_hours,
       count(DISTINCT CASE WHEN NOT occupied AND light_max > 50 THEN sensor END) sensors_affected,
       count(DISTINCT sensor) sensors
FROM occ WHERE hod >= 23 OR hod < 5 GROUP BY family ORDER BY family
""").df().to_string(index=False))
print(con.execute("""
SELECT sensor, round(avg((NOT occupied AND light_max > 50)::INT),3) share_night_hours_lit_empty
FROM occ WHERE hod >= 23 OR hod < 5 GROUP BY sensor ORDER BY 2 DESC LIMIT 8
""").df().to_string(index=False))

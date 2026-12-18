"""Step c06: placeholder sensor -> room / building map (data/derived/sensor_map.csv).

Why
---
The raw data identifies sensors only by DevEUI; there is no room, floor or building. Until the real mapping
(from CFM / the supervisor) arrives, every sensor is treated as its own room. New analysis scripts join on this
file and group by room_id, so getting the real map means replacing this one file and re-running.

Columns
-------
    sensor      DevEUI, as in the clean tables
    family      Elsys / RN2483 / ASCII
    room_id     room identifier; placeholder = the sensor ID itself (one sensor = one room)
    building    empty until known
    room_type   empty until known (office, meeting room, lecture hall, ...)
    map_source  'placeholder_identity' here; the real map will say where it came from

Input (read only): data/clean/sensor_hourly.parquet (list of sensors and family)
Output (new file):  data/derived/sensor_map.csv  (refuses to overwrite an existing file, so a real map is never lost)
"""
from pathlib import Path

import duckdb

OUT = Path("data/derived/sensor_map.csv")
if OUT.exists():
    raise SystemExit(f"{OUT} already exists - not overwritten. Delete or rename it first if a new placeholder is wanted.")

m = duckdb.sql("""
    SELECT sensor, any_value(family) AS family, sensor AS room_id,
           CAST(NULL AS VARCHAR) AS building, CAST(NULL AS VARCHAR) AS room_type,
           'placeholder_identity' AS map_source
    FROM 'data/clean/sensor_hourly.parquet'
    GROUP BY sensor ORDER BY family, sensor
""").df()
m.to_csv(OUT, index=False)
print(m.groupby("family").size().to_string())
print(f"{len(m)} sensors written to {OUT}")

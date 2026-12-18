# `analysis/clean/` — Deterministic Data-Cleaning Pipeline (`c01..c07`)

Rebuilds all Parquet tables in `data/clean/` and `data/derived/` directly from `data/eemcs-ecokai.parquet` and `data/building_energy_hourly.parquet`.

## Run Order
1. `c01_messages.py` — Parses raw LoRaWAN payloads into typed, deduplicated message records.
2. `c02_sensors.py` — Builds the per-sensor metadata catalogue and quality flags.
3. `c03_grid_5min.py` — Resamples indoor measurements onto a uniform 5-minute time grid.
4. `c04_hourly.py` — Aggregates cleaned 5-minute data into hourly room/sensor series.
5. `c05_occupancy.py` — Derives room occupancy indicators from PIR/motion channels.
6. `c06_sensor_map.py` — Generates `data/derived/sensor_map.csv` linking sensors to attributes.
7. `c07_building_energy.py` — Aligns hourly campus building heating demand with indoor data.

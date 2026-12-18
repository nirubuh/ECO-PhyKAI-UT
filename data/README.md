# `data/` — Datasets & Derived Tables

Contains the primary climate datasets tracked via Git LFS and the directory layout for deterministically rebuilt tables.

## Core Files
- **`eemcs-ecokai.parquet`** *(Git LFS, 144.5 MB)* — Lossless Parquet copy of the UT EEMCS building LoRaWAN sensor dataset (source of truth for all climate analyses; replaces the 2.0 GB raw JSON export excluded by `.gitignore`).
- **`building_energy_hourly.parquet`** *(Git LFS, 303 KB)* — Hourly campus building heating/energy measurements.

## Subfolders
- **`clean/`** — Cleaned Parquet tables rebuilt by `analysis/clean/c01..c07` (Parquet files are gitignored to keep repository size small; `clean/README.md` documents every table).
- **`derived/`** — Derived occupancy, sensor-map, and energy tables (`sensor_map.csv` is tracked; derived Parquets are rebuilt by `c05..c07`).
- **`external/`** — External context datasets: KNMI Twente hourly weather (`knmi/`) and UT academic calendar (`ut_calendar/`).

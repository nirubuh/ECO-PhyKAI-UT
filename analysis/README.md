# `analysis/` — Data Cleaning, Replay & Simulation Pipeline

End-to-end Python analysis pipeline for the ECO-PhyKAI Smart Building Climate use case (UT EEMCS building sensor dataset).

## Subfolders
- **`clean/`** — Deterministic data-cleaning pipeline (`c01..c07`) that rebuilds `data/clean/` and `data/derived/` Parquet tables from `data/eemcs-ecokai.parquet`.
- **`recheck/`** — Data-quality audits (`r01..r07`) verifying raw coverage, cadence, gap distributions, occupancy evidence, and hold-time calibration.
- **`baseline/`** — Offline sensor-replay benchmarks (`b01..b04`) comparing always-on `B0` against adaptive quiet-window reporting (`B4`).
- **`sim/`** — Thermal physics models, building heating simulations (`s01..s23`), energy accounting (`e01..e02`), and local LLM weekly advisor (`f01`). See `sim/README.md`.
- **`external/`** — Scripts fetching KNMI Twente weather (`k01`) and UT academic calendar (`k02`).
- **`gyro/`** — Early BMI270 gyroscope calibration and verification scripts on Thingy:53.
- **`out/`** — Generated CSV/Parquet summaries and schema reports from the top-level exploratory scripts (`00..07`).

## Top-Level Scripts
- `00_schema_report.py` — Inspects raw JSON message layouts and column schemas.
- `01_to_parquet.py` / `01b_verify_parquet.py` — Converts the raw JSON export to `data/eemcs-ecokai.parquet` and verifies lossless parity.
- `02_fetch_building_energy.py` — Fetches campus building energy records.
- `03_classify_sensors.py` — Classifies sensors by measurement type and channel layout.
- `04_cadence_quality.py` — Measures per-sensor sampling intervals and dropout gaps.
- `05_redundancy_occupancy.py` — Evaluates spatial/temporal redundancy and occupancy signals.
- `06_send_policy_benchmark.py` — Early send-policy trade-off benchmark.
- `07_building_energy_link.py` — Links indoor sensor streams to hourly building heating demand.
- `make_samples.py` — Generates lightweight sample CSV/JSONL slices in `data/samples/`.
- `build_walkthrough.py` / `walkthrough.ipynb` — Interactive walkthrough notebook of the pipeline.
- `REPORT-data-kpis.md` — Summary report of dataset KPIs.
- `requirements.txt` — Analysis-specific Python packages (full pinned environment is in root `requirements.txt`).

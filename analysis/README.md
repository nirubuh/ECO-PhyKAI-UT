# `analysis/` — Data Cleaning, Replay & Simulation Pipeline

End-to-end Python analysis pipeline for the ECO-PhyKAI Smart Building Climate use case (UT EEMCS building sensor dataset).

## Replication Order
1. **`external/`** — Optional fetchers for KNMI Twente weather (`k01_knmi.py`) and UT academic calendar (`k02_ut_calendar.py`); outputs are already tracked in `data/external/`.
2. **`clean/`** — Run `c01_messages.py` through `c07_building_energy.py` in order to rebuild all `data/clean/*.parquet` and `data/derived/*.parquet` tables from `data/eemcs-ecokai.parquet`.
3. **`recheck/`** — Optional data-quality audit scripts (`r01..r07`) verifying raw coverage, cadence, occupancy evidence, and hold-time calibration.
4. **`baseline/`** — Offline sensor-replay benchmarks (`b01..b04`) comparing always-on `B0` against adaptive quiet-window reporting (`B4`). Key command:
   ```powershell
   python analysis/baseline/b04_reactive_quiet.py --hb 1
   ```
5. **`sim/`** — 1R1C thermal physics models (`plant.py`, `s01..s09`), planner comparisons (`s10..s19`), final System Design v4 controller (`s20..s23`), full energy/pipeline balance (`e01..e02`), and local LLM weekly advisor (`f01` + `llm/`). See `sim/README.md` for full step-by-step details.

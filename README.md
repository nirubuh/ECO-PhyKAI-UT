# ECO-PhyKAI — Smart Building Climate Cyber-Physical System

Reproducible code, datasets, firmware, hardware benchmarks, and technical reports for **ECO-PhyKAI Use Case 1: Smart Building Climate Control** at the University of Twente.

## Overview
This repository implements an energy-aware sensing and thermal control pipeline for campus buildings:
- **Goal:** Cut AI/IoT inference-pipeline energy (*sensing + processing + communication*) by **≥ 30%** compared to always-on reporting while maintaining room comfort and reducing heating waste.
- **Measured Results:** Adaptive quiet-window sensing (`B4`) cuts live Thingy:53 sensor reads by **48.0%**, BLE transmissions by **81.6%**, and calibrated active energy by **55.8%** (offline campus replay: **−50.0%** reads, **−87.2%** messages); the thermal controller achieves **2.92–3.60%** building heating savings (vs. ~4.0% oracle ceiling) on a Raspberry Pi 5 + Hailo-10H edge hub.

---

## Where to Look
Each folder contains its own `README.md` with full details on its contents:

| Folder | Purpose |
|---|---|
| [`data/`](data/README.md) | Campus IoT sensor dataset, building energy data, weather, and calendar inputs (Git LFS). |
| [`analysis/`](analysis/README.md) | Data cleaning, quality audits, adaptive sensing replay, thermal simulations, and energy balance. |
| [`firmware/`](firmware/README.md) | Nordic Thingy:53 Zephyr firmware and prebuilt flashable DFU package. |
| [`pi-setup/`](pi-setup/README.md) | Raspberry Pi 5 + Hailo-10H power benchmarks, live BLE test harness, and T3 orchestrator. |
| [`writeup/`](writeup/README.md) | Final supervisor Word reports and Python scripts that generate all figures and documents. |
| [`study-guide/`](study-guide/README.md) | System design specifications and long-term BOM-based architecture. |
| [`project details/`](project%20details/README.md) | ECO-PhyKAI project proposal, hardware BOM, and research task outline. |

---

## Quick Setup
Install **Git LFS** (`git lfs install`) before cloning so the dataset files download automatically, then set up Python (3.12+ recommended):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## Reproducing the Results

### 1. Rebuild Cleaned Data (~2 min)
Reconstructs the cleaned and derived Parquet tables from the primary dataset:
```powershell
python analysis/clean/c01_messages.py
python analysis/clean/c02_sensors.py
python analysis/clean/c03_grid_5min.py
python analysis/clean/c04_hourly.py
python analysis/clean/c05_occupancy.py
python analysis/clean/c07_building_energy.py
```

### 2. Run Adaptive Sensing Replay
```powershell
python analysis/baseline/b01_replay_counts.py
python analysis/baseline/b02_algo_tuner.py
python analysis/baseline/b04_reactive_quiet.py --hb 1
```

### 3. Run Thermal Control & Energy Balance Simulations
```powershell
python analysis/sim/s20a_noshow_rearm_tuning.py
python analysis/sim/s20b_simulate_noshow_rearm.py
python analysis/sim/s21_design_checks.py
python analysis/sim/s22_v4_model_eval.py
python analysis/sim/s23_closure_floor_and_summer_skip.py
python analysis/sim/e02_v4_energy_and_pipeline_balance.py
```

### 4. Optional: Weekly LLM Advisor (Off the Control Loop)
Pre-computed outputs are already included in `analysis/sim/out/f01/`. To re-run locally without downloading model weights, use `--dry-run`; for full inference, download `Qwen3-1.7B` (Q4_K_M GGUF) and `llama.cpp` (`b12359`) into `models/` and `tools/` respectively:
```powershell
python analysis/sim/f01_weekly_llm_helper.py --dry-run
```

### 5. Hardware Benchmarks (Thingy:53 + Raspberry Pi 5)
All measured hardware logs are already saved in [`pi-setup/`](pi-setup/README.md). To re-run on hardware, flash the prebuilt firmware from [`firmware/`](firmware/README.md) onto a Thingy:53 and run the benchmark scripts listed in [`pi-setup/README.md`](pi-setup/README.md).

### 6. Regenerate Figures & Word Reports
```powershell
python writeup/make_figures.py
python writeup/make_longterm_figures.py
python writeup/make_writeup.py
python writeup/make_longterm_writeup.py
```

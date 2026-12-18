# ECO-PhyKAI — Smart Building Climate Cyber-Physical System (University of Twente)

Reproducible code, datasets, firmware, hardware benchmarks, and technical reports for **ECO-PhyKAI Use Case 1: Smart Building Climate Control** (Energy-Aware Physical and Knowledge-Grounded Edge AI for Sustainable CPS).

> **Privacy / Visibility Notice:** Keep this repository **private** if it includes UT campus sensor exports (`data/eemcs-ecokai.parquet`), UT building energy logs, or internal proposal/BOM documents (`project details/`).

---

## 1. Repository Map

| Folder | Contents |
|---|---|
| `data/` | Primary input datasets tracked via Git LFS: `eemcs-ecokai.parquet` (12.5M campus IoT messages, lossless copy of the raw 2 GB JSON), `building_energy_hourly.parquet`, `external/` (KNMI weather + UT academic calendar), `derived/sensor_map.csv`, `gyro/`, `CentrifugalPump_Energy_Research/`, and `samples/`. Derived `data/clean/*.parquet` and `data/derived/*.parquet` are rebuilt by `analysis/clean/c01..c07`. |
| `analysis/` | Complete Python/DuckDB analysis suite: data cleaning (`clean/c01..c07`), quality checks (`recheck/`), sensor send-policy replay (`baseline/b01..b04`), 1R1C thermal & heating-control simulations (`sim/s01..s23`, `e01..e02`, `f01`), and saved CSV/JSON outputs. |
| `firmware/thingy53-climate/` | Zephyr / nRF Connect SDK v3.4.2 firmware (`EcoPhyKAI`, Nordic `ipc_radio`) for **Nordic Thingy:53** implementing live BLE switching (`B0`/`B4`/`LOW`/`DEFER`), modular per-sensor control (`SENSOR <NAME> ON\|OFF`), and hardware active-time counters. Prebuilt flashable DFU package in `release/dfu_application.zip`. |
| `pi-setup/` | **Raspberry Pi 5 + AI HAT+ 2 (Hailo-10H)** benchmark & orchestration scripts (`pmic_power_logger.py`, `pi_v4_controller_bench.py`, `pi_f01_hailo_bench.py`, `t1_benchmark_harness.py`, `t3_orchestrator.py`) and all measured hardware CSV/JSON logs. |
| `study-guide/` | System design specifications (`system-design.md`, `system-design-technical.md`, `system-design-longterm-bom.md`), daily research logs, and setup notes. |
| `writeup/` | Python scripts generating traceable matplotlib diagrams (`make_figures.py`, `make_longterm_figures.py`) and Word reports (`make_writeup.py`, `make_longterm_writeup.py`, `make_writeup_full.py`) + generated `.docx` reports. |
| `project details/` | ECO-PhyKAI proposal PDF, climate BOM spreadsheet (`ECO-PhyKAI_BOM_Climate_v1.xlsx`), and physics research tasks. |

---

## 2. Quick Setup (Windows PowerShell / Linux)

Make sure **Git LFS** is installed (`git lfs install`) before cloning so large `.parquet` and `.tdms` files download properly.

```powershell
# 1. Create and activate Python virtual environment (Python 3.12+ recommended)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install exact pinned dependencies
pip install -r requirements.txt
```

---

## 3. Reproducing the Full Pipeline

### Step A — Rebuild Cleaned & Derived Data Tables (~2 min)
Reconstructs `data/clean/*.parquet` and `data/derived/*.parquet` deterministically from the Git-LFS primary inputs (`data/eemcs-ecokai.parquet`, `building_energy_hourly.parquet`, `external/`):

```powershell
python analysis/clean/c01_messages.py
python analysis/clean/c02_sensors.py
python analysis/clean/c03_grid_5min.py
python analysis/clean/c04_hourly.py
python analysis/clean/c05_occupancy.py
python analysis/clean/c07_building_energy.py
```

### Step B — Adaptive Sensing Replay (`b01`–`b04`)
Replays 4.43M test messages across 79 campus sensors (reactive quiet mode with 1 h heartbeat: −50 % climate reads, 12.8 % of always-on messages):

```powershell
python analysis/baseline/b01_replay_counts.py
python analysis/baseline/b02_algo_tuner.py
python analysis/baseline/b04_reactive_quiet.py --hb 1
```

### Step C — Heating Control Simulations & Energy Balance (`s01`–`s23`, `e01`–`e02`)
All scripts include exact reproduction guards against prior milestones:

```powershell
# Key v4 evaluation, 15 C closure floor / holiday-skip, and end-to-end Joules & kWh balance
python analysis/sim/s20a_noshow_rearm_tuning.py
python analysis/sim/s20b_simulate_noshow_rearm.py
python analysis/sim/s21_design_checks.py
python analysis/sim/s22_v4_model_eval.py
python analysis/sim/s23_closure_floor_and_summer_skip.py
python analysis/sim/e02_v4_energy_and_pipeline_balance.py
```

### Step D — Optional Weekly LLM Advisor (`f01`, Off the Control Loop)
Large GGUF weights (`models/`, ~4 GB) and `llama.cpp` Windows binaries (`tools/`, ~86 MB) are excluded from Git. To re-run `f01_weekly_llm_helper.py` on CPU:
1. Download `llama.cpp` release `b12359` (`llama-completion.exe`) into `tools/llama.cpp/b12359/`.
2. Download `Qwen3-1.7B` Q4_K_M GGUF into `models/qwen3-1.7b/` (or run `--dry-run` to inspect the deterministic Module E digest without a model):
```powershell
python analysis/sim/f01_weekly_llm_helper.py --dry-run
python analysis/sim/f01_weekly_llm_helper.py --model qwen3
```

### Step E — Raspberry Pi 5 + Thingy:53 Hardware Benchmarks (`pi-setup/` & `firmware/`)
- **Thingy:53 firmware:** Prebuilt flashable DFU zip is at `firmware/thingy53-climate/release/dfu_application.zip` (flash via **nRF Connect for Desktop → Programmer** while holding `SW2` on power-on), or rebuild from source with nRF Connect SDK `v3.4.2` (`thingy53/nrf5340/cpuapp`).
- **On Raspberry Pi 5** (copy `pi-setup/` to `~/pi-setup/`):
  ```bash
  python3 ~/pi-setup/pmic_power_logger.py --seconds 180 --out ~/pi-setup/pi5_idle.csv
  python3 ~/pi-setup/pi_v4_controller_bench.py
  python3 ~/pi-setup/pi_f01_hailo_bench.py
  ~/edge-venv/bin/python ~/pi-setup/t1_benchmark_harness.py --live-thingy --slots 96 --tick-ms 300
  python3 ~/pi-setup/t3_orchestrator.py
  ```

### Step F — Regenerate Traceable Figures & Word Reports (`writeup/`)
```powershell
python writeup/make_figures.py
python writeup/make_longterm_figures.py
python writeup/make_writeup.py
python writeup/make_longterm_writeup.py
```

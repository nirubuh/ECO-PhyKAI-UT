# `pi-setup/` — Raspberry Pi 5 + Hailo-10H Edge Hub Scripts & Benchmarks

Setup scripts, real hardware power/latency benchmarks, BLE Thingy:53 harness, and T3 adaptive orchestration prototype executed on the Raspberry Pi 5 + Hailo-10H AI HAT+.

## Setup & Power Utilities
- `step46-update.sh`, `step48-hailo.sh`, `step410-apps.sh` — Initial Pi 5 OS, Hailo-10H runtime, and Python environment setup scripts.
- `check-real-installs.cmd` — Windows helper to verify installed tools on the Pi.
- `pmic_power_logger.py` — Reads Raspberry Pi 5 on-board PMIC rail voltages/currents (`vcgencmd pmic_read_adc`) to log real board power (W).
- `pi5_low_power_mode.sh` — Optional power-tuning script (kept disabled in default benchmarks to reflect stock Pi 5 settings).

## Benchmarks & Logged Hardware Results
- `pi5_idle.csv` — Measured Pi 5 idle PMIC power (`1.621 W` PMIC).
- `pi_v4_controller_bench.py` → `pi5_v4_ctrl_200.csv` — 200-run benchmark of the 72-room thermal controller (`108.5 ms` and `0.137 J` per simulated winter).
- `pi_f01_hailo_bench.py` → `pi5_f01_hailo_bench.json`, `pi5_f01_hailo_power.csv` — Local `qwen2:1.5b` LLM weekly advisory benchmark on Hailo-10H (`38.06 s` warm, `~7.6 tok/s`).
- `t1_benchmark_harness.py` → `t1_live_thingy_results.json`, `t1_benchmark_report.json`, `t1_benchmark_table.csv` — Live BLE verification harness driving the real Thingy:53 across all 4 modes (`B0`, `B4`, `LOW`, `DEFER`).
- `t3_orchestrator.py` → `t3_orchestration_results.json`, `t3_orchestration_summary.csv`, `t3_orchestration_trace.csv` — 7-phase live Pi 5 test of the T3 adaptive edge/cloud compute orchestrator (with software-emulated network faults).
- `test.jpg` — Sample camera test frame from Pi setup.

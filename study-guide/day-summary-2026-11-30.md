# Day summary 2026-11-30

Continues [day-summary-2026-11-26.md](day-summary-2026-11-26.md). Design and full results: [DESIGN-noshow-rearm.md](../analysis/sim/DESIGN-noshow-rearm.md).

## 1. Efficiency review of the v3 model (`C2 + A_rule_90 + VT10_sg`)
- Two clear daytime/evening leaks identified from `s15` / `s19b` / `s11`:
  1. **No-show heat days:** `VT10` required a 15-min stay earlier that day, so on `C2`-planned heat days where nobody arrived, the room stayed heated until midnight.
  2. **All-day safeguard cancellation:** on `C2`-planned setback days (weekends, closures, unused weekdays), one brief visit kept the room heated until midnight instead of watching for vacancy again.

## 2. `s20a`: 2024-25 tuning (data-only, zero 2025-26 outcome scoring)
- **Guard G1 passed (0 differences):** rebuilt causal `C2` (`11,415` days) and `A_rule_90` (`11,332` days) matched `s06` and `s18` exactly.
- **Part A (no-show timeout on 3,053 confirmed-room heat days; 320 = 10.5 % unused):**
  - Turning heating down before 16:00 caused too many late arrivals (28–72 %). Fixed clock cutoffs beat arrival-relative cutoffs (`arr + M`).
  - Extended grid to 17:00 / 18:00:
    - **`NS10` winner (`≤ 10 %` in all, H1, H2):** `17:00, k = 2` empty hours → **7.3 %** late arrivals (0.0 % H1 / 9.2 % H2), catches 99.4 % of unused days, **2,139 h** recovered.
    - **`NS05` winner (`≤ 5 %`):** `18:00, k = 1` → **3.6 %** late arrivals, **1,893 h** recovered.
    - Unified `17:00, k = 1`: 9.9 % overall (2.7 % H1 / 11.8 % H2).
- **Part B (re-armed safeguard on 92 triggered setback days):**
  - **`rearm_VT` (`17:00, k = 1`)** won both `SG10` and `SG05`: **2.2 %** second returns (0.0 % H1 / 2.7 % H2), **484 h** recovered (5.26 h / triggered day), zero extra parameters.

## 3. `s20b`: 2025-26 exploratory simulation (**post-hoc**)
- **Guard G1 passed (0.00 diff across all 510 `s19b` check rows).**
- Main 72 unflagged rooms, 16 °C floor, central τ:

| planner | saving % (opt / central / pess) | extra cold h | vs. `VT10` |
|---|---:|---:|---|
| `C2_safeguard` (reference) | 3.08 / 2.70 / 2.06 | 773 | −0.22 pp, +292 h |
| `C2 + A_rule_90 + VT10_sg` (pre-declared main) | 3.35 / 2.92 / 2.25 | 481 | reference |
| `+ NS10` (no-show `17:00, k = 2`) | 3.46 / 3.02 / 2.34 | 485 | +0.09 pp, +4 h |
| `+ rearm_VT` (re-arm `17:00, k = 1`) | 3.41 / 2.96 / 2.29 | 490 | +0.04 pp, +9 h |
| `+ NS10 + rearm_VT` (both 2024-25 winners) | 3.51 / 3.06 / 2.38 | 494 | +0.14 pp, +13 h |
| **`VT10_unified`** (single `17:00, k = 1` rule on any heated room) | 3.52 / **3.06** / 2.38 | **494** | **+0.14 pp, +13 h** |

- **Main takeaway:** Removing the two extra conditions from `VT10` makes the controller **simpler** (one evening rule for every heated room) while raising saving from **2.92 % → 3.06 %** (+0.14 pp, ~6 MWh extra on the 7 campus buildings) for only **+13** extra cold hours.
- Logged in [DESIGN-noshow-rearm.md](../analysis/sim/DESIGN-noshow-rearm.md) and [system-design-technical.md](system-design-technical.md) as a post-hoc improvement to confirm cleanly on winter 2026-27.

## 4. `b04`: reactive quiet mode on the sensor node (pipeline step 2c)
- **Idea:** apply the same "observe instead of predict" principle to the sensor node itself — after 30 min with no occupancy at *any* hour, slow climate reads from 5 min → 30 min and heartbeat from 1 h → 3 h; wake immediately on PIR. No weekly schedule table and no training data needed.
- **Guard G1 passed (0 differences vs. `b02` `B2` across all 79 sensors, 4.43M messages).**
- **Results (all 79 test sensors):**
  - Quiet time: **63.4 %** (up from 27.9 % for `B4-algo` weekly schedule; **72.2 %** on Elsys, **50.3 %** on RN2483).
  - Climate sensor reads: **146.9 / room-day** (**−50.0 %** vs. B2/B0; −61.6 % on Elsys; vs. −21.4 % for `B4-algo`).
  - Radio messages: **33.4 / room-day** (**10.5 %** of B0 always-on, vs. 13.6 % for B2 and 12.3 % for `B4-algo`).
  - Quality: **0.0 %** occupancy error, **0 s** arrival delay, **0.078 °C** temp MAE (well under the `0.10 °C` target; `p99 = 0.40 °C`).
- Logged in [analysis/baseline/README.md](../analysis/baseline/README.md) and [system-design-technical.md](system-design-technical.md).

## 5. `f01`: Optional weekly CPU-only LLM building advisor (Module F prototype)
- **Design:** [DESIGN-llm-helper.md](../analysis/sim/DESIGN-llm-helper.md), script [f01_weekly_llm_helper.py](../analysis/sim/f01_weekly_llm_helper.py). Tested on real winter week `2026-01-12` .. `2026-01-18` (72 active rooms → Module E flagged 3 stuck-presence rooms, 7 overheated empty rooms, 2 lights-on-at-night rooms, 0 outages → top 6 candidate rooms passed to 1 batched weekly LLM call via `llama-completion.exe` CPU with JSON-schema decoding).
- **Iterative hardening (`v1 → v2 → v3`):**
  - `v1` (generic prompt, LLM copies evidence & tags): `Qwen2.5` and `Qwen3` passed JSON/ID checks (`1,284–1,402` tok), `Bonsai` swapped a room's category. However, `Qwen2.5` suggested naive hardware fixes (*"replace heating element / light fixture"*) and `Qwen3` leaked `}, {` inside evidence strings.
  - `v2` (evidence-backed CFM check guide + `room_id` enum lock): `Qwen3` gave realistic CFM checks (`27.2 s`, `1,332` tok), but **silently copied one room's numbers onto a neighboring `room_id`** (`36 h / 25.2 °C` onto `A81758FFFE04857E`); `Qwen2.5` and `Bonsai` hit the 700-token cap and truncated mid-JSON.
  - **`v3` (architectural fix — Python owns all numbers, `category`, and `evidence`):** LLM outputs only `fleet_summary` + `{rank, room_id, action_for_cfm}` with `room_id` locked to the Module E enum and `controller_changes_applied` locked to `false`. Python attaches exact deterministic numbers and tags afterwards, making number-swapping impossible.
- **`v3` results (all 3 models passed 100 % of structural guardrails: valid JSON, `< 2,048` tokens, 0 hallucinated/duplicate rooms):**

| model | laptop CPU | tokens *(prompt + gen)* | est. Pi 5 energy *(wk / 23-wk winter)* | semantic quality check |
|---|---:|---:|---:|---|
| **`Qwen3-1.7B` (winner)** | **21.8 s** | 851 + 245 = **1,096** | **0.07 Wh / 1.67 Wh** | **All fleet counts & all 4 CFM checks accurate** |
| `Ternary-Bonsai-1.7B` | 24.5 s | 851 + 357 = 1,208 | 0.08 Wh / 1.88 Wh | All 5 actions sensible; `fleet_summary` hallucinated "1 outage" (true: 0) |
| `Qwen2.5-1.5B` | 32.5 s | 851 + 524 = 1,375 | 0.11 Wh / 2.49 Wh | Action #4 gave battery/LoRa check for an overheating room |

- **Payback & design takeaway:** At **~1.7 Wh for an entire 23-week winter** on the Pi 5 CPU (Hailo off), one batched weekly `Qwen3-1.7B` call costs `< 0.000002 %` of the ~131–137 MWh heating savings, never touches setpoints, and stays factually exact when Python owns every number and ID.

## 6. `s21`: System-design checks & update to System Design v4
- Script: [s21_design_checks.py](../analysis/sim/s21_design_checks.py) (Guards G1 & G3 exact vs. `b04` and `s20b`); bidirectional Wilson step-down added to [timeout_rule.py](../analysis/sim/timeout_rule.py).
- **1-hour quiet heartbeat (user decision):** tested `1 h` vs. `2 h` vs. `3 h` on `B4-reactive`. Keeping `1 h` keeps the exact same **−50 %** sensor-read cut (`146.9`/day), improves temp MAE (`0.067 °C` vs. `0.078 °C`), keeps messages at **12.8 %** of B0 (`40.9`/day), detects dead sensors within 1 h, and avoids any clash with the Pi's 1 h "known hour" rule.
- **Two-way Wilson `k` (`wilson_bidir_42d`):** step up over 28 d (`lower > 10 %`), step down over 42 d (`upper ≤ 10 %`, `≥ 10` fired days). Zero oscillation on both 2024-25 (`9` up / `1` down on confirmed) and 2025-26 (`52` up / `4` down; `3.035 % / 478 h` on `VT10_unified`).
- **`−2 °C` weather forecast buffer:** costs only **−0.03 pp** on exact weather while cutting **27 cold hours** (`3.030 % / 467 h`), and fully cancels a `+2 °C` warm forecast error (`519 → 494 h`). Fallback if weather API is down: `min(last 24 h T_out)`.
- **Docs updated to v4 (items 1–5 adopted; deployment/BMS hardening held off for later):** [system-design.md](system-design.md) and [system-design-technical.md](system-design-technical.md).

## 7. Laptop code synced to v4 + combined `s22` verification
- Updated offline core code to match System Design v4 (leaving Pi/Thingy runtime and `writeup/` `.docx` untouched):
  - [plant.py](../analysis/sim/plant.py): added `forecast_buffer_c` to `predict_setback_end()` and `weather_fallback_tout()`.
  - [timeout_rule.py](../analysis/sim/timeout_rule.py): added `timeout_day_unified()` and `timeout_hours_unified()` (unified 17:00 timeout + two-way `wilson_bidir_42d`).
  - [b04_reactive_quiet.py](../analysis/baseline/b04_reactive_quiet.py): default quiet heartbeat updated to `--hb 1` (1 h, matching v4).
  - [f01_weekly_llm_helper.py](../analysis/sim/f01_weekly_llm_helper.py): default model set to `--model qwen3` (with `--model all` still available).
- **Combined v4 benchmark ([s22_v4_model_eval.py](../analysis/sim/s22_v4_model_eval.py)):** Guards G1 (`s19b`, 510 rows) and G2 (`s20b`, 255 rows) passed with `0.00e+00` diff.
  - **Combined v4 (`C2 + A_rule_90 + VT10_unified + wilson_bidir_42d + −2 °C buffer`, 72 main rooms, post-hoc):** **3.00 %** saving (range 2.32–3.43 %) and **452** cold hours (**+0.08 pp** and **−29 h** vs. v3; 53 raises / 4 lowers across 43 rooms).
  - **Under +2 °C warm forecast error:** **3.03 %** / **476** cold hours (still beats v3's exact-weather `2.92 % / 481 h` on both saving and comfort).

## 8. `s23` & `e02`: Tiered 15 °C closure floor, real Pi 5 PMIC measurements & end-to-end energy balance
- **Tiered 15 °C floor + holiday-skip look-back ([s23_closure_floor_and_summer_skip.py](../analysis/sim/s23_closure_floor_and_summer_skip.py)):** Guard G1 exact (`0.00e+00` diff vs. `s22` across 255 rows).
  - `v4 + floor15_closures + skip_hol`: **3.48 %** (**155.7 MWh** on 7 buildings) / **441** cold h (**+0.48 pp**, **−11 h** vs. v4).
  - `v4 + floor15_long24h + skip_hol`: **3.60 %** (**161.0 MWh**) / **438** cold h (**+0.60 pp**, **−14 h** vs. v4).
- **Real Raspberry Pi 5 PMIC power measurements (default OS settings, `vcgencmd pmic_read_adc`, 12 matched V×A rails):**
  - Idle ([pi5_idle.csv](../pi-setup/pi5_idle.csv), 176 samples): **1.621 W** (`14.20 kWh/yr` per building; conservative `1.5×` wall-plug estimate = `2.43 W` / `21.31 kWh/yr`).
  - v4 deterministic controller ([pi5_v4_ctrl_200.csv](../pi-setup/pi5_v4_ctrl_200.csv), 200-season replay): **108.5 ms** wall time and **0.137 J** above idle per 72-room winter (`11.8 µJ/room-day`).
  - Optional Module F (`f01` weekly advisor) on **Pi 5 + AI HAT+ 2 (Hailo-10H)** ([pi_f01_hailo_bench.py](../pi-setup/pi_f01_hailo_bench.py), [pi5_f01_hailo_bench.json](../pi-setup/pi5_f01_hailo_bench.json), `qwen2:1.5b`): warm call **38.06 s** (`7.51–7.68 tok/s`), **0.00 J** Pi PMIC SoC delta (CPU stays idle while NPU runs), **~95.15 J/week** (**0.608 Wh / 23-wk winter**) including conservative 2.5 W Hailo-10H PCIe active draw.
- **End-to-end energy balance ([e02_v4_energy_and_pipeline_balance.py](../analysis/sim/e02_v4_energy_and_pipeline_balance.py)):**
  - Pipeline energy (`sensing + compute + radio`) vs. always-on `B0`: **−35 % to −77 %** rules-only (**−32 % to −76 %** with weekly LLM) across Thingy:53 BLE and Campus LoRaWAN — exceeding the ECO-PhyKAI **≥ 30 %** target.
  - Full-year 7-building gateway electricity (`99.4 kWh` PMIC / `149.2 kWh` 1.5× wall) vs. `131–161 MWh` heat saved → **EROI 1,315–1,619 : 1**, payback **2.3–4.2 hours**.

## 9. Closing proposal gaps across Core KPI, T1, T2, and T3
- **T2 Consensus Sensing (`[OPEN]`):** Rolled back initial temperature-correlation cluster test — without a confirmed CFM sensor-to-room map, statistical temperature correlation alone does not prove two sensors are in the same room. Tagged as an **open task** pending CFM room mapping or a multi-Thingy:53 single-room pilot.
- **T1 Energy Observability Benchmark & Thingy:53 Climate Firmware (LIVE HARDWARE VERIFIED):**
  - Built, flashed, and verified Zephyr/nRF Connect SDK v3.4.2 firmware [firmware/thingy53-climate/](../firmware/thingy53-climate/src/main.c) (`dfu_application.zip`, Nordic `ipc_radio` v100, `17.2 %` flash, `9.7 %` RAM) reading real **BME688** + **ADXL362** with live BLE NUS mode switching (`B0`, `B4`, `LOW`, `DEFER`), modular per-sensor registry (`g_sensors[]`, `SENSOR LIST` / `ON|OFF` / `ALL DEFAULT` — 2 active default sensors `BME688` + `ADXL362`, with `GAS`/`LIGHT`/`IMU`/`MAG`/`MIC`/`BATT` pre-registered OFF), integer main-thread `FLUSH`, and hardware observability counters (`bme`, `acc`, `tx`, `bytes`, `smask`, `act_us`).
  - **Live Thingy:53 (`CB:DD:4D:7B:F1:69`) ↔ Pi 5 BLE benchmark ([t1_live_thingy_results.json](../pi-setup/t1_live_thingy_results.json), [t1_benchmark_table.csv](../pi-setup/t1_benchmark_table.csv), 96 virtual 5-min slots → 24 h scaled):**
    - `B0` (always-on): `288.0` reads/d, `288.0` BLE tx/d (`25,130 B/d`), `675.2 ms/d` MCU active, `1.689 W` live Pi PMIC.
    - **`B4` (adaptive quiet):** **`149.9` reads/d (−48.0 %)**, **`52.9` BLE tx/d (−81.6 %)**, **`4,573 B/d` (−81.8 %)**, **`321.8 ms/d` MCU active (−52.3 %)**, **−55.8 %** calibrated active energy (**−56.2 %** LoRa-class total pipeline / **−54.0 %** w/ weekly LLM), `1.654 W` live Pi PMIC.
    - **`LOW` (T3 fidelity red.):** **`34.9` reads/d (−87.9 %)**, **`23.3` BLE tx/d (−91.9 %)**, **`79.3 ms/d` MCU active (−88.3 %)**, **−88.8 %** active energy (**−63.6 %** LoRa pipeline), `1.607 W` live Pi PMIC.
    - **`DEFER` (T3 batch flush):** `288.0` local reads/d, **`2.9` BLE tx/d (−99.0 %)** (`1` compact `84 B` batch packet on `FLUSH`), **−99.0 %** radio bytes, `1.699 W` live Pi PMIC.
    - *(Ground-truth µA baseline sleep curves await a Nordic PPK2; same firmware works untethered without reflashing.)*
- **T3 Network-Aware Adaptive Orchestration ([t3_orchestrator.py](../pi-setup/t3_orchestrator.py)):**
  - Ran live on the Pi 5 across a 7-phase campus scenario (healthy, congested Wi-Fi 160 ms, 30 % lossy night, backhaul outage, low node battery 18 %, cold-snap `−6 °C` critical pre-heat, recovery) comparing static vs. adaptive policies ([t3_orchestration_summary.csv](../pi-setup/t3_orchestration_summary.csv)):
    - `Static_Always_Offload`: `2,047.5 mJ` node energy, `37,520 B` backhaul, `92.8 ms` mean (`500 ms` p95), **14 failures**, **1 cold-snap critical SLA violation**, `12/14` advisories.
    - `Static_Local_Only`: `847.0 mJ`, `0 B`, `0.1 ms`, 0 failures, 0 SLA violations, **`0/14` advisories**.
    - **`T3_Adaptive_Orchestrator`**: **`770.5 mJ` (−62.4 % vs. static offload, −9.0 % vs. static local)**, **`11,600 B` (−69.1 %)**, **`0.7 ms` mean (`0.2 ms` p95)**, **0 failures**, **0 critical SLA violations**, and **`14/14` (100 %) advisories completed** via deferred batching + automatic recovery flush.

# System design, technical specification (v4, 2026-11-30)

*Full version, for someone who builds it. Short version: [system-design.md](system-design.md). Long-term 3-room BOM-based hardware architecture: [system-design-longterm-bom.md](system-design-longterm-bom.md). Updates v3 (2026-11-26) with `b04` (reactive quiet mode, 1 h heartbeat), `s20` (unified 17:00 timeout), `s21` (two-way Wilson `k` + −2 °C weather buffer), and `f01 v3` (Module F). Previous LLM-centred design ([architecture-and-baseline-plan.md](architecture-and-baseline-plan.md)) is kept as history. Evidence: `analysis/sim/README.md` (`s09`–`s19`, `s11`, `e01`), `analysis/sim/DESIGN-noshow-rearm.md` (`s20`), `analysis/sim/DESIGN-llm-helper.md` (`f01`), `analysis/sim/s21_design_checks.py` (`s21`), and `analysis/baseline/README.md` (`b01`–`b04`).*

Labels: **[sim]** = simulated / tested on our data; **[post-hoc]** = designed after inspecting 2025-26, to be confirmed cleanly in 2026-27; **[est]** = estimate, not measured; **[open]** = not known yet, needs CFM or a test.

---

## 1. Scope and design principles
- **Goal:** less heating energy in rooms nobody is in, without more discomfort, using sensors that already exist, on low-power hardware.
- **Principles:**
  1. **Fail-safe:** the system can only *lower* a room's setpoint below today's schedule. If it stops or loses data, the building runs exactly as today.
  2. **Observe before predicting:** a prediction is used only where waiting is impossible (the morning warm-up). Everywhere else the system reacts to the sensor (reactive quiet sensing on the node, unified evening timeout, safety rule).
  3. **No look-ahead:** every decision uses only data available at that moment.
  4. **Every component pays for itself:** a part stays only if the energy it saves is larger than the energy it costs (the 2026-11-20 rule, kept).
  5. **Cheap and local:** all control logic runs on the Pi 5 CPU, as a few comparisons per room per hour.

## 2. Components

```
 ┌─ NODE (per room) ────────────────────────────────────────────────────────────────────────┐
 │ Campus: existing LoRaWAN sensors (Elsys, RN2483, desk sensors). Lab: Thingy:53 over BLE  │
 │ measure: temperature, RH, light, motion / presence (5-min slots; PIR always interrupt)   │
 │ send: rule P3h = deadband 0.2 °C / 2 % RH, every occupancy change at once, 1 h heartbeat │
 │ quiet mode (b04/s21): 30 min empty (any hour) → 30 min climate reads, 1 h heartbeat;     │
 │   wakes to 5-min reads at once on occupancy (no weekly schedule needed on the node)      │
 └──────────────────────────────┬───────────────────────────────────────────────────────────┘
                                │ LoRaWAN → network server → feed [open: MQTT / API]; BLE (lab)
 ┌─ GATEWAY: Raspberry Pi 5, CPU only, one per building [est 2.0–3.6 W] ────────────────────┐
 │ A  Ingest + store      per room: occupancy slots, 15-min stays, temperatures (≥ 1 season)│
 │ B  Weekly planner      Monday 00:00: C2 day plan, A_rule_90 arrival, two-way Wilson k    │
 │ C  Hourly controller   warm-up start (−2 °C forecast buffer), unified 17:00 timeout,     │
 │                        all-day safety rule → room mode                                   │
 │ D  Room parameters     τ, warm-up rate, comfort temperature; re-fitted every summer      │
 │ E  Monitoring          deterministic KPIs, anomaly digest, own power (pmic_read_adc)     │
 │ F  (optional) LLM      weekly CFM advisory brief from E's digest; Qwen3-1.7B on CPU      │
 │                        (llama.cpp); Python owns all numbers/tags; strictly advisory      │
 └──────────────────────────────┬───────────────────────────────────────────────────────────┘
                                │ per room, per hour: mode ∈ {comfort, setback} [open: BMS]
 ┌─ BUILDING MANAGEMENT SYSTEM (CFM, existing) ─────────────────────────────────────────────┐
 │ comfort = today's schedule; setback = floor 16 °C; falls back to its own schedule        │
 └──────────────────────────────────────────────────────────────────────────────────────────┘
 Weather: 24 h outdoor temperature forecast fetched every 6 h [open: provider], with a −2 °C
          safety buffer in warm-up lead calculation; fallback = min(last 24 h T_out).
```

## 3. Definitions used by the rules
| term | definition |
|---|---|
| occupied slot | 5-min slot with presence (Elsys presence ≥ 1; desk sensors: last state carried forward; motion-only sensors: motion in this or the previous slot) |
| 15-min stay | 3 consecutive occupied slots (the arrival / "real person" signal) |
| used day | a day with a 15-min stay after 05:00 local |
| known hour | an hour with occupancy data (guaranteed by the 1 h node heartbeat while alive); an hour with no message is *unknown*, never "empty" |
| closure block | university-closed days (confirmed calendar), plus a weekend directly adjacent to them |

## 4. Weekly planner (B), every Monday 00:00, per room
1. **Day plan (C2 rule):** for each weekday, look at the last 8 same weekdays with known occupancy (at least 3 known, else the 2024-25-style weekday profile; new rooms default to *heat*). Heat if the room was used on ≥ 50 % of them; set back for the whole day otherwise. Closure-block days are always set back. [sim]
2. **Arrival estimate (`A_rule_90`):** the 2 % quantile of the arrival hour (first 15-min stay) over the last 8 same weekdays; with fewer than 3 known, the 2 % quantile of the last 28 days; otherwise the day rule's own estimate (20 % quantile). Chosen to be on time on about 90 % of days in 2024-25. [sim]
3. **Two-way adaptive timeout wait `k` (`wilson_bidir_42d`):** evaluated on Mondays using only fired days with known evenings under the room's *current* `k` (`1 ≤ k ≤ 4`):
   - **Step up (`k → k + 1`):** over the last **28 days**, if `≥ 5` fired days and the one-sided 95 % Wilson **lower** bound of the return share is `> 10 %` → raise `k` by 1 h (max 4 h) and reset the room's adaptive history. [sim, post-hoc]
   - **Step down (`k → k − 1`):** when `k > 1`, over the last **42 days**, if `≥ 10` fired days and the one-sided 95 % Wilson **upper** bound of the return share is `≤ 10 %` → lower `k` by 1 h (min 1 h) and reset history. Zero oscillation observed on both 2024-25 and 2025-26 (`s21`). [sim, post-hoc]

## 5. Hourly controller (C), at the end of every hour, per room
1. **Warm-up start (with weather safety buffer):** on a heat day, predict the room temperature at the planned arrival if it stays set back (free cooling with `τ` and `T_out_forecast − 2.0 °C`, floored at 16 °C). Start heating `lead` whole hours before arrival, where `lead = ceil((comfort − 0.5 − T_pred) / rate)`. If the weather forecast is unavailable, substitute `min(last 24 h T_out)`. [sim, post-hoc buffer]
2. **Unified evening timeout (`VT10_unified`):** fire at the end of hour `h` on **any currently heated room** (used heat day, no-show heat day, or safeguard-triggered setback day) if `h + 1 ≥ max(17:00, floor(arr) + 1)` (17:00 on triggered setback days) and the last `k` consecutive hours are known with no occupied slot (`occ_any = False`). Hours `h + 1` to midnight become setback. An unknown hour resets the count. *(Pre-declared v3 baseline `VT10` restricted this to heat days with an earlier stay; `VT10_unified` removes both guards.)* [sim, post-hoc]
3. **Safety rule (all-day):** a 15-min stay in a setback hour (planned or timeout) ends that setback for the rest of the day; warming starts at once. On a planned setback day that triggered before 17:00, `VT10_unified` watches again after 17:00. In real time the safety rule is evaluated on every incoming occupancy message, not only at the hour. [sim]
4. **Mode out:** setback if the hour is planned empty or after a timeout, and not cancelled by the safety rule; otherwise comfort. Setbacks shorter than 2 h are not used.

## 6. Optional weekly LLM advisor (Module F, `f01 v3`)
- **Role:** strictly optional, off the control path (`controller_changes_applied = false` enforced by JSON schema).
- **Split of responsibilities:**
  1. **Module E (Python, `< 1 s`):** computes weekly anomaly flags per room (`stuck_sensor`, `overheating_empty`, `lights_on_empty`, `sensor_outage`), ranks at most 8 top rooms (≤ 2 per category), and locks `room_id` to an exact JSON-schema `enum`.
  2. **Module F (`Qwen3-1.7B` Q4_K_M on Pi 5 CPU via `llama-completion`, 1 batched call/building/week, `temp = 0`, `--reasoning-budget 0`, `-jf` schema):** generates only a 1–2 sentence `fleet_summary` and a short evidence-backed on-site CFM check (`action_for_cfm`) per selected room.
  3. **Deterministic post-check:** verifies valid JSON, 0 hallucinated/duplicate room IDs, `< 2,048` tokens, and **attaches exact Module E `category` and numeric `evidence_deterministic` in Python** (eliminating small-LLM number-swapping).
- **Measured prototype (`f01 v3`, real week `2026-01-12`):** `Qwen3-1.7B` ran in `21.8 s` on laptop CPU (`851 + 245 = 1,096` tokens), all counts and all 4 CFM checks accurate, estimated Pi 5 CPU energy **`0.07 Wh/week` (`1.67 Wh` per 23-week winter)** — `< 0.000002 %` of simulated heating savings. [sim/est]

## 7. Parameters
| parameter | value | source |
|---|---|---|
| setback floor | 16 °C (15 / 17 tested) | design decision; `s11`: ±0.6 pp saving per °C |
| comfort threshold | room's median occupied temperature − 0.5 °C | `s04` / `s08` |
| `τ` (cool-down time constant) | per room, from its own cool-downs (three cases) | `s07` |
| warm-up rate | per room, from its own warm-ups | `s04` |
| weather safety buffer | `−2.0 °C` on `T_out_forecast` inside `lead_hours` | `s21` (cancels +2 °C warm forecast error; −0.03 pp when exact) |
| day rule | 8 weeks, ≥ 3 known, used ≥ 50 % | `s06` |
| arrival quantile | 0.02 (fallback 28 days) | `s18`, tuned on 2024-25 |
| timeout | unified `k = 1 h`, from 17:00, adaptive `1..4 h` | `s19a` (VT10) + `s20` (unified) |
| adaptive rule (`wilson_bidir_42d`) | up: 28 d, ≥ 5 fired, Wilson lower > 10 %; down: 42 d, ≥ 10 fired, Wilson upper ≤ 10 % (`z = 1.645`) | `s19c` + `s21` (post-hoc) |
| node quiet mode (`b04`/`s21`) | 30 min empty → 30 min climate reads, **1 h heartbeat**, PIR always on | `b04` + `s21` (keeps 1 h liveness) |

**Yearly re-tune (every summer):** re-fit `τ`, warm-up rate and comfort temperature; re-check the timeout setting on the last season with the same return target and stability rule. Habits drift (returns 7 % in 2024-25 → 12 % in 2025-26).

## 8. State and compute per room
- 8 weeks of used-day flags and arrival hours, 42 days of timeout outcomes, current `k`, `τ`, rate, comfort: well under 1 kB per room.
- Weekly job: a few quantiles per room. Hourly job: a few comparisons. One Pi handles every room of a building with large margin.

## 9. Failure handling
| failure | behaviour |
|---|---|
| sensor silent / unknown occupancy | 1 h node heartbeat guarantees liveness within 1 h; any missed hour is *unknown* (never counts as empty), timeout does not fire, missing day plan means *heat* |
| gateway down or rebooting | BMS keeps its own schedule (comfort) |
| link to BMS lost | BMS keeps its own schedule; the gateway logs the gap |
| weather forecast missing | fall back to `min(last 24 h T_out)` with the `−2 °C` buffer so warm-up errs on the early side |
| room always "occupied" (faulty presence) | safety rule keeps it heated (no saving, no harm); Module E/F flags it in the weekly CFM brief (7 such rooms in test) |
| Module F (LLM) error / timeout / disabled | logged and skipped; deterministic controller runs unchanged |
| new room without history | node quiet mode works on day 1; heating defaults to *heat* on all days until 3 same weekdays are known |

## 10. Energy of the system itself & T1/T2/T3 benchmark status
| item | value |
|---|---|
| Pi 5 gateway (idle, default OS) | **1.621 W** measured via `vcgencmd pmic_read_adc` (`14.20 kWh/yr` per building; conservative `1.5×` wall-plug est = `2.43 W` / `21.31 kWh/yr`) [`pi5_idle.csv`] |
| Pi 5 v4 controller compute | **0.137 J** above idle per 72-room winter (`108.5 ms` wall time, `11.8 µJ/room-day`) [`pi5_v4_ctrl_200.csv`] |
| Module F LLM (optional) | Measured on Pi 5 + Hailo-10H (`qwen2:1.5b`, `pi5_f01_hailo_bench.json`): **38.06 s** warm (`7.51–7.68 tok/s`), **0.00 J** Pi SoC PMIC delta, **~95.15 J/wk (`0.608 Wh` / 23-wk winter)** w/ conservative 2.5 W PCIe NPU est; CPU-only `Qwen3-1.7B` est **1.67 Wh / winter** |
| Sensors (`b04` + 1 h HB + live Thingy:53) | UT 79-sensor replay: climate reads **50.0 %** (38.4 % Elsys), msgs **12.8 %** of `B0` (`40.9` vs. `319.9`/d). **Live Thingy:53 (`CB:DD:4D:7B:F1:69`) ↔ Pi 5 BLE verified (`t1_live_thingy_results.json`):** `B4` cuts real BME688 reads **−48.0 %**, BLE packets **−81.6 %**, bytes **−81.8 %**, MCU active time **−52.3 %** (`675.2 → 321.8 ms/d`), active energy **−55.8 %**; `LOW` cuts reads **−87.9 %** / packets **−91.9 %** / active energy **−88.8 %**; `DEFER` cuts radio TX & bytes **−99.0 %** (`1` compact `84 B` batch flush). Modular `g_sensors[]` registry (`SENSOR LIST` / `ON|OFF` / `ALL DEFAULT`) keeps `BME688` + `ADXL362` active by default with `GAS`/`LIGHT`/`IMU`/`MAG`/`MIC`/`BATT` pre-registered OFF. |
| End-to-end pipeline vs. `B0` (`e02`, `t1_benchmark_harness.py`) | **−54.0 % to −63.6 %** LoRa-class total pipeline saving (**−55.8 % to −88.8 %** Thingy:53 BLE active saving) anchored on live Thingy:53 + Pi 5 measurements — exceeds ECO-PhyKAI **≥ 30 %** target; gateway electricity vs. heat saved gives **EROI 1,315–1,619 : 1** (payback **2.3–4.2 h**) |
| T2 Consensus Sensing | **[open]** — cannot be verified on UT data without confirmed room-level sensor mapping from CFM (or a multi-Thingy:53 single-room pilot) |
| T3 Adaptive Orchestrator (`t3_orchestrator.py`) | Live Pi 5 7-phase network/battery/cold-snap benchmark: **−62.4 %** node energy (`770.5` vs. `2,047.5 mJ`), **−69.1 %** backhaul bytes, **0.7 ms** mean latency (vs. `92.8 ms`), **0** failures, **0** cold-snap SLA violations, **14/14** advisories completed |

## 11. Expected results [sim]
- **Pre-declared main result (`s19b`, 72 main rooms, winter 2025-26, central `τ`, 16 °C floor):** saving **2.92 %** vs. today (current rule `C2_safeguard` 2.70 %), extra cold occupied hours **481** (current rule 773). Scale (`e01`, 7 buildings, Oct – 4 Mar): **~131 MWh** (range 101–186 MWh); Pi payback **< 4.2 hours**.
- **Combined v4 model (`s22`, post-hoc — to confirm cleanly in 2026-27; Guards G1 & G2 exact vs. `s19b` and `s20b`):**
  - **Combined v4** (`C2 + A_rule_90 + VT10_unified + wilson_bidir_42d + −2 °C buffer`, exact weather): **3.00 %** saving (range **2.32–3.43 %**, **134.1 MWh** at `e01` scale) and **452** extra cold hours (**+0.08 pp** and **−29 h** vs. v3; 53 raises / 4 lowers across 43 rooms).
  - **Combined v4 under +2 °C warm forecast error:** **3.03 %** (2.35–3.47 %) and **476** cold hours — still beats v3's exact-weather baseline on both energy and comfort.
  - **Optional `s23` upgrades (post-hoc):** tiered 15 °C floor during closure blocks + holiday-skip look-back reaches **3.48 %** (**155.7 MWh**) / **441** cold h; extending 15 °C to all `≥ 24 h` setbacks reaches **3.60 %** (**161.0 MWh**) / **438** cold h.
  - Component breakdowns (`s20`/`s21`): `VT10_unified` fixed `k = 1` = `3.06 % / 494 h`; + `wilson_bidir_42d` = `3.04 % / 478 h`; + `−2 °C` buffer = `3.03 % / 467 h`.
- Robustness (`s11`): advantage holds at floors 15 / 16 / 17 °C, in all `τ` cases, and with every safety-rule variant. Without the safety rule comfort degrades sharply, so the safety rule is mandatory.

## 12. Monitoring KPIs (E)
- Weekly per room: setback hours, cold occupied hours (occupied while below comfort − 0.5 °C), timeout return share, safety-rule triggers, unknown hours, overheated empty hours (`> 22.5 °C`), lit empty night hours.
- Per building: heat meter vs. degree-days (change-point signature, as `e01`) before and after.
- Gateway: own power, uptime, messages received, Module F latency/guardrail status.

## 13. Open items
1. **[open] BMS interface (CFM):** can rooms be set back individually, by zone, or advisory-only? Protocol (BACnet, vendor API, daily schedule upload) and fail-safe handover mechanism?
2. **[open] Live LoRaWAN feed & PPK2 µA trace:** access to the live campus LoRaWAN feed (network server / MQTT) instead of the historical export; Thingy:53 live BLE 4-mode verification is complete (`t1_live_thingy_results.json`), and the same flashed firmware is ready for ground-truth µA current profiling once a Nordic PPK2 / USB-C meter arrives.
3. **[open] Room → building map & T2 consensus sensing:** needed for real kWh per building and for any genuine multi-sensor consensus evaluation (cannot infer same-room co-location from temperature correlation alone; awaits CFM room map or multi-Thingy:53 single-room deployment).
4. **Validation:** a small trial in real rooms in winter 2026-27 — also the clean out-of-sample test of the post-hoc v4/`s23` refinements (`VT10_unified`, `wilson_bidir_42d`, `−2 °C` weather buffer, tiered 15 °C floor).

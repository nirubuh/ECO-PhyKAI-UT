# System design: occupancy-based heating for university rooms (v4, 2026-11-30)

*Short version for supervisors. Technical details: [system-design-technical.md](system-design-technical.md). Long-term 3-room BOM-based testbed design: [system-design-longterm-bom.md](system-design-longterm-bom.md). Updates v3 (2026-11-26) with the `s20`, `b04`, `f01 v3`, and `s21` improvements; the earlier LLM-centred plan ([architecture-and-baseline-plan.md](architecture-and-baseline-plan.md)) is kept as history.*

## What the system does
It turns the heating down in rooms that are empty and warms them up again in time for people. It uses the room sensors the university already has, and one small computer (a Raspberry Pi 5) per building.

## The picture

```
  ROOM SENSORS (already installed)          temperature, presence, light
        │   send on change + 1 h heartbeat; after 30 min empty, read climate every 30 min
        ▼
  ┌──────────────── PI 5 GATEWAY (one per building, about 2–4 W) ────────────────┐
  │                                                                              │
  │  every Monday   1. Which days will each room be used this week?              │
  │                    (its own last 8 weeks + the university's closure dates)   │
  │                 2. When do people usually arrive? (an early estimate)        │
  │                 3. Adjust each room's evening wait (1–4 h) up when returns   │
  │                    are high, and back down after 6 quiet weeks.              │
  │                                                                              │
  │  every hour     4. Start warming up in time for the expected arrival         │
  │                    (from room physics + weather forecast with a −2 °C        │
  │                    safety buffer).                                           │
  │                 5. After 17:00: any heated room empty for k hours → turn     │
  │                    down until midnight (catches normal evenings, no-shows,   │
  │                    and brief visits on setback days with one rule).          │
  │                 6. Safety rule: someone is in a turned-down room → heat on.  │
  │                                                                              │
  │  (optional) weekly plain-English CFM report by a small local AI model        │
  │             (Qwen3-1.7B on CPU; Python supplies every number and room ID)    │
  └──────────────────────────────────┬───────────────────────────────────────────┘
                                     │  per room, per hour: "comfort" or "setback (16 °C)"
                                     ▼
  BUILDING HEATING CONTROL (existing, run by Campus & Facility Management)
  If the Pi stops, the building simply keeps today's schedule.
```

## Why this design
| Choice | Reason (from our simulations on 72 rooms, winter 2025-26) |
|---|---|
| **Simple rules, not an AI planner** | The rules saved more energy than the AI language models and forecasting models, with fewer cold hours. |
| **One unified 17:00 rule** instead of predicting departures | Watching any heated room after 17:00 catches regular evenings, no-show heat days, and brief visits on setback days with zero extra parameters. |
| **Safety rule always on** | Without it the evening rule makes rooms cold for people who come back. With it, cold hours drop by about 36–40 %. |
| **Two-way self-adjusting wait (`k`)** | Rooms where people often return wait longer (over 4 weeks); once quiet again for 6 weeks, `k` steps back down without oscillation. |
| **Weather safety buffer (−2 °C)** | Guards morning warm-up against forecasts that are too warm for almost no energy cost (−0.03 pp). |
| **Reactive quiet sensing on the node** | After 30 min empty, the sensor reads climate every 30 min with a 1 h heartbeat: **−50 %** sensor reads, **12.8 %** of today's radio traffic, and 1 h dead-sensor detection — no weekly schedule needed on the node. |
| **Fail-safe & no AI chip (Hailo) needed** | The Pi only sends a lower setpoint. All logic runs on the Pi CPU; the AI chip's standby power would cost more than it adds. |

## What we achieve (simulation + real Pi 5 & Thingy:53 hardware measurements)
- **ECO-PhyKAI core target (≥ 30 % AI/sensing pipeline energy reduction):**
  - UT 79-sensor replay (`b04`/`s21`, 1 h HB): **−50.0 %** climate reads (**−61.6 %** Elsys), **−87.2 %** radio messages (`40.9` vs. `319.9`/d).
  - **Live Thingy:53 ↔ Pi 5 BLE hardware verified (`t1_live_thingy_results.json`):** `B4` cuts real BME688 reads **−48.0 %**, BLE packets **−81.6 %**, bytes **−81.8 %**, MCU active time **−52.3 %**, and active energy **−55.8 %** (**−56.2 %** LoRa-class total pipeline / **−54.0 %** w/ weekly LLM); `LOW` cuts active energy **−88.8 %**; `DEFER` cuts radio traffic **−99.0 %**.
- **Building heating utility (`s19b` pre-declared & `s22`/`s23` post-hoc):**
  - Pre-declared (`s19b`): **2.92 %** less heating energy (**~131 MWh** across 7 campus buildings, range 101–186 MWh) with **481** extra cold hours (**38 % fewer** than the simplest rule's 773 h).
  - Combined v4 (`s22`, post-hoc — to confirm in winter 2026-27): **3.00 %** saving (**134.1 MWh**, range 2.32–3.43 %) with **452** cold hours (**+0.08 pp** and **−29 h** vs. v3; still **3.03 % / 476 h** under `+2 °C` warm forecast error).
  - Optional tiered 15 °C closure/long-setback floor + holiday-skip (`s23`, post-hoc): **3.48 %–3.60 %** (**155.7–161.0 MWh**) and **438–441** cold hours.
- **Measured Pi 5 gateway energy (`vcgencmd pmic_read_adc`, default OS):** **1.621 W** PMIC idle (`14.2 kWh/yr`; ~`2.43 W` / `21.3 kWh/yr` conservative 1.5× wall estimate), **0.137 J** per 72-room winter for the v4 rules controller (`108.5 ms`), and **0.61 Wh / winter** on Pi 5 + Hailo-10H (`qwen2:1.5b`, `38.1 s` warm, `0.00 J` Pi SoC delta). Across 7 buildings, heating savings pay back full-year gateway electricity in **2.3–4.2 hours** (**EROI > 1,300 : 1**).
- **Orchestration (T3):**
  - **T3 Adaptive orchestration (`t3_orchestrator.py` on Pi 5):** dynamically picks local inference, offload, fidelity reduction, or deferred batching under network faults, low battery, and cold snaps — cutting node energy **−62.4 %** and backhaul bytes **−69.1 %** with **0 failures**, **0 cold-snap SLA violations**, and **14/14** advisories delivered.

## The AI model's role (optional Module F)
- It is **never** in the control loop (`controller_changes_applied = false` locked by schema).
- Once a week, Python detects the top anomalous rooms (stuck sensors, overheated empty rooms, lights left on at night, outages) and attaches every exact number; a compact 1.5–1.7B model writes a short plain-English CFM action brief (**~0.61 Wh/winter** measured on Pi 5 + Hailo-10H `qwen2:1.5b`, or **~1.7 Wh/winter** est. CPU-only `Qwen3-1.7B`).

## What is still open
1. **The link to the heating control.** We need Campus & Facility Management to confirm whether, and how, rooms can be set back one by one (and fail-safe handover details).
2. **The room-to-building map & T2 consensus sensing.** The kWh figures are a scale estimate until we know which sensors are in which room/building; multi-sensor **consensus sensing (T2)** remains **open** until CFM confirms multiple sensors in the same room or multiple Thingy:53 nodes are deployed in one pilot room.
3. **Final hardware validation:** live 4-mode Thingy:53 ↔ Pi 5 BLE testing is complete (`t1_live_thingy_results.json`); remaining physical steps are ground-truth µA profiling once a PPK2 / USB-C meter arrives (no reflashing needed) and a small real-room trial in winter 2026-27 (also confirming the post-hoc v4/`s23` refinements).

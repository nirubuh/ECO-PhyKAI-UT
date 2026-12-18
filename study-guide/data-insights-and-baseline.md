# What the data tells us, how we set the baseline, and the contingency plan

*Written 2026-11-19. Planning only: no new code, no new calculations, nothing installed.*

> **Update 2026-11-19:** the numbers were rechecked in `data-recheck-and-cleaning-plan.md`. The corrected rule baseline keeps ~12 % of messages (not 32 %), once event messages are included and a 15-min occupancy hold is used. Also: no extra hardware (no PPK2), so the PPK2 steps here become datasheet estimates.

All numbers below come from the **first quick pass on 2026-11-17** (`analysis/REPORT-data-kpis.md`, scripts `01`–`06`). We have **not yet re-checked them step by step together**, so treat them as "probably right, to be confirmed" until we walk through each one.

---

## Part 1: What we know from the data

### 1.1 What the data is

- **12.5 million messages from 108 room sensors**, 2024-08-01 → 2026-03-04, on the EEMCS campus (energydata.utwente.nl). The sensors use LoRaWAN radio, not Bluetooth.
- **Three sensor families:**
  - **Elsys** (50 sensors): temperature, humidity, light, motion, presence, every 5 min.
  - **RN2483 boards** (40): temperature, humidity, light, motion yes/no, every 5 min.
  - **"ASCII-EUI" desk sensors** (18): temperature, humidity, presence, activity, every hour.
- **What is missing:**
  - No energy use per room (no kWh, no HVAC data).
  - CO₂ comes from only one sensor.
  - There is no list of which sensor sits in which room or building.

### 1.2 Insights we can rely on (the data supports them directly)

| # | Insight | Number | Why it matters |
|---|---|---|---|
| **I1** | Readings almost never change between two 5-min messages | 97.7 % (Elsys) / 99.5 % (RN2483) change by < 0.2 °C **and** < 2 % RH | Most messages carry no new information, so we can skip sending most of them |
| **I2** | Rooms heat and cool slowly | median change 0.08 °C per hour, 95th percentile 0.59 °C/h | Slow physics, so a simple thermal model (RC) can predict the next value well |
| **I3** | Rooms are empty most of the time | 69 % of sensor-hours have no motion/presence; weekday nights only ~17 % occupied but carry 27 % of all messages | Sensing at full rate during empty hours is the clearest waste |
| **I4** | A simple rule already removes most messages | Rule P3 (send on 0.2 °C / 2 % RH change, on occupancy change, plus a 1 h heartbeat) keeps **32 %** of messages, temp error 0.038 °C, **no occupancy events missed** | This is the bar every AI model must beat |
| **I5** | Plain "send every 15 min" is not good enough | saves more messages (keeps 26 %) but has **13 %** of the time the occupancy state wrong | Reducing the rate alone hurts occupancy, so sending must be event-driven |
| **I6** | Waste is visible in the room data | lights on in empty rooms at night (one sensor in 45 % of empty night hours); rooms > 22.5 °C while empty: 8 % of Elsys hours | Gives the agent concrete things to recommend (verify on site first) |
| **I7** | Comfort limits exist | 2.5–6.7 % of occupied hours below 19 °C | Any setback recommendation must not make this worse |
| **I8** | CO₂ tells us nothing yet | one sensor, never above 1000 ppm | Ventilation savings need the SCD41 sensors from the BOM |

### 1.3 Insights we will not use

- **Building electricity vs. campus occupancy** (old report F5, D1, D2): **dropped.** There is no sensor→building map, so the correlation only shows that everyone follows the same daily clock.

### 1.4 Data problems we must handle before any baseline

1. **Error values:** temperature up to 615 °C, RH = 0 or 255. Filter them out.
2. **Fleet turnover:** 73 of 108 sensors don't cover the whole period (most were replaced around 2025-02-11). Each sensor must be measured only over its own active period.
3. **One faulty desk sensor** stopped in 2025-01. Exclude it.
4. **Duplicate hour at the daylight-saving change.** Already noted; must be handled.
5. **Low battery:** about 4.2 k Elsys and 32 k ASCII rows are below 3.0 V. Readings near a dead battery may be unreliable.

---

## Part 2: How we set the baseline

### 2.1 The key point: the baseline has two halves

The campus data uses **LoRaWAN Elsys sensors**. Our system uses a **Thingy:53 over Bluetooth**. So the data can tell us **how many messages** each policy sends and **how much information is lost**, but **not how many millijoules** that costs. The energy has to be measured on our own hardware.

```
 Baseline energy per room-day  =  messages per day        ×  energy per message
                                   (from the campus data)     (measured with the PPK2 on the Thingy)
                                +  sensing energy + sleep energy   (PPK2)
                                +  this room's share of the Pi's energy above idle   (measured on the Pi)
```

| Half | Source | What it gives |
|---|---|---|
| **A. Data baseline (replay)** | Replay the campus data through each sending policy | messages per sensor-day, temperature/RH error, occupancy errors and delay |
| **B. Energy baseline (measured)** | PPK2 on the Thingy, power meter on the Pi | mJ per message, per sensor read, per model run, per LLM call; idle power |

### 2.2 Which baseline is "the" baseline

The proposal says "≥30 % less energy **compared with always-on**". So:

- **Official baseline = B0 always-on**: send every reading every 5 min (306 messages per sensor-day in the data).
- **Practical bar = B2 (rule P3)**: what a careful engineer would do without AI.

**Important insight:** P3 alone already removes **68 %** of messages, far beyond the 30 % target (if radio energy dominates; the PPK2 must confirm this). So:
- Reaching "30 % vs always-on" is **likely even without AI**. That is good news for the contingency plan (Part 3).
- The AI only adds something if it does **better than P3**: fewer messages at the same quality, better decisions (comfort and waste), or a lower total including its own energy. We must report results against **both** B0 and P3.

### 2.3 Rules that make the baseline fair (to agree before any calculation)

1. **Time split:** older months for building/fitting models, the most recent months for testing. Never test on data the model has seen. *Proposal: fit on 2024-08 → 2025-08, test on 2025-09 → 2026-03, so the test set includes a heating season.*
2. **Same sensors, same period** for every policy. Use each sensor's active period only.
3. **Same cleaning** for every policy (Part 1.4).
4. **Fixed quality limits** that a policy must meet to "count":
   - temperature error below 0.1 °C on average;
   - occupancy state correct 100 % of the time (or ≥ 99 %, to agree);
   - occupancy onset known within 1 minute.
   A policy that saves energy but breaks these does not pass.
5. **Report per family** (Elsys / RN2483). They behave differently: RN2483 sends extra motion messages.
6. **Count the AI's own cost.** Every model run and LLM call is added to the energy (KPI A7).

### 2.4 Order of steps (each step is a pause point with you)

1. Re-check the data-quality list together (1.4) → agree on cleaning rules.
2. Re-run the B0/B1/B2 replay **with the agreed time split** → confirm or correct I4/I5.
3. **PPK2 on the Thingy**: always-on 5 min → mJ per message, sleep current. *(This was already "Step 1" in the earlier plan.)*
4. **Pi:** idle power, then power during one LLM call (Hailo) and one small-model run (CPU).
5. Combine into **energy per room-day for B0 and B2**. That is the baseline table.

---

## Part 3: Contingency plan

For each risk: what could go wrong, how we would notice early, and what we do instead. The goal is that **the internship has a valid result even if the ambitious parts fail.**

### 3.1 The guaranteed result

> **Floor result:** event-triggered rules (P3) on the Thingy, measured with the PPK2, compared with always-on.

This needs no AI model and no LLM, and it most likely already meets the proposal's 30 % target. Everything else (models, the LLM agent) is built **on top of** this floor, so a failure higher up never leaves us with nothing.

### 3.2 Risks and fallbacks

| # | Risk | Early warning | Fallback (Plan B) |
|---|---|---|---|
| R1 | **Radio is not the main cost on the Thingy**: sleep/sensor current dominates, so fewer messages save less energy than expected | First PPK2 measurement (step 3) | Focus on sensor duty-cycling (e.g. wake the gyro/sensors only on motion) and longer sleep; report savings honestly per component |
| R2 | **The Pi's idle power dwarfs the node savings** (the Pi is always on) | Pi idle measurement (step 4) | Report the Pi as shared across N rooms (per-room share); compare against "B3 offload-all", which also needs the Pi; look at Pi sleep or lower-power modes |
| R3 | **LLM decisions are poor** (1.5 B model, 2048-token limit) | First tests on recorded scenarios | Keep the rules in charge; the LLM only explains and proposes, and humans or rules approve. Try a bigger model (Qwen3-4B) for the rare decisions. Worst case: rules-only (B5 rules-only arm) is the result |
| R4 | **LLM costs more energy than it saves** | Energy per LLM call (A7) × calls/day vs savings | Call it less (daily summary only), shorten prompts, use the smallest model; or drop the LLM from the loop and keep it for reports |
| R5 | **Hailo software upgrade breaks the Pi** (forum report: zoo 5.3.0 doesn't install) | Install attempt | Back up the SD card first; stay on 5.1.1 with qwen2:1.5b; or run the LLM on the Pi CPU with llama.cpp |
| R6 | **AI models don't beat P3** (forecasting adds no savings) | Replay of model-based sending vs P3 on the test months | A valid finding: "simple rules are enough for slow rooms". Report it; the physics RC model may still reduce the heartbeat rate |
| R7 | **Campus data doesn't transfer to our hardware** (LoRa vs BLE, different sensors, different rooms) | First days of our own Thingy data vs campus statistics | Use the campus data only for *message counts and policy design*; take all energy numbers from our own measurements |
| R8 | **No sensor→room map from CFM** | Answer from CFM | Work per sensor, not per room/building (already the plan) |
| R9 | **PIR/DK occupancy node not available or unreliable** | BOM delivery / first tests | Use Thingy motion/light/sound as a weaker occupancy guess; or Elsys-style presence logic from the campus data |
| R10 | **No PPK2 time / access** | Lab booking | Use the nRF5340 datasheet currents as estimates, clearly labelled as estimates |
| R11 | **Hardware failure** (SD card, Thingy) | — | Keep backups of the SD card image and firmware `.zip` files; all code in a git repo (not yet set up) |

### 3.3 Decision points (go / no-go)

| After | Question | If no |
|---|---|---|
| Step 3 (PPK2 on Thingy) | Is radio ≥ half of the node's energy? | Switch focus to duty-cycling (R1) |
| Step 4 (Pi energy) | Is one LLM call cheap enough for the planned number of calls/day? | Fewer calls or no LLM in the loop (R4) |
| First model replay | Does any model beat P3 on messages at equal quality? | Keep P3, report it (R6) |
| First LLM tests | Are LLM decisions at least as good as the rules on recorded scenarios? | LLM as explainer only (R3) |

---

## Open questions for you

1. Is the **time split** (fit on 2024-08 → 2025-08, test on 2025-09 → 2026-03) acceptable?
2. **Quality limits:** is "occupancy correct 100 % of the time" required, or is ≥ 99 % acceptable?
3. Shall we first **re-verify the old numbers step by step** (Part 2.4, steps 1–2) before measuring?
4. Is there access to the **PPK2**, and when?

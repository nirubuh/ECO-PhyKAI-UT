# ECO-PhyKAI – Data analysis, KPIs and baseline benchmarks

*Climate use case · data: CFM room sensors (`data/eemcs-ecokai.json`) + UT Energy API · analysis date 2026-11-17*

Scripts `01`–`07` in this folder reproduce every number below (`.venv` at the project root, see `requirements.txt`).

---

## 1. What data we have

### 1.1 Room sensors (CFM export)
12,547,533 LoRaWAN uplinks · 108 sensors · 2024-08-01 → 2026-03-04 · no parse errors, no duplicate rows.

| Family (by DevEUI prefix) | Measures | Sensors | Native cadence | Notes |
|---|---|---|---|---|
| **Elsys** (`A81758FFFE…`) | T, RH, light, motion count, **presence** (0/1/2) | 42 | 5 min periodic + presence-event uplinks (~640k extra) | Main fleet. Presence 0 = empty, 1/2 = occupancy states |
| Elsys | T, RH, light, motion | 4 | 5 min | |
| Elsys | T, RH, light, motion, **sound** avg/peak (dB) | 2 | 5 min | Online from 2025-02-11 |
| Elsys | T, RH, light, motion, **CO₂** | **1** | 5 min | Only CO₂ source; 405–993 ppm |
| Elsys | T, RH, light, motion, presence, **IR temp** | 1 | 10 min | Thermopile (people/heat) sensor |
| **RN2483-based** (`0004A30B00…`, Microchip LoRa module) | T, RH, light (lux, float), motion (**binary**) | 40 | 5 min + motion-event uplinks (20% of gaps < 1 min) | Reports `batt_status` instead of voltage |
| **ASCII-EUI** (`35343136…`) | T, RH, presence, **activity_level** (0–255) | 17 | hourly + presence events | Likely desk/workplace occupancy sensors |
| ASCII-EUI | T, RH | 1 | hourly | Faulty readings, stopped 2025-01 |

Plus 16.5k Elsys config uplinks and 4.2k version/status uplinks (filtered out).

**Data-quality issues to handle**
- Error codes: temp up to 615 °C, RH = 0/255 (191 rows in the one faulty ASCII sensor; 8 RH rows in RN2483).
- Fleet turnover: 73 of 108 sensors don't span the full period (batch replacement ~2025-02-11), so per-sensor baselines must be built on each sensor's active window.
- Outages: small overall (day coverage ≥ 99.9%), except the CO₂ sensor (91%) and ASCII presence sensors (141 outage-days total).
- 4.2k Elsys rows and 32k ASCII rows below 3.0 V battery → battery health itself is a KPI.
- **No room → building mapping** in the data. Ask CFM which building/room each DevEUI is in.

### 1.2 Building energy (UT Energy API, open, `energyapi.utwente.nl`)
Hourly electricity (kWh), heat and cold (GJ) for 7 buildings (Zilverling, Carré, Ravelijn, Horst, Citadel, Technohal, Cubicus), same period. *Note: the building figures in this report come from that 7-building download; `02_fetch_building_energy.py` now fetches only Ravelijn and Vrijhof, so re-running `07` gives those two only.* The API resource `campus` is the total of all UT buildings, not a building; it is not used here.
Faculty-level resources (e.g. `fac-eemcs`) return nothing; building-level ones work. Heat/cold series are coarse (many zero hours: Zilverling heat 68% zeros, Ravelijn 78%), electricity is clean.

---

## 2. Key findings

**F1 – Climate data is highly redundant at the current 5-minute rate.**
Between consecutive 5-min uplinks, 97.7% (Elsys) / 99.5% (RN2483) change by < 0.2 °C **and** < 2 % RH. 64% of Elsys readings are byte-identical in temperature.

**F2 – Room thermal dynamics are slow (supports the proposal's 15–30 min claim).**
Median |ΔT| is 0.08 °C over 1 h, 0.21 °C over 3 h; even the 95th percentile is only 0.59 °C/h.

**F3 – Rooms are empty most of the time, but sensors report at full rate regardless.**
69% of sensor-hours have no motion/presence. Weekday nights (23–08) are only 16.5% occupied yet carry 27% of all uplinks; weekends 12–27% occupied.

| | 08–18 | 18–23 | 23–08 |
|---|---|---|---|
| Weekday occupied share | 51% | 35% | 17% |
| Weekend occupied share | 27% | 22% | 12% |

**F4 – Event-triggered sending cuts uplinks by ~68% with negligible information loss** (Section 4).

**F5 – Building electricity tracks occupancy; heating does not.**
Hourly electricity correlates with sensor-measured occupancy at r = 0.76 (Zilverling), 0.74 (Technohal), 0.74 (Horst). Heat correlates with occupancy at ≈ 0 and negatively with room temperature (weather-driven). When < 10% of sensed rooms are occupied, buildings still draw **46–66% of their busy-hour electricity** (Ravelijn excepted: 8%) and **74–206% of busy-hour heat** → the main conservation opportunities are base-load electricity and occupancy-unaware heating.
*Caveat: all office buildings share the same weekly rhythm, and heat needs outdoor temperature to separate weather from occupancy; the correlation does not tell us which building the sensors are in.*

**F6 – Concrete waste signals already visible in room data.**
- Lights on in empty rooms at night (23–05, > 50 lux, no motion): 37 of 49 Elsys sensors at least once; one sensor (`A81758FFFE0362B3`) is lit in 45% of empty night hours, two more in 15–18%. (Could be a corridor/emergency light — verify on site.)
- Warm while empty (> 22.5 °C): 8% of Elsys sensor-hours, 5% RN2483.
- Cold while occupied (< 19 °C): 2.5–6.7% → comfort constraint for any setback strategy.

**F7 – CO₂ is not informative yet.** One sensor, never > 1000 ppm (> 800 ppm in 0.01% of hours), mean 536 ppm occupied vs 478 empty. CO₂-driven ventilation savings can't be estimated from this data → the SCD41 nodes in the BOM are needed.

---

## 3. KPIs

Grouped by what they measure. "Baseline" = value in the current data where it can be computed.

### A. Edge AI / sensing-pipeline energy (proposal's ≥ 30% target, T1–T2)
| KPI | Definition | Baseline |
|---|---|---|
| A1 Uplinks per sensor-day | transmitted messages / active sensor-day | **306** (Elsys + RN2483) |
| A2 Uplink reduction | 1 − policy uplinks / always-on uplinks | 0% → 68% (P3) |
| A3 Energy per sensing event (mJ) | measured with PPK2 / Otii on Thingy:53: sense + infer + radio | *to measure in T1* |
| A4 Energy per inference (mJ) | per model, per device (Thingy:53, Pi 5 + Hailo, Jetson) | *to measure in T1* |
| A5 Pipeline energy per room-day | A1 × energy/uplink + inferences × A4 + sensing energy | *T1 × this data* |
| A6 Duty cycle / sleep share | share of time radio + CPU asleep | *T1* |
| A7 Agent/LLM energy per decision | energy of one LLM/agent invocation on Pi 5 + Hailo, × invocations/day | *T1, new* |

### B. Information quality (savings must not cost reliability)
| KPI | Definition | Baseline / target |
|---|---|---|
| B1 Temperature reconstruction MAE | receiver's last-value vs full stream | P3: **0.038 °C** (target < 0.1 °C) |
| B2 Temp p99 error | | P3: 0.2 °C |
| B3 RH MAE | | P3: 0.17 % |
| B4 Occupancy state accuracy | share of time receiver's occupancy is right | P3: 100% |
| B5 Occupancy onset latency | time from first motion to receiver knowing | P3: 0 s (event-driven) |
| B6 Prediction accuracy | e.g. next-hour temp / occupancy MAE, F1 for the on-device models | *T2* |

### C. Resilience
| KPI | Definition | Baseline |
|---|---|---|
| C1 Day coverage | days with data / active days | ≥ 99.9% (CO₂: 91%) |
| C2 Outage-days | sum of gaps > 6 h | 239 total across fleet |
| C3 Consensus disagreement | spread between co-located nodes (needs ≥ 2 nodes/room → BOM pilot) | *pilot* |
| C4 Decision availability offline | share of decisions still made when gateway/backhaul is down | *T3* |
| C5 Battery health | share of readings < 3.0 V; projected lifetime under each policy | 4.2k / 32k low-battery rows |

### D. Building-energy conservation opportunity (data-derived, for the agent to act on)
| KPI | Definition | Baseline |
|---|---|---|
| D1 Empty-hour electricity share | kWh in hours with < 10% sensed occupancy / total | 1.9% Ravelijn … 9.7% Carré (Zilverling 7.8%) |
| D2 Empty-to-busy load ratio | mean load empty / mean load busy | elec 0.46–0.66 (Ravelijn 0.08); heat 0.74–2.06 |
| D3 Unoccupied room-hours | share of sensor-hours without motion/presence | 69% |
| D4 Lights on while empty | share of empty night hours with > 50 lux | 2.3% Elsys; worst sensor 45% |
| D5 Overheated empty rooms | share of empty hours > 22.5 °C | 8% Elsys / 5% RN2483 |
| D6 Comfort violations | occupied hours < 19 °C (or CO₂ > 1000 ppm) | 2.5–6.7% |
| D7 Occupancy forecast accuracy | how well the edge model predicts empty periods (enables pre-emptive setback) | *T2* |

---

## 4. Baseline benchmark: send/no-send policies

Replay of 11.4M climate messages from 90 Elsys + RN2483 sensors; receiver holds the last received value.

| Policy | Uplinks kept | Uplinks / sensor-day | Temp MAE | Temp p99 err | RH MAE | Occupancy wrong |
|---|---|---|---|---|---|---|
| P0 always-on (current) | 100% | 306 | 0 | 0 | 0 | 0% |
| P1 fixed 15 min | 26% | 78 | 0.032 °C | 0.3 °C | 0.12% | **13%** |
| P2 occupancy-adaptive (5 min busy / 30 min empty) | 47% | 144 | 0.031 °C | 0.4 °C | 0.11% | 0% |
| **P3 deadband 0.2 °C / 2 % RH + occupancy events + 1 h heartbeat** | **32%** | **98** | **0.038 °C** | **0.2 °C** | 0.17% | **0%** |
| P4 P3 + 30 min floor while empty | 31% | 95 | 0.047 °C | 0.4 °C | 0.19% | 0% |

**Reading it:** naive downsampling (P1) saves the most but misses 13% of occupancy state — unacceptable for occupancy-driven control. P3 removes **68% of uplinks** without losing occupancy events and keeps temperature error below the sensors' own resolution. This is a rule-based baseline; the T2 physics-grounded models (predict-then-send-only-on-surprise) must beat it.

Radio energy dominates on LoRa/BLE nodes, so A2 ≈ upper bound for radio-energy savings. Turning this into mJ needs the T1 measurements (A3).

---

## 5. What this means for the architecture (send vs process locally)

| Data | Where to process | When to send to the gateway (Pi 5) |
|---|---|---|
| Temperature / RH | Thingy:53: deadband + tiny thermal model (predict next value) | only when |measured − predicted| > threshold, or 1 h heartbeat |
| Motion / presence | Thingy:53: state machine | immediately on state change (empty ↔ occupied) |
| Light | Thingy:53 | on threshold crossing (dark ↔ lit), especially lit + empty |
| CO₂ (SCD41) | DK node: measure only when occupied or eCO₂ rises | on threshold crossing (800/1000 ppm) |
| Room-level fusion, occupancy forecasting, anomaly detection | Pi 5 (+ Hailo) | — |
| Agent / LLM reasoning (recommendations, explanations, policy tuning) | Pi 5 + Hailo-10H, **event-invoked** (e.g. hourly summary or on anomaly) | — |
| Building energy context (kWh, heat) | pulled by the Pi from the UT Energy API (read-only; hourly) | — |

---

## 6. Gaps and next steps

1. **Ask CFM** for the DevEUI → building/room/floor map (unlocks per-building D-KPIs, physics models per room).
2. **Outdoor weather** (KNMI Twenthe station) to separate weather from occupancy in heating (F5).
3. **T1 measurements** on the Thingy:53 with the PPK2: energy per uplink (BLE/Thread), per sensor read, per inference → converts A1/A2 into mJ.
4. Train first **on-device predictors** (next-hour temperature, occupancy) on this data; benchmark against P3 (uplinks, B1–B6).
5. Measure the energy of one **LLM/agent invocation** on Pi 5 + Hailo (A7) to set how often it may run.
6. Verify the lit-empty-room hotspots (F6) on site.

# What we did on 2026-11-23, step by step

Goal for this week, set this morning: clean the data → system design → initial results → a simulation showing that our buildings can save heating energy. Order devices only if they are truly needed.

## 1. Data preparation
- **Outdoor weather (k01).**
  - We downloaded the KNMI hourly data for station 290 (Twenthe) and checked its fingerprint.
  - We cleaned it into `data/external/knmi/knmi_290_hourly.parquet`. There are 0 missing hours and no values had to be blanked.
- **Room map placeholder (c06).**
  - We confirmed the data has no room or building names.
  - We created `data/derived/sensor_map.csv` with "one sensor = one room", so the real map can be dropped in later without code changes.
- **University calendar (k02).**
  - We typed the official UT academic calendars 2024-25 and 2025-26 into `data/external/ut_calendar/ut_academic_calendar_2024_2026.csv`.
  - It covers lecture, exam, holiday and closure periods, plus public holidays and closure days.
- **Building energy (c07).**
  - We cleaned the UT Energy API data into `data/clean/building_energy_hourly.parquet`.
  - We fixed one duplicate hour and added the two hours missing at the October clock change.
  - We flagged (not blanked) 809 negative values, because they are probably meter arithmetic.
  - Heat comes in whole GJ, so it is only usable as daily totals.

## 2. How the rooms behave thermally
- **s01:** a simple "empty room cools towards outdoors" fit on all empty hours failed. The heating keeps the rooms warm.
- **s02:**
  - Even at Christmas, rooms only fell from about 19.5 to 17–18 °C, so the heating stayed on.
  - Model M3 (thermostat plus heat loss) describes today's operation best.
- **s03:** the buildings' own heat meters confirm that most buildings heated as normal during Christmas.
- **s04:** comfort temperature is about 20.1–20.4 °C. Heating starts around 05:00–07:00, and empty rooms warm up at about 0.4–0.6 °C per hour.

## 3. When are rooms used, and can that be predicted?
- **s05:** heating often starts 0.7–1.3 h earlier than needed on weekdays and about 1.7–2.1 h too early at weekends. About 6–14 % of the heat-loss measure falls before arrival or on unused days.
- **s05b:** most early-morning "arrivals" are short, regular visits (cleaning or security rounds). So a stay of at least 15 minutes is the right heating target.
- **s06:**
  - Most of the saving comes from multi-day empty periods (holidays, weekends), not from fine-tuning the morning start.
  - The confirmed closure calendar alone captures about 90 % of the best possible value.
  - Decisions:
    - calendar knowledge is reserved for the LLM;
    - weekends count only when they directly join a closure;
    - mispredictions are called "occupied on setback" (a comfort risk), never "cold days".
- **s06b:** who was in the rooms during the two Christmas closures. The pattern was not consistent between the two years, so it is given to the LLM as observations, not rules, and with no look-ahead.

## 4. How fast an empty, unheated room cools (τ)
- **s07:**
  - From our own cool-downs: optimistic τ ≈ 140–160 h, central τ ≈ 210–215 h.
  - Longer empty periods showed much larger τ.
- **s07b:**
  - Long empty periods still show heating warm-ups at fixed times (05–07 h, 18 h, 22 h). So they are not free cooling, and the heating restarts even in empty rooms.
  - Pessimistic τ for multi-day setbacks: Elsys 925 h, RN2483 527 h.
  - Four slow-reacting Elsys sensors were flagged, not removed.

## 5. Simulation design (`analysis/sim/DESIGN-simulation.md`)
- **Scenarios:**
  - S0 = today's operation;
  - S1-rule = calendar closure blocks + the room's own history;
  - S1-LLM = the weekly LLM planner;
  - Oracle = perfect knowledge.
- **Room model:** three modes (comfort / setback with a 16 °C floor / recovery). Saving % = the reduction of Σ(indoor − outdoor).
- **τ as a band:** optimistic, central, and pessimistic (pessimistic only for setbacks of 24 h or more).
- **Decisions D1–D5 accepted:**
  - S0 = measured temperatures, with M3 only filling gaps;
  - the rule-based planner gets the closure blocks, with a no-calendar version as a second reference;
  - the pessimistic τ is used only for long setbacks;
  - LLM candidates are listed first;
  - the plan gives heat/setback per day plus an arrival hour.

## 6. The LLM
- **Constraint:** it must be compatible with the Thingy:53 and the Pi.
  - The Thingy can't run any LLM; it only receives the finished weekly plan table.
  - The model must exist as a GGUF file and in Hailo's model list. On Hailo, prompt + answer must fit in 2,048 tokens.
- **Candidates checked:** Qwen2.5, Qwen3, Llama-3.2, Qwen2, DeepSeek-R1-Distill, Ternary Bonsai and Inkling 2 Mini. Inkling was ignored at your request.
- **Chosen for comparison:** Qwen2.5-1.5B (primary), Qwen3-1.7B (quality) and Ternary-Bonsai-1.7B (energy, CPU only). The best one gets deployed.
- **Downloads:**
  - llama.cpp b12359 (CPU build) and the three models, 2.6 GB in total;
  - all fingerprints match;
  - running llama.cpp is the one approved exception to "downloaded files are never executed".
- **Smoke test:**
  - all three models load and answer in about 5 s on the laptop CPU;
  - all three copied the answer template instead of deciding.

## 7. Written today, not yet run
- **`analysis/sim/plant.py`:** the room model as small C-portable functions (cooling, setback with floor, recovery, warm-up lead).
- **`analysis/sim/s08_plant_and_s0.py`:**
  - the room parameter table;
  - S0 per room-hour for the test heating season, with gap fills flagged and both arrival definitions;
  - an out-of-sample check of the setback model on test cool-downs.
- **`analysis/sim/llm_planner.py`, the fixed prompt:**
  - the answer is now forced into a strict JSON format: 7 days, Mon–Sun, "heat" or "setback", an hour or null;
  - the evidence is shown as a compact history table, the calendar and the observations, without a template to copy.
- **`analysis/sim/s10a_prompt_test.py`:** tests the fixed prompt with all three models on 2 rooms × 3 real weeks (before, during and after Christmas 2025).

## 8. After the summary was first written
- **s08, first run.** Part A (room parameters) finished. Part B then stopped with an error, because unknown 5-min occupancy (NA) was compared directly.
  - Fixes, explained before re-running: an unknown slot now counts as "not occupied", so it breaks a stay, as designed; the 5-minute gap check was rewritten; a deprecated pandas call was replaced.
- **s08, re-run (complete):**
  - **Room parameters** for 85 rooms: comfort about 20.3–20.4 °C; warm-up speed 0.60 (Elsys) and 0.42 (RN2483) °C/h; the τ band. 5 rooms have a non-physical M3 value, flagged.
  - **Today's operation (S0):** 316,285 room-hours. 91 % (Elsys) and 81 % (RN2483) are measured; the M3-filled rest is mostly months-long sensor outages.
  - **Model check on unseen data:** the setback model predicts overnight cool-downs well (error about 0 °C after 12 h). After 24–48 h it is 0.5–1.9 °C too cold, so the central τ overstates multi-day savings and the pessimistic case is needed.
- **Decision D6:** savings and comfort are counted on **measured hours only**. Filled hours only keep the room model continuous.
- **Questions answered:**
  - "occupied on setback" (people came on a day planned as setback);
  - that no prediction or simulation has run yet;
  - s06 and s08 again;
  - M3 (thermostat plus heat leak, now only a gap filler);
  - sXX = steps, not models;
  - M1, M2, M3 and M6.
- **s09 written** (rule-based planner + oracle + saving % and comfort): not run yet that day. *It was run on 2026-11-24; see [day-summary-2026-11-24.md](day-summary-2026-11-24.md).*

- **Way-ahead plan agreed** and saved in [plan-way-ahead-2026-11-23.md](plan-way-ahead-2026-11-23.md). It covers finishing the simulation, a new system design document in 10 sections (including the device decision), and the Friday write-up.

## Still to do
- ~~Run s09~~: done on 2026-11-24, see [day-summary-2026-11-24.md](day-summary-2026-11-24.md). Run s10a, then check the results.
- Write and run s10 (the full LLM run) and s11 (all results).
- Write the system design document (see the way-ahead plan).
- Run e01 (building energy check, converting the saving % to kWh) before the write-up.
- Friday write-up.
- Later: the real room/building map and heating schedules from CFM, then the measurements on the Pi and the Thingy.

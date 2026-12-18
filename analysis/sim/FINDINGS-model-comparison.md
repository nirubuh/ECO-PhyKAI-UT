# Smarter room heating: which planning method works best?

## The question
University rooms are heated even when nobody is there. Turning the heating down in empty rooms saves energy, but if it is done wrongly, people walk into a cold room. **We compared different methods for deciding when each room should be heated, using about 1.5 years of real sensor data from 72 rooms.**

## How we tested
- Each room has a sensor that measures **temperature** and **whether someone is present**.
- Every method was tuned on one winter (2024-25) and then **tested once on the next winter (2025-26)**, using only information it would have had at the time.
- A computer model of each room calculated two scores:
  - **Energy saved:** how much less heating is needed (higher is better).
  - **Cold hours:** hours when people were in a room that was too cold because of the plan (lower is better).
- Every method has a **safety rule**: if someone shows up in a room that was supposed to be empty, the heating switches back on.

## Results (winter 2025-26, 72 rooms)

| Method | What it does | Energy saved | Cold hours |
|---|---|---|---|
| **Current simple rule** (starting point) | Heats a room on the weekdays it was used in recent weeks | 2.7 % | 773 |
| AI language models (3 small models) | Asked each week to plan every room | 1.3–2.0 % | 1,200–1,600 |
| Forecasting models (3 models) | Predict room use from its history | 2.0–2.4 % | 1,000–1,200 |
| Statistical model | Predicts used days from past patterns | 1.7–2.7 % | 800–1,000 |
| Arrival + departure prediction | Predicts when people arrive and leave each day | 2.9 % | 450 |
| **Our new method** | **Starts heating a bit earlier in the morning; in the evening, turns it down once the room has been empty for 1 hour** | **2.9 %** | **481** |
| Our new method, energy-focused | The same evening rule, with the normal morning start | **3.1 %** | 874 |

For comparison, a planner that knows the future perfectly (which days are used, arrival and departure) would reach about **4.0 %** (3.02 / 3.99 / 4.56 % over the τ cases, s17 `oracle_dep_oracle`); the new method reaches about three quarters of that (2.92 of 3.99 %). Knowing only the days and the arrival gives 3.31 % (s09 `oracle`).

*Correction 2026-11-26:* this line said "about 3.1–3.3 %" before. That mixed the s09 oracle, which has no evening turn-down (3.31 %), with C2 + true departure + safeguard (3.12 %, s17), and was not the full upper bound. Backup: `out/FINDINGS_backup_2026-11-26_pre-oracle-fix.md`.

## What this means in energy
We applied the saving percentages to the measured heating energy of 7 campus buildings (October 2025 – early March 2026). Only the part of the heat that depends on the weather is counted, because turning the heating down does not reduce hot water or other constant use.

| Method | Heat saved, 7 buildings (Oct – early Mar) |
|---|---|
| Current simple rule | about 121 MWh |
| **Our new method** | **about 131 MWh** (range 101–186 MWh) |
| Our new method, energy-focused | about 138 MWh |

- The new method saves about **10 MWh more** than the current rule over this period.
- **The small computer that runs it** (one Raspberry Pi per building) uses about 18–32 kWh a year. The heat it saves covers that **in less than a day**. Even counting only the extra saving over the current rule, it takes about 3–5 days.

## What we learned
1. **Our new method is the best overall:** it saves more energy than the current rule *and* has about **40 % fewer cold hours**.
2. **AI language models and forecasting models did worse than the simple rule** on both energy and comfort. Guessing *which days* a room is used is already done well by the simple rule.
3. **The gains come from timing within the day:**
   - starting the heating a little earlier in the morning roughly halves the cold hours;
   - turning the heating down once the room has been empty for an hour saves the energy.
4. **Watching the sensor works better than predicting.** Waiting for an empty room gets almost the same saving as knowing exactly when people leave.
5. **It is cheap to run:** a few simple checks per room per hour, so it fits on a small computer such as a Raspberry Pi.
6. **People's habits change between years.** People returned to rooms after the heating was turned down more often in 2025-26 than in 2024-25. The method therefore has to be re-checked each year, and a self-adjusting version makes a room wait longer when people often come back.

## Limitations
- The savings are **calculated with a room model**, not measured on real energy meters.
- The method was tested on **one winter**. The self-adjusting version was improved after seeing the results, so it needs a new winter to confirm it.
- Some sensors may report presence when nobody is there. In those rooms every method saves less.
- **The energy figures are a scale estimate.** We do not know which rooms are in which building, so we assumed each building's rooms behave like our 72 rooms. The meters also cover corridors, halls and ventilation.

## Next steps
1. ~~Test variations of the safety rule and of the minimum temperature~~ **Done:** the new method stays ahead at 15, 16 and 17 °C and with every version of the safety rule, but the safety rule must stay on.
2. **Measure the Raspberry Pi's real power use.** The system design is written: [short version](../../study-guide/system-design.md), [technical version](../../study-guide/system-design-technical.md).
3. **Agree with Campus & Facility Management** how rooms can be turned down one by one, and get the room-to-building map.
4. **Confirm the results on a new winter** (2026-27), ideally in a small real-world trial with the heat meters.
5. **Find a supporting role for the AI model** (for example, explaining plans or flagging unusual rooms) instead of using it to plan.

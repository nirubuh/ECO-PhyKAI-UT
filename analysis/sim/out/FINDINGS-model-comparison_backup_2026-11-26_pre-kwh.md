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

For comparison, a planner that knows the future perfectly would reach about 3.1–3.3 %.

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

## Next steps
1. **Convert the savings into kWh and euros**, and work out how quickly the system pays for itself.
2. **Test variations of the safety rule** and of the minimum temperature (15 °C or 17 °C instead of 16 °C).
3. **Write a design document** for running the method on a Raspberry Pi in real rooms.
4. **Confirm the results on a new winter** (2026-27), ideally in a small real-world trial.
5. **Find a supporting role for the AI model** (for example, explaining plans or flagging unusual rooms) instead of using it to plan.

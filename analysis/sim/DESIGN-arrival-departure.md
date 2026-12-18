# Design: arrival and departure models (s18), draft 2026-11-25

**Status:** design only, nothing written or run. **Decided by the user 2026-11-25: D1 = a (day-level coverage on 2024-25), D2 = 90 % / 90 % (95 % / 95 % reported as a second pre-declared setting). D3 (after the light check, `s18a_check_light.py`): the models are FITTED on confirmed rooms only = the 39 "lit" main rooms (late stays confirmed by light) + the 14 "too_few" main rooms (empty in the evenings, almost no late stays to confirm) = 53 rooms. The 21 unconfirmed main rooms (18 "dark" + 3 "mixed") are not used in the fit; they are still simulated and reported apart, like the flagged rooms. No data is deleted.**

## Why
- **Arrival:** 622 of C2_safeguard's 773 extra cold hours are late warm-ups. s16 showed that starting one hour earlier cuts them to 335 for −0.16 pp saving, but that was found on the test season.
- **Departure:** s17 showed that a perfect departure adds +0.42 pp to C2_safeguard (2.70 → 3.12 %), about twice what perfect day plans could add (+0.21 pp). It also adds 145 cold hours from colder mornings.
- So the two models belong together. A **late** departure estimate protects the evening, and an **early** arrival estimate wins back the mornings the evening setback makes colder.

## What stays the same
- **Day plan:** C2's heat / setback days, unchanged; the presence safeguard is always on in the design.
- **Simulation:** plant, τ cases, scores and the s09 reproduction check, as in `simulate_plans.py`.
- **Data rules:**
  - Train / test split: 2024-08 → 2025-08 / 2025-09 → 2026-03.
  - No look-ahead: each Monday's prediction uses only days before that Monday.
  - No calendar features beyond the confirmed closure blocks (calendar knowledge is reserved for the LLM).
  - No imputed data: unknown days and evenings are left out, never filled.

## Step s18a: departure history (data step)
- For every room-day from 2024-08: **departure = the last local hour with a 15-min stay**, using the same occupancy source and 15-min definition as s05 / s08.
- Kept only when every hour after it is known (the s17 rule); otherwise departure is unknown for that day.
- **Guard:** on the test season it must reproduce s17's departure hours exactly, so the model's target is the same thing s17 measured.

## Step s18: the two models
**Targets** (on used room-days with a known value):
- A = the arrival hour (s05d `first_arrival_15min`, as now);
- D = the departure hour (s18a).

**Model: linear quantile regression** at quantile q, pooled over all rooms, built on room-relative features. It is fitted by minimising the pinball (quantile) loss in plain numpy (IRLS). Pooling means one small set of weights for all rooms; the result is a dot product, which a Pi or even a Thingy can run.
- Features, each computed from days before the Monday only:
  - this room's same-weekday history (last 8 known same weekdays): median, 20th and 80th percentile of A (or D), and the number known;
  - this room's all-weekday median of the last 4 weeks;
  - weekday (7 dummies);
  - whether the previous day was a closure-block day (first day after a closure).
- **Refitted every Monday on all earlier weeks** (expanding window, as the s13 v2 calibration), so validation and test are both fully out of sample.

**Rule baselines (the bar the models must beat):** the same-weekday rolling quantile of the room's own last 8 values, at the same coverage. This is what C2's arrival already is, at the 20th percentile. If the regression is not better than this rule, the rule is used, because it is simpler.

## Tuning: choosing q on the 2024-25 heating season
- **(D1) How to choose q:**
  - **a. Day-level coverage target (recommended):**
    - Arrival: the smallest lead whose predicted arrival is at or before the actual arrival on ≥ **90 %** of used days.
    - Departure: predicted departure at or after the actual departure on ≥ **90 %** of used days.
    - This needs no new simulation data. It reads as "we are on time / not too early on 9 of 10 days".
  - **b. Hourly simulation on 2024-25:** first build S0 for 2024-25 (extend s08), then choose q by simulated saving and cold hours with a fixed rule. This is closer to what we report, but it needs a new data step and more checks.
- **(D2) Coverage targets:** 90 % / 90 % proposed. 95 % is safer for comfort but saves less; it could be reported as a second, pre-declared setting.
- Validation weeks: Mondays 2024-10-07 → 2025-03-03. Early October 2024 has only about 8 weeks of history; that is fine, because the rule needs ≥ 3 known same weekdays and falls back to the room's train profile below that.

## Test: once, on 2025-09 → 2026-03 (`s18b`, hourly simulation)
All planners use C2's days and the safeguard; only the hour rules change.

| planner | arrival | departure |
|---|---|---|
| C2_safeguard (reference) | C2 (rolling 20th percentile) | none (heat until midnight) |
| C2_arrQR_sg | regression, chosen q | none |
| C2_depQR_sg | C2 | regression, chosen q |
| C2_arrQR_depQR_sg | regression | regression |
| C2_arrRule_depRule_sg | rolling quantile rule at the same coverage | rolling quantile rule |

- **Evening hours:** after floor(predicted departure) they count as empty on heat days. If someone comes back, the safeguard ends the setback for the rest of that day.
- **Day-level scores:**
  - arrival: share of days on time, minutes early / late, pinball loss;
  - departure: share of days set back while people are still there, evening hours saved.
- **Hourly scores:** saving % (3 τ cases), extra cold hours split into plan miss / late / **evening** (a new split: cold hours after the predicted departure).
- s15 adds the s18b rows (status: pre-registered).

## Order of work
1. s18a: departure history + guard.
2. s18 fitting + validation on 2024-25 → print the chosen q (the user sees it before the test).
3. s18b: one test run + s15.

Each step needs the user's OK before running.

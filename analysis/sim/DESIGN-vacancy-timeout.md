# Design: custom "predict + observe" planner with a vacancy timeout (s19), draft 2026-11-25

**Status:** design only, nothing written or run. **Decided by the user 2026-11-25:**
- parts: the vacancy timeout only (no no-show rule, no hourly probability model);
- tuning: a return-rate target on the 2024-25 occupancy history (no new simulation data step);
- morning arrival: the s18 rule arrival, q = 0.02 (`A_rule_90`).

## Why
- The plant already starts each warm-up early: it predicts the temperature at the planned arrival and starts heating `lead_hours` before it (`simulate_plans.py` lines 158–160, using the room's τ and the outdoor temperature). A learned warm-up margin would repeat this, so it is not part of the design.
- C2_safeguard's 773 extra cold hours are 622 late (people arrive before the predicted hour) and 151 plan misses. The s18 arrival handles the late hours.
- The evenings hold the remaining saving. A perfect departure adds +0.42 pp (s17). Predicting the departure in advance is either too cautious (s18b QR: +0.05 pp) or rough (rule: +0.29 pp).
- Once deployed, the system sees the sensors during the day. The safeguard already uses that to turn heating back **on**. The vacancy timeout uses it to turn heating **off** once a room has been empty for a while. It looks only at the past, never ahead.

## The planner
- **Day plan:** C2's heat / setback days, unchanged.
- **Morning:** the s18 rule arrival (`A_rule_90`, from `s18_test_predictions.csv`); if it is missing, C2's arrival (as in s18b).
- **Vacancy timeout (heat days only):**
  - At the end of each local hour h, the timeout fires if all of these hold:
    - the room has had at least one 15-min stay earlier that day;
    - h + 1 ≥ H0, the earliest timeout hour;
    - the hours h − k + 1 … h are all **known** and have **no occupied 5-min slot at all** (`occ_any` false).
  - When the timeout fires, hours h + 1 … 23 count as empty (setback).
  - If someone comes back, the safeguard ends the setback, as now: a 15-min stay restarts the heating for the rest of the day.
  - The condition uses `occ_any`, not `occ_15min`, because `occ_any` needs no future slots. Any presence at all resets the count, which also makes it stricter.
  - An unknown hour (no data) blocks the timeout: no data, no setback.
- **Parameters:** k (empty hours, grid 1, 2, 3) and H0 (earliest hour, grid 12, 14, 16, 17, 18).
- The whole rule is a few comparisons per hour, so it can run on a Pi or a Thingy.

## Step s19a: tuning on 2024-25 (data only, no simulation)
- **Data:** hourly `occ_any` / `occ_15min` per room for 2024-08 → 2026-03, rebuilt with s18a's code (s18a does not save the hourly table).
  - **Guard G1:** the rebuilt table must give s18a's departure hours exactly (0 differences).
- **Days:** used heat days of the **confirmed rooms** (D3: 39 lit + 14 too few = 53) in the heating months Oct 2024 → Mar 2025. "Used" = at least one 15-min stay that day (as s05).
- **For each (k, H0):**
  - **return rate** = share of days where the timeout fires and a 15-min stay follows later that day (the safeguard would re-heat; those people met a cooler room);
  - **hours set back** = mean evening hours after the timeout per used day, up to midnight, minus re-heated hours after a return.
- **Choice:** among the settings with return rate ≤ **10 %**, the one with the most hours set back (ties: larger k, then later H0). Second pre-declared setting: ≤ **5 %**.
- **Stability rule (added by the user 2026-11-25, before any run, against overfitting):**
  - A setting qualifies only if it meets the target on the whole season **and** in each half (H1 Oct–Dec 2024, H2 Jan–Mar 2025).
  - If none qualifies, the setting with the lowest worse-half return rate is taken and marked "not reached".
- **Spread over rooms (report only):** per-room return rate for the chosen settings (rooms with ≥ 10 fired days) and the share of rooms above 20 %.
- **Output:** the full grid (season and halves), the two choices and the room spread, shown to the user before the test.
- **No look-ahead:** the 2024-25 season only; test-season days are not read for the choice.

## Step s19b: one test on 2025-09 → 2026-03 (hourly simulation)
- Plant, τ cases, scores and the s09 reproduction check copied from `s18b_simulate_models.py`.
- **Planners:**

  | planner | arrival | evening |
  |---|---|---|
  | C2_safeguard (reference) | C2 | none |
  | C2+A_rule_90+D_rule_90_sg (s18b best) | rule | rule departure (predicted) |
  | **C2+A_rule_90+VT10_sg (main candidate)** | rule | vacancy timeout, 10 % setting |
  | C2+A_rule_90+VT05_sg | rule | vacancy timeout, 5 % setting |
  | C2+VT10_sg | C2 | vacancy timeout, 10 % (the timeout's own effect) |
  | **C2+A_rule_90+VT10ad_sg** | rule | vacancy timeout, 10 %, **adaptive per room** (see below) |

- **Safeguard:** the timeout is designed only with the safeguard. Rows without it are printed for completeness only, because without the safeguard nobody re-heats after a return.
- **Scores:**
  - saving % (3 τ cases);
  - extra cold hours split into plan miss / late / **after timeout** (occupied in an hour after the timeout fired, before the safeguard re-heats);
  - how often the timeout fires and the share of those days with a return.
- **Groups:** main 72; confirmed 53; unconfirmed 21 (reported apart); flagged apart.
- **s15:** adds the s19b rows (status "tuned 2024-25").

## Keeping it right on future data (added by the user 2026-11-25)
Two cheap mechanisms, both computable on a Pi, against room use changing over the years:

1. **Seasonal re-tune:** at the start of each heating season, re-run the s19a choice (k, H0, stability rule) on the previous heating season only.
   - The s19b test is exactly one round of this: tuned on 2024-25, used in 2025-26.
   - Later seasons are not in our data, so this is the deployment procedure, not something we can test further.
2. **Adaptive timeout per room (tested in s19b as `VT10ad`).** All rules are fixed now, before any result:
   - Every room starts the season with the chosen k (VT10).
   - Every Monday, for each room, count the fired days with known evenings in the **last 28 days before that Monday** (no look-ahead), under that room's current k.
     - If there are at least **5** such days and the return rate is above the **10 %** target, the room's k goes up by **1 hour**, up to a maximum of **4**.
     - k never goes down during the season. It resets to the chosen k at the next season's re-tune.
   - The return rate counts the returns the timeout actually caused in the simulation, day by day, using only days already finished.
   - H0 stays the global choice.
   - Reported in s19b: how many rooms had their k raised, to what value, and when.
3. **Fix of the adaptive rule (user, 2026-11-26, POST-HOC: after the s19b test).**
   - **Why:** in the test, VT10ad raised k 135 times in 61 rooms and saved less. With only 5 fired days, one return is already 20 % > 10 %, so the rule reacts to noise.
   - **The fix (`VT10adw`):** raise k only if the return rate is above 10 % **with confidence**: the one-sided 95 % Wilson lower bound must be > 10 %. Examples: 1 return in 5 days → 4.6 %, no raise; 4 in 10 → 19.4 %, raise; 6 in 20 → 16.4 %, raise. Everything else is as VT10ad (28 days, ≥ 5 days, +1 h, max 4, only days under the current k).
   - **Honesty steps:**
     - the rule is fixed now, with no grid or tuning;
     - it is first replayed on 2024-25 only (s19c, alongside the fixed and v1 rules);
     - then it is run once in s19b as an extra row, labelled **post-hoc** in s15;
     - VT10ad and every other row stay as they were (guard G3).
   - The rule code is now in `timeout_rule.py`, shared by s19b and s19c.

## Known limits (to state in the write-up)
- Rooms the occupancy sensor sees badly (the 18 "dark" rooms) may keep reporting presence. The timeout then rarely fires there: a lost saving, not lost comfort.
- A return after the timeout costs comfort during the re-heat. The safeguard re-heats at the room's warm-up speed, so these cold hours are counted, not hidden.
- One k and H0 for all rooms at the start of the season (the per-room probability model was not chosen). Only the adaptive variant changes k per room, and only upward.

## Order of work
1. s19a: rebuild hourly occupancy + G1, tuning grid, show the choice (needs the user's OK to run).
2. s19b: one test run + s15 (needs the user's OK to run).

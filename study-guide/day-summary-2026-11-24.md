# What we did on 2026-11-24, step by step

Continues [day-summary-2026-11-23.md](day-summary-2026-11-23.md) and follows the [way-ahead plan](plan-way-ahead-2026-11-23.md). The full method and numbers are in `analysis/sim/README.md`, section s09.

## 1. s09: the first saving simulation
- **What it does, in simple terms:**
  - For every room and hour of the test heating season, it asks: "what would the temperature have been if the heating had followed this plan instead of today's schedule?"
  - Planned-empty hours cool down (16 °C floor), the room warms up again before the planned arrival, and in-use hours stay as today.
  - It then reports the saving in heat loss (%) and the extra hours people sat in a room that was too cold ("occupied on setback").
- **v1 run.** Copies are in `analysis/sim/out/s09_v1/`. Even the perfect-knowledge oracle had 1,528 "late" cold hours, which was suspicious.
- **s09b check (read-only).** It found the cause: the warm-up was capped at today's temperature each hour. When today's heating was still cool before the arrival, the simulated room was held down, then trailed behind (984 of the oracle's hours).
- **v2 fixes, each explained before re-running:**
  - the warm-up aims at today's temperature at the arrival hour;
  - the late warm-up stops once the room catches up;
  - a room that is already warm enough doesn't cool again;
  - rooms without a plan no longer crash the run;
  - guards that stop the run on bad input, plus a new edge-case report (`s09_edge_report.csv`).

## 2. Results (central τ, measured hours only)
| Planner | Saving % (optimistic / central / pessimistic) | Extra cold occupied hours |
|---|---|---|
| Morning start only (P0) | 0.6 / 0.5 / 0.5 | 854 |
| Room history, no calendar (P3) | 1.8 / 1.5 / 1.0 | 986 |
| **Rule: history + closure calendar (C2)** | 3.3 / 3.0 / 2.3 | 1,522 |
| Oracle (perfect knowledge) | 3.6 / 3.2 / 2.4 | 557 |
| **C2 + presence safeguard** | 3.0 / 2.6 / 2.0 | **776** |

- **Where today's heat loss is:** weekdays 63 %, weekends 24 %, Christmas closure 13 %. The Christmas closure alone saves about 10–13 %.
- **The rule planner already gets 93 % of the oracle's saving.** An LLM can add at most about 0.2 points of saving. Its real chance is **comfort**.
- **6 rooms had no plan at all** (9 measured hours in total). They are counted as "no change".

## 3. Presence safeguard (added and run)
- **The rule:** if someone stays 15 min in a room during a planned-empty hour, the setback ends for the rest of that day.
- **Effect:** plan-miss hours fell by 82 % (796 → 146) and all extra cold hours by 49 %. The cost is −0.38 points of saving (2.97 → 2.59 %).
- **Why it belongs in the design anyway:** it's a few lines on the Pi or Thingy, and it protects against any planner error (wrong LLM answer, network down, calendar change).

## 4. Decisions
- The LLM is compared as **LLM + safeguard vs C2 + safeguard**, mainly on comfort at equal saving.
- **Safeguard variants go into s11 as a sensitivity** (central τ, 16 °C floor only):
  - off;
  - all-day (the main reference, fixed in advance);
  - no-night (stays before 05:00 don't trigger);
  - hold (heat only while occupied plus 2 h).

## 5. s09b re-run on the final output
- The totals match s09 exactly: oracle 557 and C2 1,522 extra cold hours.
- **The v1 artifact is gone:** the oracle's "today held the warm-up down" hours fell from 984 to 22.
- **Why the oracle still has cold hours:**
  - 58 % come from the room's real warm-up speed. They are small, about 0.2 °C short.
  - 38 % are night stays at 00–04 h, which fall before the 05:00 arrival rule. They are shallow (0.1 °C).
- **C2's cold hours are 80 % plan misses** and deep (1.55 °C), exactly what the safeguard fixes.

## Still to do
- Run s10a (prompt test), then write and run s10 (full LLM run) and s11 (results, sensitivity runs including the safeguard variants and 15/17 °C floors, model choice).
- Write the system design document.
- Run e01 (kWh and payback) before the write-up.
- Ask CFM whether rooms can be set back one by one (the simulation assumes so).

## 6. s10a: first real LLM test (3 models × 2 rooms × 3 weeks)
- **First run failed:** llama.cpp's new chat tool (`llama-cli`) clashed with the JSON answer format. We switched to its classic tool (`llama-completion`, same download) and checked one call first.
- **The answer format was tightened:** a heat day must now have an arrival hour (05–22), and a setback day must have none.
- **Result:** all 18 answers are valid, about 13 s each on the laptop, and well within the 2,048-token Hailo limit.
- **Plan quality is weak so far** (only 21 scored days per model, too few to rank):
  - no model set back the whole Christmas closure week, which the simple rule does;
  - arrival hours are off by about 4 h;
  - one test room had no data in the chosen weeks.
- **The confidence label** is the model's own guess. It isn't calibrated (Bonsai always says "low") and isn't used by the controller.

## 7. s10a run 2: better prompt
- **Changes:**
  - the prompt now gives a ready-made summary per weekday ("used 8 of 8 weeks, usual arrival 15 h");
  - the room's own record on past closed days is shown;
  - closure days in the history are marked "C" and not counted;
  - the misleading 23-h context line is gone;
  - test rooms must have data in the test weeks.
- **Confidence** is now calculated from the history, not asked from the model.
- **Result:**
  - arrival hours are now right to about 0.2 h (they were off by about 4 h);
  - days correct: Qwen2.5 88 %, Qwen3 83 %, Bonsai 76 %; the C2 rule got 79 %;
  - all answers are valid and stay under 1,100 tokens.
- **Caution:**
  - the "busiest" room looks like a sensor stuck on "occupied" (a stay at 05:00 every day, including Christmas). It flatters the LLMs and hurts C2;
  - 2 rooms × 3 weeks is still far too small to rank the models.
- **To decide before s10:** how to handle always-"occupied" sensors.

## 8. s05c: rooms that look occupied around the clock
- **Decision:** flag such rooms and report them apart. Nothing is removed.
- **The profile of 90 rooms shows:**
  - most rooms are empty at night (Elsys median 0.3 % of night hours);
  - a group of RN2483 sensors is "occupied" in 50–100 % of night hours.
- **Candidate rules:**
  - "there at 05 every day": 4 rooms;
  - "occupied most nights" (≥ 50 %): 13 rooms;
  - "used on ≥ 90 % of closed days": 10 rooms;
  - either of the last two: 15 rooms.
- **The s10a "busy" room is caught** by the night and closed-day rules, but not by the "05 every day" rule.
- **Proposed flag:** night ≥ 50 % OR closed days ≥ 90 % (15 rooms), still to be confirmed.

## 9. s09c: flagged rooms reported apart
- **Flag chosen:** occupied in ≥ 50 % of night hours OR used on ≥ 90 % of closed days. That's 15 rooms, but only 7 have test-season data (3.6 % of today's heat loss).
- **Main result (72 normal rooms, central τ):**
  - C2 rule saves 3.0 %; with the safeguard 2.7 %; perfect knowledge 3.3 %;
  - extra cold hours: 1,054 for C2 and 776 with the safeguard (0.9 % of occupied hours).
- **The flagged rooms caused a third of C2's cold hours** from only 3.6 % of the heat loss.
- **The safeguard handles them by itself:** a constant "presence" stops every setback, so 0 saving and 0 cold hours there.
- **New reference for the LLM:** C2 + safeguard on unflagged rooms, 2.68 % (central). *(Updated to 2.70 % in section 10.)*

## 10. Option A: full-year history for the look-back
- **Problem:** the room history only covered October–March. So in the first test weeks (from 29 Sep) the 8-week look-back of every planner was empty ("?" in the LLM prompt), and the rule planner looked back to March.
- **Decision:** option A, full history. Only the look-back changes; planning and scoring stay on the heating season.
- **s05d:** the same day history as s05, built for every month. **Check:** all 20,243 old days are identical (0 differences). Nothing is filled in or guessed.
- **s06 re-run:** the same scored days and the same truth (checked, 0 differences); only the predictions changed. Summer days get no heat-loss value. Old outputs are kept.
- **Finding:** August 2025 was used on only 42.5 % of days (summer holiday). The "last 8 weeks" rule now sees those empty weeks and wrongly sets rooms back when teaching restarts: 9 → 34 wrong setbacks in the week of 29 Sep, and 13 → 26 the week after. This is an exception a calendar-aware LLM could handle better.
- **s09 / s09c re-run (72 normal rooms, central τ):**
  - C2 rule: 3.10 % saving, 1,193 extra cold hours (was 3.02 %, 1,054);
  - C2 + safeguard: **2.70 %**, 773 cold hours (was 2.68 %, 776). The safeguard absorbs the early-October misses;
  - perfect knowledge is unchanged at 3.31 %.
- **New main reference:** C2 + safeguard, **2.70 %** (range 2.06–3.08 %).
- **LLM prompt check:** 4 of 6 test prompts are identical. The 2 Christmas-week prompts changed only in the closed-day evidence line, which now also counts the six spring 2025 holidays. **Accepted**, and the check allows only that line to differ.
- **Next:** the logistic-regression planner (step 1), then the full LLM runs (about 6 h per model).

## 11. s12: logistic-regression planner (cheap learned planner)
- **What:** a small statistical model (10–11 weights, fits on a Thingy:53) that gives the probability that a room is used on a day, from its recent history. It is refitted each week on past data only.
- **Versions:**
  - fixed in advance: history only (`LR_hist`), and history + closure blocks (`LR_cal`);
  - one **post-hoc** version, added after seeing the results: LR_cal plus C2's closure rule.
- **Holiday features were tried in the plan and removed:** too few holidays to learn from (overfit), and the calendar stays the LLM's input.
- **Results (72 normal rooms):**
  - the probabilities are honest: days given 80–90 % were used 88 % of the time, much better calibrated than the rules;
  - on normal days the model makes fewer wrong setbacks than C2, also in early October;
  - but on its own it keeps heating most Christmas-closure days;
  - the post-hoc combination with a 0.3 threshold is the best day-level planner: 92.5 % correct, 241 occupied-on-setback days (C2: 339), 582 heated-unused days (C2: 500).
- **Not known yet:** the energy saving, which needs the hourly simulation.

## 12. Time-series models downloaded
- **Licenses checked:**
  - Timestral has a revenue clause that likely excludes UT, so it was dropped;
  - TimesFM 3.0 and Moirai are non-commercial;
  - IBM TTM doesn't run on our Python.
- **Chosen (all free, Apache-2.0):** Chronos-2 (120M), Chronos-2-small (28M, Pi-friendly), TimesFM 2.5 (200M).
- **Installed and downloaded:** about 1.7 GB, and the file sizes were checked.
- **Next:** simulate the s12 plans, then the Chronos / TimesFM planners.

## 13. s12b: hourly simulation of the logistic plans
- **Check passed:** the copied simulation reproduces s09 exactly (0 difference).
- **Main rooms, central τ** (reference C2 + safeguard: 2.70 % saving, 773 extra cold hours):
  - logistic history-only + safeguard: 2.15 %, 991 h;
  - logistic + closure feature + safeguard, threshold 0.3: 1.57 %, 707 h. This has the fewest cold hours, but it misses most of the Christmas saving;
  - **post-hoc** LR + closure rule + safeguard, threshold 0.3: **2.61 %, 762 h**, about a tie with the reference.
- **Why there is no big win:** the safeguard already stops most wrong setbacks on the day. The remaining cold hours are mostly **late warm-ups** (550–635 h for every planner), which come from the arrival estimate, not from the heat / setback choice.
- **Next idea:** better arrival prediction helps every planner, including the LLM. The logistic model's main value is its honest confidence.

## 14. s10: the full LLM runs started
- **What:** each of the 3 small LLMs plans every room for every week of the test winter. That's 79 rooms × 23 weeks = 1,817 answers per model.
- **How:**
  - the same prompt as the s10a test (history per weekday, closed-day record, coming week's calendar);
  - the model answers in JSON: heat with an arrival hour, or setback;
  - it runs on the laptop CPU, about 14 s per answer, about 7 h per model;
  - every answer is saved at once, so a stopped run continues where it stopped;
  - a bad answer falls back to the rule plan and is counted.
- **So far:** Qwen2.5 has given about 25 valid answers out of 25.

## 15. s13: time-series planners written (not run yet)
- **What:** ready-made forecasting models (Chronos-2, Chronos-2-small, TimesFM 2.5) predict each room's hour-by-hour occupancy for the next week, from the 8 weeks before. They aren't trained on our data.
- **Why:** they also give an **arrival hour**, which s12b showed is the main remaining comfort problem (late warm-ups).
- **Chronos versions with and without the closure blocks** as an extra input. They get the same calendar information as the rule, nothing more.
- **Unknown hours stay unknown.** Only TimesFM can't read gaps, so for TimesFM alone the gaps are bridged with a straight line just before the call. That is never saved.
- **Rules fixed in advance:**
  - a day is "used" if some hour from 05 to 23 likely has a 15-min stay;
  - heat at a 50 % chance (or 30 % for the comfort-first version);
  - arrival = the first hour with at least a 30 % chance.
- **Also measured:** CPU time per week for each model, to estimate whether it fits on the Pi.

## 16. Overnight chain
- **One script (`run_overnight.py`)** waits for Qwen2.5 to finish, then runs Qwen3, Bonsai, the LLM summary and s13. It logs to `analysis/sim/out/overnight_log.txt`.
- **Written in Python** because Windows blocks PowerShell scripts here. We didn't change that setting.
- **Expected end:** around the afternoon of 2026-11-25. Keep the laptop plugged in with the lid open.
- **Next:** check the results, then simulate the LLM and time-series plans hour by hour (saving and comfort against C2 + safeguard: 2.70 %, 773 h).

## 17. Time-series models moved first (evening)
- **Your request:** run the time-series models before the LLMs.
- **The pause:**
  - the waiting chain was stopped first, so it couldn't restart Qwen2.5 by itself;
  - then Qwen2.5 was stopped at 645 of 1,817 answers;
  - all 645 saved answers were checked: complete, valid, no duplicates. Only the one answer in progress was lost, and it will be redone.
- **New chain (started 19:22):** s13 first, then Qwen2.5 (continues from 646), Qwen3, Bonsai and the LLM summary.
- **First speed:** Chronos-2 forecasts all 79 rooms for a whole week in about 6 s on the laptop CPU.

## 18. s13 v2, the simulations and the plan for tomorrow
- **s13 v2 written and running:**
  - the models now see about 49 weeks of history instead of 8;
  - their day probabilities are corrected with a small calibration learned only from earlier weeks;
  - a hybrid (the C2 rule decides heat/setback, the time-series model gives the arrival hour) was added before seeing any results;
  - TimesFM is dropped unless it improves (a rule fixed in advance).
- **The LLM run was paused again** at 780 of 1,817 answers (all checked) so s13 v2 runs first. It should take about 2.5–3 h.
- **Written for the hourly results:**
  - one shared simulation script, copied from s12b, used for both the time-series plans (s13b) and the LLM plans (s10b);
  - one comparison table of all planners against C2 + safeguard (s15). It was tested on the existing results and matches them.
- **A second script runs these automatically:** s13b and the comparison after s13 v2 tonight, then the LLM simulation and the final comparison after the LLMs finish (around tomorrow evening).
- **Overfitting:** the models aren't trained on our data and all fitting uses earlier weeks only. The remaining risk is ours: v2 was designed after seeing v1, and picking the best of many variants flatters the winner. So v2 is labelled a revision, and v1 is reported next to it.

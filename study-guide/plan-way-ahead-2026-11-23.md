# Plan for the rest of the week (written 2026-11-23)

Week goal: clean the data → system design → initial results → a simulation that shows our buildings can save heating energy. Order devices only if they are truly needed.

## How this plan connects to the 20 Nov plan
- The 20 Nov plan ([architecture-and-baseline-plan.md](architecture-and-baseline-plan.md)) targets a 30 % energy cut in the **sensing pipeline** (Thingy, radio, Pi, LLM).
- This week's work is about saving **building heating energy**.
- The system design keeps both, as two balances:
  - **Benefit:** heating energy saved. The saving % comes from s09–s11 and is converted to kWh by e01.
  - **Cost:** the system's own energy (sensors, radio, Pi, LLM), worked out with the 20 Nov method.
- Net saving and payback = benefit − cost. The 20 Nov plan stays as it is; the new design document extends it.

## Phase A: finish the simulation (it provides the numbers)
1. **s09:** rule planner + oracle, saving % and comfort cost. This is the reference every LLM must beat. **Done 2026-11-24:** C2_rule 2.97 %, with the presence safeguard 2.59 % and half the extra cold hours. The reference is now C2_safeguard.
2. **s10a:** check the prompt format with the 3 models on 6 room-weeks.
3. **s10:** full LLM run over all rooms and weeks, logging time and tokens.
4. **s11:** compare all results across the τ band. Also runs the safeguard variants (off / all-day / no-night / hold) at central τ and 16 °C, with all-day fixed in advance as the main reference. Pick the model in the agreed order: reliability → plan quality → energy → fit on the target path → payback.
5. **e01:** convert the saving % to kWh with the building heat meters, then compute the payback.

## Phase B: the system design document (new file)
1. **Requirements:** heating saving, comfort limits, payback rule, no extra hardware, compatible with the Thingy:53 and the Pi.
2. **Architecture:** an updated diagram with four layers:
   - node: the Thingy;
   - gateway: the Pi, running the daily controller;
   - weekly planner: the LLM, with the rule planner as fallback;
   - heating control.
3. **Decision logic:**
   - weekly plan: heat or setback per day, plus the arrival hour;
   - daily controller: 16 °C floor and the warm-up lead time from `plant.py`;
   - safeguard: if someone turns up on a setback day, recovery starts straight away.
4. **Interfaces:**
   - the JSON plan (fixed schema, under 2,048 tokens);
   - the plan table sent to the Thingy (about 20 bytes);
   - the Thingy → Pi messages;
   - the Pi → heating link.
5. **How the plan reaches the heating, and the device decision.** Options:
   - (a) a schedule sent to CFM's building management system;
   - (b) advice only (a weekly report that CFM acts on);
   - (c) devices in the room, such as smart radiator valves.

   A device list is made **only if** (a) and (b) are not workable.
6. **Data flow and send rules:** what stays on the Thingy, on the Pi, and what goes to CFM. This reuses the b01–b03 baseline work.
7. **Energy budget and payback:** each component's cost against the e01 saving.
8. **Failures and fallbacks:** invalid LLM answer, network down, sensor outage, comfort complaint.
9. **Deployment and C/C++ port:** which functions get ported, llama.cpp on the Pi CPU vs Hailo, and the update rhythm.
10. **Validation path:** simulation → replay on the real Pi → a pilot room. Includes the questions for CFM (schedules, room map, write access).

Sections 1–6, 8 and 9 do not depend on the results and can be drafted while s10 runs. Sections 7 and 10 are filled in after s11 and e01.

## Phase C: Friday write-up
Results, design, the device decision, and the limits.

## Suggested order and timing
| When | Steps |
|---|---|
| Mon–Tue | s09 → s10a → design document skeleton → s10 (long run) |
| Wed | s11, e01, design numbers, device decision |
| Thu | finish the design document, review together |
| Fri | write-up |

Every step follows the same rule: explain → approve → run.

## Open point
Can we send schedules to CFM's building management system, or only give advice? The answer decides section 5 of the design. Until it is known, all three options are described.

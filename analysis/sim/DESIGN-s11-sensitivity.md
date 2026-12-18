# Design: s11, how robust are the savings? (2026-11-26)

**Status:** design and script written, not run. Part of this week's goal: initial results showing that the buildings can save energy.

**Decided by the user (2026-11-26):**
- planners: the **current rule** (C2 with safeguard) and the **new method** (C2 days + rule arrival A_rule_90 + vacancy timeout VT10);
- floor variants in **all three τ cases**;
- each safeguard variant applies to **both** the day plan and the timeout's evening setback.

Fixed earlier (2026-11-24, before any result): the safeguard variants run at central τ and a 16 °C floor. **All-day is the main reference.**

## 1. Floor variants (minimum setback temperature)
- 15 °C, 16 °C (main) and 17 °C, with the all-day safeguard, both planners, three τ cases.
- Only the plant's floor changes: free cooling stops at the floor, and the warm-up lead is computed from a temperature that can't fall below it. The comfort threshold (comfort − 0.5 °C) and everything else stay unchanged.

## 2. Safeguard variants (central τ, 16 °C)
| variant | what a 15-min stay in a planned-empty hour does |
|---|---|
| off | nothing: plan only (no re-heat after a return) |
| **all-day** (main) | ends the setback for the rest of that local day; warm-up starts in that hour |
| no-night | as all-day, but stays before 05:00 local do not trigger (the s05b arrival rule) |
| hold | heats that hour and the next 2 hours; the setback then resumes (a stay inside the held hours extends it). Warm-up starts at the first held hour. A resumed setback shorter than 2 h is not used (as every window) |

- For the new method the variant is used twice, in the same order as s19b: first on the day plan's empty hours, then on the timeout hours added after it.

## 3. Checks before anything is written
- **G1:** the 16 °C rows reproduce s19b exactly (gap and cold hours per room and τ case):
  - all-day = `C2_safeguard` and `C2+A_rule_90+VT10_sg`;
  - off = `C2_rule` and `C2+A_rule_90+VT10`.
- Otherwise the run stops and writes nothing.

## 4. Scores and outputs
- Saving % and extra cold occupied hours, as s09 to s19b. Groups: main 72 unflagged rooms, plus flagged rooms apart.
- `out/s11/s11_room_results.csv`, `out/s11/s11_summary.csv`.
- Main table: per variant, the saving and cold hours of both planners, and the new method's difference from the current rule.

## 5. How the result is read
- The question is not which variant is best. It is whether **the saving and the new method's advantage survive** reasonable changes to the floor and the safeguard.
- A larger floor gap (15 °C) saves more but warms up longer; 17 °C saves less and is safer.

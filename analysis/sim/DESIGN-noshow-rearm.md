# Design: no-show timeout + re-armed safeguard (s20), draft 2026-11-30

**Status:** `s20a` (2024-25 tuning) and `s20b` (2025-26 exploratory simulation) completed on 2026-11-30. All guards passed with 0 differences. `s20b` is explicitly labelled **post-hoc / exploratory** (needs winter 2026-27 for clean confirmation).

---

## 1. Why (from the current statistics)
In the current best method (`C2 + A_rule_90 + VT10_sg`, 72 main rooms, central τ, 16 °C floor: **2.92 %** saving, **481** extra cold hours vs. **3.99 %** full oracle bound), two obvious daytime/safeguard leaks remain:

1. **Heated unused days ("no-shows"):** `VT10` only fires *after* a 15-min stay has already happened that day and `h + 1 ≥ 17:00`. Whenever `C2` predicts `heat` for a day and nobody shows up (~500 room-days in 2025-26), `VT10` **never fires** — the room stays heated from morning warm-up until midnight.
2. **All-day safeguard cancellation:** On a planned setback day (weekend, closure, or unused weekday) — or after a timeout — one brief 15-min visit (e.g. 20 min at 10:00) cancels the setback for the **entire rest of the day** under `all-day` safeguard. In `s11`, `hold` (heat for stay + 2 h, then resume) already improved saving from **2.92 % → 2.98 %** for only +14 cold hours, without any tuning on 2024-25.

Both fixes obey the v3 design principles: **observe before predicting**, **no look-ahead**, **fail-safe**, and **a few comparisons per room per hour** (CPU-only Pi / Thingy portable).

---

## 2. Two candidate rules

### Part A — No-show timeout (`NS`), on planned `heat` days only
At the end of local hour `h` on a planned `heat` day (with planned arrival hour `arr_h = floor(A_rule_90)`):

- **Fires** (setting hours `h + 1 .. 23` to setback) if ALL hold:
  1. **No 15-min stay yet today** at or after 05:00 local (`occ_15min` false in every hour `05:00 .. h`);
  2. **Past the cutoff:** `h + 1 ≥ cutoff_h`;
  3. **Known empty right before firing:** the last `k_ns` hours (`h − k_ns + 1 .. h`) are all **known** (`occ_any` not missing) and have **no occupied 5-min slot at all** (`occ_any` false). An unknown hour resets the count, so a silent sensor never fires a false no-show.
- **If someone arrives after `NS` fires:** counted as a **late arrival (false alarm)**; the presence safeguard starts warming immediately.
- **Two cutoff families tested on 2024-25:**
  - **Fixed clock cutoff:** `cutoff_h = max(H_ns, arr_h + 1)` with `H_ns ∈ {11, 12, 13, 14, 15, 16, 17, 18}` (never fires before the room's planned arrival; `17, 18` added on 2026-11-30 after the first 2024-25 run showed `16` reached 13.1 % late arrivals).
  - **Relative cutoff (after planned arrival):** `cutoff_h = arr_h + M` with `M ∈ {2, 3, 4, 5, 6}` hours (naturally respects afternoon-only rooms).
  - Crossed with `k_ns ∈ {1, 2}` consecutive known-empty hours ending at `h`.

### Part B — Re-armed safeguard (`SG_rearm`), after a presence-safeguard trigger
When a planned **setback day** (weekend, closure, or unused weekday) has a 15-min stay and the safeguard turns heating back on:

- **Baseline (`all-day`):** stays heated until midnight (current system).
- **`rearm_VT` (zero extra parameters):** once the safeguard has triggered, watch the room with the **exact same `VT10` rule** (`h + 1 ≥ 17:00`, `k = 1` known-empty hour → set back until midnight).
- **`rearm_any` (`k_sg ∈ {1, 2, 3}`):** because the day was already planned as a setback day, resume setback at **any** hour once the last `k_sg` consecutive hours are known and completely empty (`occ_any == False`). *(Clean, `occ_any`-based counterpart to `s11`'s `hold`.)*
- If someone comes back *again* after re-setback, the safeguard re-heats again (and that day is counted as a **second return**).

---

## 3. Step `s20a`: 2024-25 headroom & tuning (data-only, zero test leakage)

- **Data:** `analysis/sim/out/s19/s19a_hourly_occupancy.parquet` (already verified against `s18a`), `analysis/sim/out/s05d_room_day_history.csv`, and `data/external/ut_calendar/ut_academic_calendar_2024_2026.csv`.
- **Rebuilt causal `C2` + `A_rule_90` plans for 2024-25 (`2024-10-01 .. 2025-03-31`):**
  - Every Monday uses strictly prior days (last 8 same weekdays, ≥ 3 known; new rooms without 3 known same weekdays default to `heat`, matching `system-design-technical.md` §8).
  - **Guard G1 (plan integrity):** run the exact same `C2` and `A_rule_90` builder on 2025-26 *only* to verify exact agreement with `s06_day_predictions.csv` (on all days where `≥ 3` rolling weeks exist) and `s18_test_predictions.csv` (`A_rule_90`); **no 2025-26 occupancy outcomes are scored in `s20a`**.
- **Room group for selection:** **confirmed rooms (53)**, identical to `s19a` (D3). Unconfirmed, flagged, and no-light-check rooms reported for information only.
- **Stability rule (matching `s19a`):** a candidate setting qualifies for a false-alarm / return-rate target only if it meets the target on the **whole 2024-25 season** (`2024-10-01 .. 2025-03-31`) **AND in both halves** (`H1 = Oct–Dec 2024`, `H2 = Jan–Mar 2025`).

### Metrics & selection rules (fixed before running `s20a`)
1. **No-show (`NS`):**
   - *Scale / oracle headroom:* number and share of C2-planned heat days that turned out unused, and mean wasted hours (`24 − arr_h`) per heat day.
   - *Per `(family, param, k_ns)`:* `fired_pct` (of heat days), `unused_caught_pct` (of truly unused heat days), `late_arrival_rate_pct` (false alarms among fired days with known remainder), and `hours_set_back_per_heat_day`.
   - *Choices:* **`NS10`** (≤ 10 % false-alarm rate in whole season, H1, and H2, maximizing `hours_set_back_per_heat_day`) and **`NS05`** (≤ 5 %, conservative). Ties: larger `k_ns`, then later cutoff.
2. **Re-armed safeguard (`SG_rearm`):**
   - *Scale / oracle headroom:* number of C2-planned setback days with a 15-min stay, and mean empty hours remaining after the last stay (`23 − last_stay_h`).
   - *Per variant (`all-day`, `rearm_VT`, `rearm_any` `k_sg = 1, 2, 3`):* `re_fired_pct`, `second_return_rate_pct` (in whole season, H1, H2), and `hours_recovered_per_triggered_day` (plus fleet-wide hours recovered per season-day so its size can be compared directly against `VT10` and `NS`).
   - *Choice:* **`SG10`** (≤ 10 % second-return rate in whole season, H1, and H2, maximizing `hours_recovered_per_triggered_day`) and **`SG05`** (≤ 5 %).

### Outputs (`analysis/sim/out/s20/`)
- `s20a_noshow_grid.csv`, `s20a_noshow_choice.csv`
- `s20a_rearm_grid.csv`, `s20a_rearm_choice.csv`

---

## 4. Step `s20b` (post-hoc / exploratory hourly simulation on 2025-26)
Completed on 2026-11-30 (`s20b_simulate_noshow_rearm.py`, Guard G1 exact vs. `s19b_room_results.csv`: 510 rows, max `|gap_s1|` diff `0.00e+00`, max cold-hour diff `0`).

### Summary of `s20a` (2024-25, confirmed 53 rooms, Guard G1 exact vs. `s06` & `s18`)
- **No-show (`NS`):** 320 of 3,053 `C2` heat days (10.5 %) were unused (15.5 h wasted per unused day).
  - `NS10` winner (`≤ 10 %` in whole season, H1 and H2): **`fixed = 17:00, k = 2`** → 7.3 % late arrivals (0.0 % H1 / 9.2 % H2), catches 99.4 % of unused days, **2,139 h** recovered.
  - `NS05` winner (`≤ 5 %` in all): **`fixed = 18:00, k = 1`** → 3.6 % late arrivals (0.0 % H1 / 4.7 % H2), **1,893 h** recovered.
  - Unified `fixed = 17:00, k = 1`: 9.9 % overall (2.7 % H1 / 11.8 % H2 — slightly over 10 % in H2), ~2,200 h.
- **Re-armed safeguard (`SG_rearm`):** 92 of 901 `C2` setback days triggered the safeguard (7.73 h empty after departure).
  - `SG10` & `SG05` winner: **`rearm_VT` (`17:00, k = 1`)** → **2.2 %** second returns (0.0 % H1 / 2.7 % H2), **484 h** recovered (5.26 h / triggered day), zero extra parameters.

### Summary of `s20b` (2025-26, 72 main unflagged rooms, 16 °C floor, central τ — **post-hoc / exploratory**)

| Planner | Saving % (opt / central / pess) | Extra cold h | Δ saving vs. `VT10` | Δ cold h vs. `VT10` |
|---|---:|---:|---:|---:|
| `C2_safeguard` (reference) | 3.08 / **2.70** / 2.06 | 773 | −0.22 pp | +292 |
| `C2+A_rule_90+VT10_sg` (s19b main) | 3.35 / **2.92** / 2.25 | 481 | 0.00 pp | 0 |
| `C2+A_rule_90+VT10+NS10_sg` | 3.46 / **3.02** / 2.34 | 485 | +0.09 pp | +4 |
| `C2+A_rule_90+VT10+rearm_VT_sg` | 3.41 / **2.96** / 2.29 | 490 | +0.04 pp | +9 |
| `C2+A_rule_90+VT10+NS10+rearm_VT_sg` | 3.51 / **3.06** / 2.38 | 494 | +0.14 pp | +13 |
| **`C2+A_rule_90+VT10_unified_sg`** | 3.52 / **3.06** / 2.38 | **494** | **+0.14 pp** | **+13** |

- Outputs: `out/s20/s20b_room_results.csv`, `out/s20/s20b_summary_split.csv`.
- **Conclusion:** Removing the two extra guards from `VT10` (requiring a prior stay and excluding triggered setback days) yields **one simpler rule (`VT10_unified`)** that matches the two-part `NS10 + rearm_VT` gain (**+0.14 pp**, **3.06 %** central, only **+13** extra cold hours). Because winter 2025-26 had already been inspected in `s09`–`s19b`, this stays **post-hoc / exploratory** until confirmed on winter 2026-27 (or a real room pilot).

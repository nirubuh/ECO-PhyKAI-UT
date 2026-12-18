# Simulation groundwork (`analysis/sim/`)

These scripts measure how the rooms and buildings behave thermally, so a setback / optimal-start simulation can be built on measured numbers. They are **read-only**: they only read `data/`, and they write CSVs to `analysis/sim/out/`. The one exception is s01, which also writes `data/derived/room_thermal_params.parquet` (documented in `data/derived/README.md`). **This README is updated every time a step is run.**

## Current status (2026-11-26)
- **Findings of the planner comparison** (baseline, LLM, time series, logistic regression, arrival / departure models, custom planner): see **[FINDINGS-model-comparison.md](FINDINGS-model-comparison.md)**. This README keeps the method, checks and outputs of every step.
- **Best planner:** the s19 custom planner, `C2+A_rule_90+VT10_sg`: C2 days, rule arrival, vacancy timeout of 1 h from 17:00, safeguard. It gives 2.92 % saving and 481 extra cold hours, against the reference C2_safeguard's 2.70 % and 773 h (72 main rooms, central τ, test season 2025-26).
  - The adaptive variant `VT10adw` (post-hoc) gives 2.89 % / 462 h and keeps returns under target.
- **Designs:** `DESIGN-arrival-departure.md` (s18), `DESIGN-vacancy-timeout.md` (s19), `DESIGN-e01-energy.md`, `DESIGN-s11-sensitivity.md`.
- **System design v3 (2026-11-26):** `study-guide/system-design.md` (short) and `study-guide/system-design-technical.md` (full spec): rule-based planner on the Pi 5 CPU, no Hailo, LLM optional helper only.
- **Not done yet:**
  - s11 (floor and safeguard variants): done 2026-11-26; the new method stays ahead in every variant with a safeguard;
  - e01 (kWh and payback): done 2026-11-26 (v2): new method 131 MWh saved (range 101–150, up to 186 on all heat), Pi payback under a day;
  - the write-up (system design done 2026-11-26);
  - a clean test of the adaptive fix on a new season.

## Conventions used by every script

**Column-name map** (agreed 2026-11-23, to avoid confusion):

| Name in the scripts | Source | Meaning |
|---|---|---|
| `temp_in_c` | `sensor_hourly.temp_last` (only where `n_temp` > 0) | Last indoor reading in the hour ≈ **end** of the hour |
| `temp_out_c` | `knmi_290_hourly.temp_out_c` | Outdoor temperature observed at the **end** of the KNMI hour |
| `solar_wm2` | `knmi_290_hourly.solar_wm2` | Mean solar radiation over the hour |
| `hour_utc` | `sensor_hourly.hour_utc` = `occupancy_hourly.hour_utc` = `knmi_290_hourly.hour_start_utc` | Join key: **start** of the hour, UTC |
| `is_empty` | `occupancy_hourly.any_occupied` = FALSE **and** `n_slots_known` = 12 | Hour fully known and nobody there |
| `is_occupied` | `occupancy_hourly.any_occupied` = TRUE | Somebody there at least once in the hour |
| heating season | local months Oct–Mar | |
| day type | `local_weekday` 6–7 = weekend, else weekday | |
| Christmas breaks | 2024-12-21..2025-01-05 (train), 2025-12-20..2026-01-04 (test), Amsterdam dates | |

- DuckDB always runs with `SET TimeZone='UTC'`. Local columns are used only to describe the data or define the heating season, day type and Christmas.
- Only Elsys and RN2483 sensors are used; they report temperature.
- **One sensor = one room** (assumption). The data has no room or building; see `data/derived/sensor_map.csv` (placeholder). New scripts group by its `room_id`, so the real map can be dropped in later.
- Train = before 2025-09-01 Amsterdam, test = from then on. Train is what a controller may know in advance; test is the "real world" the simulation is judged on.
- `bias_c` = mean(predicted − measured). A negative bias means the model is too cold, which would **overstate** setback savings.

## Files and status

| Step | Script | Outputs (`analysis/sim/out/` unless stated) | Rows | Run on |
|---|---|---|---|---|
| s01 | `s01_thermal_fit.py` | `data/derived/room_thermal_params.parquet` | 180 | 2026-11-23 |
| | | `s01_freerun_eval.csv` | 2,196 | |
| | | `s01_summary.csv` | 54 | |
| s02 | `s02_free_cooling_and_models.py` | `s02_christmas_rooms.csv` | 109 | 2026-11-23 |
| | | `s02_decay_stretches.csv` | 6,096 | |
| | | `s02_room_models.csv` | 90 | |
| | | `s02_freerun_eval.csv` | 3,348 | |
| | | `s02_summary.csv` | 60 | |
| s03 | `s03_christmas_building_heat.py` | `s03_building_christmas.csv` | 96 | 2026-11-23 |
| s04 | `s04_warmup_recovery.py` | `s04_recoveries.csv` | 6,220 | 2026-11-23 |
| | | `s04_room_warmup.csv` | 179 | |
| s05 | `s05_heating_start_vs_arrival.py` | `s05_room_days.csv` | 20,243 | 2026-11-23 |
| | | `s05_room_summary.csv` | 336 | |
| s05b | `s05b_early_visits.py` | `s05b_first_visits.csv` | 15,163 | 2026-11-23 |
| | | `s05b_room_blips.csv` | 168 | |
| | | `s05b_group_summary.csv` | 29 | |
| s06 | `s06_unused_day_predictability.py` | `s06_day_predictions.csv` | 11,415 | 2026-11-23 |
| | | `s06_room_scores.csv` | 632 | |
| | | `s06_summary.csv` | 24 | |
| | | `s06_run_recall.csv` | 96 | |
| | | `s06_period_recall.csv` | 96 | |
| s06b | `s06b_closure_occupancy.py` | `s06b_room_closures.csv` | 109 | 2026-11-23 |
| | | `s06b_llm_context.json` | 41 kB | |
| s07 | `s07_tau_bounds.py` | `s07_room_tau.csv` | 85 | 2026-11-23 |
| s07b | `s07b_tau_long_stretch_check.py` | `s07b_long_stretches.csv` | 264 | 2026-11-23 |
| | | `s07b_room_tau_check.csv` | 85 | |
| s08 | `s08_plant_and_s0.py` (+ `plant.py`) | `s08_room_params.csv` | 85 | 2026-11-23 |
| | | `s08_s0_hourly.parquet` | 316,285 | |
| | | `s08_plant_check.csv` | 48 | |
| s09 | `s09_rule_planner.py` (+ `plant.py`) | `s09_room_results.csv` | 1,275 | 2026-11-24 (v2 + safeguard) |
| | | `s09_summary.csv` | 45 | |
| | | `s09_edge_report.csv` | 15 | |
| | | `s09_hourly_central.parquet` | 1,581,425 | |
| s09b | `s09b_late_recovery_check.py` | `s09b_late_hours.csv` | 2,079 | 2026-11-24 (final v2 output) |
| s05c | `s05c_always_occupied_profile.py` | `s05c_room_occupancy_profile.csv` | 90 | 2026-11-24 |
| s05d | `s05d_room_day_history.py` | `s05d_room_day_history.csv` | 37,377 | 2026-11-24 (option A, full-year history) |
| s12b | `s12b_simulate_logistic.py` (+ `plant.py`) | `s12/s12b_room_results.csv`, `s12/s12b_summary_split.csv` | 3,825 / 45 | 2026-11-24 |
| s12 | `s12_logistic_planner.py` | `s12/s12_day_predictions.csv` (+ `s12_coefficients.csv`, `s12_calibration.csv`, `s12_summary.csv`) | 11,415 | 2026-11-24 |
| s10 | `s10_llm_planner.py` (+ `llm_planner.py`, `llm_inputs.py`) | `s10/answers_<model>.jsonl`, `s10/plans_<model>.csv`, `s10/s10_day_predictions.csv`, `s10/s10_summary.csv` | 1,817 calls per model | 2026-11-24 → 2026-11-25 16:52 (all 3 models done, all calls valid) |
| s13 | `s13_timeseries_planner.py` | `s13/s13_day_predictions.csv`, `s13_summary.csv`, `s13_calibration.csv`, `s13_timing.csv` | | 2026-11-24 19:22–19:40 |
| overnight | `run_overnight.py` v3 (s13 v2 → s10 Qwen2.5 resume → Qwen3 → Bonsai → s10 `--summary`) | `out/overnight_log.txt` | | v1 17:16 (stopped), v2 19:22 (stopped), v3 started 2026-11-24 20:08 |
| s13 v2 | `s13v2_timeseries_planner.py` | `s13v2/s13v2_day_predictions.csv`, `s13v2_summary.csv`, `s13v2_calibration.csv`, `s13v2_platt.csv`, `s13v2_timing.csv`, cache `forecast_<v>.csv` / `timing_<v>.csv` | | 2026-11-24 20:08–23:06 |
| s13b / s10b | `simulate_plans.py --source s13v2` / `--source s10` | `s13v2/s13b_room_results.csv`, `s13b_summary_split.csv` / `s10/s10b_*` | | s13b 2026-11-24 23:07; s10b 2026-11-25 16:53 (both guards passed) |
| s15 | `s15_compare_planners.py` | `s15_planner_comparison.csv` | | last run 2026-11-26 (s09c, s12b, s13b, s10b, s16, s17, s18b, s19b) |
| follow-ups | `run_followups.py` (waits for s13 v2 → s13b → s15; waits for the overnight chain → s10b → s15) | `out/followups_log.txt` | | 2026-11-24 20:15; s13b + s15 done 23:07; stopped 2026-11-25 09:39 (Claude app restart) |
| option A | `run_option_a.ps1` (copies, then s05d → s06 → s09 → s09c → s10 `--check`) | old outputs in `out/s06_v1_season_history/`, `out/s09_v2_season_history/` | | 2026-11-24 |
| s09c | `s09c_flagged_rooms_split.py` | `room_flags.csv` | 90 | 2026-11-24 |
| | | `s09c_summary_split.csv` | 45 | |
| rest chain | `run_rest.py` (Bonsai resume → s10 summary → s10b → s16 → s15; user's own PowerShell window) | `out/rest_log.txt` | | 2026-11-25 10:12–16:53 |
| (unused) | `run_after_llm.py` (waiter for s16; started s16 too early, stopped, nothing written) | `out/after_llm_log.txt` | | 2026-11-25 10:06 |
| s16 | `s16_c2_arrival_shift.py` | `s16/s16_room_results.csv`, `s16/s16_summary_split.csv` | | 2026-11-25 16:53 |
| s17 | `s17_departure_oracle.py` | `s17/s17_room_results.csv`, `s17/s17_summary_split.csv` | | 2026-11-25 |
| s18 design | `DESIGN-arrival-departure.md` | | | 2026-11-25 (D1, D2, D3 decided) |
| s18a | `s18a_departure_history.py` | `s18/s18a_departure_history.csv` | 49,385 | 2026-11-25 (G1, G2 passed) |
| s18a check | `s18a_check_late_stays.py` (read-only, train only) | `s18/s18a_check_late_stays.csv` | 16,176 | 2026-11-25 |
| s18a light check | `s18a_check_light.py` (read-only, train heating months) | `s18/s18a_check_light_rooms.csv` | rooms | 2026-11-25 |
| s18 | `s18_arrival_departure_models.py` (v2: rule fallback + common days; v1 in `out/s18/v1_rule_no_fallback/`) | `s18/s18_validation.csv`, `s18_choice.csv`, `s18_test_predictions.csv`, `s18_coefficients.csv` | | 2026-11-25 (G1, G2 passed) |
| s18b | `s18b_simulate_models.py` (copied plant from `simulate_plans.py`) | `s18/s18b_room_results.csv`, `s18/s18b_summary_split.csv` | 11,415 test room-days | 2026-11-25 (s09 CHECK passed) |
| s19 design | `DESIGN-vacancy-timeout.md` (custom "predict + observe" planner) | | | 2026-11-25 (design only; parts, tuning, arrival decided) |
| findings | `FINDINGS-model-comparison.md` (findings only: all planner families compared, plus the e01 energy figures) | | | 2026-11-26 (energy section added after e01 v2; backup `out/FINDINGS-model-comparison_backup_2026-11-26_pre-kwh.md`) |
| s19a | `s19a_vacancy_timeout_tuning.py` | `s19/s19a_hourly_occupancy.parquet`, `s19/s19a_grid.csv`, `s19/s19a_choice.csv`, `s19/s19a_room_spread.csv` | | 2026-11-26 (G1 passed; VT10 k 1 / H0 17, VT05 k 2 / H0 16) |
| s19b | `s19b_simulate_timeout.py` (s09 functions copied from s18b, identical by diff) | `s19/s19b_room_results.csv`, `s19b_summary_split.csv`, `s19b_timeout_days.csv`, `s19b_adaptive_k_changes.csv` | | 2026-11-26 v1 (G1, G2 passed); v2 with the post-hoc adaptive row (G1, G2, G3 passed) |
| s19 rule | `timeout_rule.py` (timeout + adaptive rules, shared by s19b and s19c) | | | 2026-11-26 |
| s19c | `s19c_adaptive_check.py` (2024-25 replay of the adaptive rules, no simulation) | `s19/s19c_adaptive_check.csv`, `s19c_k_changes.csv` | | 2026-11-26 (G1 passed) |
| (backup) | `out/s19/v1_adaptive_share/` (s19b v1 script + outputs before the fix) | | | 2026-11-26 |
| s11 design | `DESIGN-s11-sensitivity.md` (floor 15 / 16 / 17 °C and safeguard variants, current rule vs new method) | | | 2026-11-26 (design; user decisions) |
| s11 | `s11_sensitivity.py` (plant code from s19b, floor as a parameter; diff checked) | `s11/s11_room_results.csv`, `s11/s11_summary.csv` | | 2026-11-26 (run; G1 passed) |
| e01 design | `DESIGN-e01-energy.md` (saving % → kWh with the building heat meters, energy payback) | | | 2026-11-26 (design; user decisions) |
| e01 | `e01_energy_kwh.py` | `e01/e01_signature.csv`, `e01/e01_building_kwh.csv`, `e01/e01_payback.csv` | | 2026-11-26 v2 run (change-point split; no flags except Zilverling R² 0.41); v1 in `out/e01/v1_linear_split/` |
| s10a | `s10a_prompt_test.py` (+ `llm_planner.py`, `s10a_single_call_check.py`) | `s10a_prompt_test.csv` | 168 | 2026-11-24 (run 2; run 1 in `out/s10a_run1/`) |
| | | `s10a_answers.jsonl` | 18 calls | |

---

## s01: 1R1C thermal fit per room (two variants)

**Question:** how fast does an empty room cool towards outdoors (time constant τ)?

**Method:** `ΔT = −k·(T_in − T_out) + heat terms`, τ = −1/ln(1 − k), fitted by least squares per sensor on empty hour pairs. Variant A uses dark pairs and one constant gain. Variant B uses all empty pairs, with a night gain, a day gain and a solar term.
- The variant is chosen on the last 30 % of the train pairs, after fitting on the first 70 %.
- Final parameters are fitted on all train pairs and reported once on test.
- Free-run test: from the start of each empty stretch, the model runs alone for 1, 3, 6, 12 and 24 h and is compared with "temperature stays the same" (persistence).
- τ stability: τ is refitted on the test months alone and compared.
- Usable fit: ≥ 100 pairs, 0 < k < 1, τ between 5 and 500 h. τ outside 10–200 h is flagged but not excluded.

**Outputs**
- `s01_freerun_eval.csv`: sensor, family, model, period, light_set (`dark` / `with_day`), horizon_h, n_stretches, rmse_c, bias_c.
- `s01_summary.csv`: per model × period × light_set × horizon: rooms, stretches, median_rmse_c, median_bias_c, and head-to-head counts (rooms_A_and_B, rooms_B_better_than_A, rooms_A/B_better_than_persistence).

**Results:**
- Usable fits for only 38 (A) and 33 (B) of 90 rooms.
- Median R² is 0.01 (A) and 0.05 (B).
- τ refitted on test differs from train by a median factor of 1.4–1.9.
- At 24 h with daylight, persistence beats both variants, and both are too cold (bias −1.7 / −1.2 °C).
- **Not used by the simulation.**

## s02: free cooling and simple physics models

**Question:** why does s01 fail, and which simple model describes the rooms?

**Two explanations tested:**
1. The heating keeps empty rooms warm, so they never cool freely.
2. Hour-to-hour changes (about 0.1 °C) are the size of the sensors' rounding, so the hourly fits mostly fit noise.

**Part 1, Christmas check:** per sensor and break, how empty the room was and how its indoor temperature moved compared with outdoors.

**Part 2, decay stretches** (a classic cool-down test):
- Candidate stretch: ≥ 12 consecutive empty hours in the heating season that start ≥ 3 °C above outdoors.
- One τ is fitted per stretch on the **whole curve**, from 300 log-spaced values between 2 and 5,000 h.
- `free_cooling` = drop ≥ 0.5 °C, ≥ 60 % of changing steps fall, τ not at the edge of the grid, curve RMSE ≤ 0.3 °C.

**Part 3, models** (free-run on empty stretches in the test heating season, 1–48 h):
- persistence (baseline);
- M1 = s01 variant A;
- M2: thermostat, `T + a(S − T)`, where S = the room's median train empty-hour temperature per day type × local hour;
- M3: M2 plus envelope loss, `T + a(S − T) − k(T − T_out)`;
- M6: free cooling with the room's median decay τ.

**Outputs**
- `s02_christmas_rooms.csv`: sensor, family, break, hours_with_temp, empty_share, temp_in_start/min/end/mean_c, temp_out_mean_c, gap_mean_c, falling_share_of_changes.
- `s02_decay_stretches.csv`: sensor, family, split, start_utc, break, hours, temp_in_start/end_c, drop_c, start_gap_c, falling_share_of_changes, tau_h, curve_rmse_c, tau_at_grid_edge, free_cooling.
- `s02_room_models.csv`: sensor, family, n_decay_free_train/test, tau_decay_train/test_h, n_pairs_train_heating, m2_a, m3_a, m3_k, m1_available.
- `s02_freerun_eval.csv`: sensor, family, model, subset, horizon_h, n_stretches, rmse_c, bias_c.
- `s02_summary.csv`: model, subset, horizon_h, rooms, stretches, median_rmse_c, median_bias_c, rooms_better_than_persistence.

**Results:**
- At Christmas the rooms were 90–99 % empty. They started at about 19.4–20 °C and reached a minimum of only about 17.1–18.6 °C, with outdoors at 1.2–3.7 °C. Without heating that is physically impossible, so **the heating stayed on**.
- Free-cooling stretches give a median τ of **185–281 h**. That is the conservative τ (decision d, about 200 h).
- M3: a ≈ 0.045–0.06, k ≈ 0.002. It is the best model on test (12 h: RMSE 0.52, bias −0.03; 48 h: 0.51), so **M3 = today's operation (decision e)**.
- M1 and M6 are too cold at long horizons.

## s03: building heat at Christmas (building data on its own)

**Question:** did the buildings keep using heat during the breaks?

**Method:** per building, winter and period, compare daily heat and heat per degree-day for the 14 days before the break, the break itself and the 14 days after. Heating degree-days = max(0, 18 − daily mean outdoor temperature). Electricity is included for context. There is no link to room sensors.

**Output:** `s03_building_christmas.csv` has building, energy_type, unit, winter, period, days, hours, total, per_day, zero_hours_share, corrected_hours, temp_out_mean_c, hdd_per_day, heat_per_hdd, per_day_xmas_vs_normal_%, heat_per_hdd_xmas_vs_normal_%.

**Results:** heat per degree-day at Christmas as % of the neighbouring weeks, 2024/25 / 2025/26:

| Building | 2024/25 | 2025/26 |
|---|---|---|
| Carré | 100 % | 119 % |
| Citadel | 102 % | 130 % |
| Horst | 98 % | 96 % |
| Ravelijn | 100 % | 92 % |
| Technohal | 102 % | 113 % |
| Vrijhof | 86 % | 83 % |
| Zilverling | 73 % | 64 % |

- Cubicus is all zeros.
- Electricity at Christmas is 40–81 % of normal.
- **Most buildings heat as normal during the break.** This is the largest saving opportunity, and it agrees with s02.

## s04: warm-up (recovery) speed per room

**Question:** how fast does the heating bring a cold room back to comfort? This is needed for optimal start (decision g3).

**Definitions:**
- `comfort_c` (decision b) = the median temperature over the room's occupied heating-season hours in train. If the room has fewer than 50 such hours, test is used and `comfort_source` = `test`.
- A warm-up episode starts at a local low ≥ 1.0 °C below comfort that is followed by a rise.
- It extends while new highs are reached (at most 12 h). It stops within 0.3 °C of comfort, or after 2 h without a new high.
- It is kept if the rise is ≥ 1.0 °C and it lasts ≥ 2 h.
- Tags: `after_xmas` (first 3 days after a break), `after_weekend` (Monday before 12:00), `ordinary`.
- `all_empty` = no body heat during the episode, so the warm-up is clean.

**Outputs**
- `s04_recoveries.csv`: one row per episode: sensor, family, split, start_utc, start_local_hour, start_local_weekday, tag, comfort_c, temp_in_start/end_c, below_comfort_at_start_c, rise_c, hours, rate_mean_c_per_h, rate_first2h_c_per_h, hours_to_comfort_minus_0_5, temp_out_mean_c, all_empty, any_occupied.
- `s04_room_warmup.csv`: one row per sensor × split: comfort_c, comfort_source, n_occupied_heating_hours_used, n_episodes, n_episodes_all_empty, rate_median/p10/p90_c_per_h, rate_first2h_median_c_per_h, hours_to_comfort_median, share_reached_comfort, start_hour_median_local, rate_change_per_c_outdoor.

**Results:**
- Median comfort is 20.4 °C for Elsys (range 18.4–23.0) and 20.1 °C for RN2483 (17.4–23.4). `…0362D1` has no comfort value.
- Episodes start about 1.9 °C below comfort, at 05:00–08:00 local.
- Clean per-room median warm-up speed on test: Elsys 0.60 °C/h, RN2483 0.42 °C/h.
- RN2483 is unstable between train (0.86) and test (0.42). **Use the test values and flag RN2483 rooms** (agreed decision).
- Only 25–36 % of clean episodes reach comfort − 0.5 °C.
- The speed changes by about −0.015 °C/h per °C of outdoor temperature.

## s05: heating start vs first arrival

**Question:** is the room heated long before people arrive, or on days nobody comes?

**Definitions** (per sensor × local day in the heating season):
- `warmup_start_hour` = the hour of the morning minimum between 00:00 and 11:00 (the latest hour, if the minimum repeats). It counts only if the room is ≥ 0.5 °C warmer 3 h later (`warmup_detected`).
- `first_arrival` = the first occupied 5-minute slot at or after 05:00, from `occupancy_5min`, as a decimal hour.
- `unused_day` = occupancy is known after 05:00 but there is no occupied slot.
- `lead_h` = arrival − heating start.
- `needed_lead_h` = max(0, comfort − 0.5 − morning minimum) / the room's s04 test warm-up speed (the family median if the room has none).
- `excess_lead_h` = lead − needed.
- `gap_sum_*` = Σ(T_in − T_out), the heat-loss proxy of decision (f). `gap_sum_pre_arrival` runs from the heating start up to the arrival hour, or to the end of the day on unused days.

**Outputs**
- `s05_room_days.csv`: sensor, family, split, local_date, day_type, gap_sum_day, hours_with_temp, warmup_start_hour, temp_min_c, temp_3h_later_c, warmup_detected, first_arrival, occupied_before_5, known_slots_after_5, unused_day, gap_sum_pre_arrival, comfort_c, rate_c_per_h, rate_source (`room_test` / `family_test_median`), rn2483_rate_flag, lead_h, needed_lead_h, excess_lead_h.
- `s05_room_summary.csv`: one row per sensor × split × day_type: days, warmup_days, warmup_share, unused_days, unused_days_with_warmup, warmup_start_median_h, first_arrival_median_h, lead_median_h, needed_lead_median_h, excess_lead_median_h, share_days_excess_gt_1h, pre_arrival_share_of_gap_sum_%, night_occupied_days, unused_days_15min, first_arrival_15min_median_h, lead_15min_median_h, excess_lead_15min_median_h, share_days_excess_15min_gt_1h, pre_arrival_15min_share_of_gap_sum_%.
- `s05_room_days.csv` also has first_arrival_15min, unused_day_15min, gap_sum_pre_arrival_15min, lead_15min_h, excess_lead_15min_h.

**Results (test heating season):**

| | Elsys weekday | Elsys weekend | RN2483 weekday | RN2483 weekend |
|---|---|---|---|---|
| Days with a detected warm-up | 61 % | 35 % | 56 % | 38 % |
| Median warm-up start (local h) | 7 | 6 | 6 | 6 |
| Median first arrival | 07:25 | 12:15 | 05:55 | 10:55 |
| Median lead / needed / excess (h) | 0.9 / 1.0 / −1.2 | 4.2 / 1.3 / +1.7 | 0.3 / 1.0 / −2.0 | 4.0 / 1.0 / +1.7 |
| Days starting > 1 h too early | 18 % | 62 % | 14 % | 56 % |
| Unused days (of which with warm-up) | 545 (262) | 1,032 (188) | 105 (88) | 129 (56) |
| Share of Σ(T_in − T_out) before arrival or on unused days | 7.6 % | 13.5 % | 5.8 % | 10.9 % |

**Sensitivity: sustained arrival** (added and re-run 2026-11-23). `first_arrival_15min` is the first slot at or after 05:00 that starts 3 consecutive occupied 5-minute slots (≥ 15 min present); an unknown slot breaks the run. Every `_15min` column in both CSVs repeats the calculation with this arrival; the heating start and the needed lead are unchanged. Test heating season, single slot → 15 min:

| | Elsys weekday | Elsys weekend | RN2483 weekday | RN2483 weekend |
|---|---|---|---|---|
| Median first arrival | 07:25 → **10:30** | 12:15 → 12:45 | 05:55 → **09:30** | 10:55 → 12:00 |
| Unused days | 545 → 783 | 1,032 → 1,086 | 105 → 234 | 129 → 236 |
| Median lead (h) | 0.9 → 2.6 | 4.2 → 4.1 | 0.3 → 1.8 | 4.0 → 4.8 |
| Median excess lead (h) | −1.2 → **+1.3** | +1.7 → +1.9 | −2.0 → **+0.7** | +1.7 → +2.1 |
| Days starting > 1 h too early | 18 % → 56 % | 62 % → 67 % | 14 % → 45 % | 56 % → 66 % |
| Share of Σ(T_in − T_out) before arrival or on unused days | 7.6 % → 13.3 % | 13.5 % → 14.2 % | 5.8 % → 12.5 % | 10.9 % → 14.0 % |

**What this means:**
- The weekday picture depends on what counts as an arrival. With single slots, the weekday heating looks on time or late. With a 15-minute stay, it starts about 0.7–1.3 h earlier than needed on a typical weekday.
- Many early "arrivals" are therefore short visits: a cleaner, someone passing by, or a false motion reading. Short visits don't need a warm room.
- The true answer probably lies between the two definitions. In rooms whose motion sensor misses people (the older PIR-1 group misses about 60 %), the 15-minute rule can miss real arrivals and make them look too late. Both versions are kept and will be reported as a range.
- Weekends barely change: they are about 1.7–2.1 h too early either way.
- Heat at stake before arrival or on unused days: **about 6–14 % on weekdays and 11–14 % on weekends**. This is heat **at stake**, not a saving. How much is actually saved depends on τ.
- The single-slot "needed lead" also includes people and sun finishing the warm-up, so it is overstated.

**Caveats:**
- Times are only accurate to the hour, because temperatures are hourly.
- The 0.5 °C / 3 h test can miss slow warm-ups, and it can count warming from people or sun as heating.
- With the single-slot definition, one occupied 5-minute slot (a cleaner, a false motion reading) counts as an arrival. The 15-minute version addresses this but can miss arrivals where the motion sensor under-detects people.
- RN2483 rooms show a lot of occupancy between 00:00 and 05:00 (885 test weekday-days), which suggests their motion sensor reports people who aren't there.

## s05b: are the early-morning "arrivals" real people or short visits? (A2)

**Question:** s05 found that the weekday arrival moves from about 06:00–07:30 (single slot) to about 09:30–10:30 (15-minute stay). There are two possible reasons:
1. the early "arrivals" are short visits (cleaners, passers-by);
2. weak sensors miss real people.

**Definitions** (heating season, local 05:00–11:59, Elsys + RN2483):
- `visit` = a run of consecutive occupied 5-minute slots. An empty or unknown slot ends it. Visits are cut at 05:00 and 12:00, and `reaches_noon` flags the latter.
- `blip` = a first visit of the day lasting ≤ 10 min.
- `wait_to_stay_h` = hours from a blip to that morning's first visit of ≥ 15 min.
- `direct_share` = share of a visit's slots that were directly observed (`reported` / `motion_this_slot`).
- `regular_blip_share` = per room, the share of weekday blips within ±30 min of the room's median blip time. Only rooms with ≥ 5 blips get a value.
- `group` = family + occupancy rule + PIR setting.

**Outputs**
- `s05b_first_visits.csv`: one row per sensor × day with a morning visit: sensor, family, occ_rule, split, local_date, start_h, length_min, n_direct_slots, reaches_noon, pir_setting, group, day_type, first_stay_h, is_blip, wait_to_stay_h, direct_share.
- `s05b_room_blips.csv`: one row per sensor × split: group, weekday_days_with_visit, weekday_blip_days, weekday_blip_share, blip_start_median_h, regular_blip_share, blip_wait_to_stay_median_h.
- `s05b_group_summary.csv`: one row per group × split × day_type: rooms, days_with_visit, first_visit_blip_share, first_visit_len_median_min, first_visit_start_median_h, blip_start_median_h, blip_direct_share_median, blips_followed_by_stay_share, blip_wait_to_stay_median_h, plus the s05 lead_median_h, lead_15min_median_h, excess_median_h, excess_15min_median_h, pre_arrival_share_%, pre_arrival_15min_share_%.

**Results (test heating season, weekdays).** The two large groups cover 62 of 79 rooms with morning visits:

| | Elsys presence PIR5 (28 rooms) | RN2483 motion (34 rooms) |
|---|---|---|
| First visit is a blip | 95 % of days | 71 % of days |
| Median blip start | 06:45 | 06:10 |
| Blips by start hour (05 / 06 / 07 / 08 h) | 993 / 388 / 875 / 270 | 975 / 346 / 682 / 154 |
| Directly observed share of a blip | 100 % (presence reported) | 50 % |
| Regular blips (±30 min), room median | 80 % | 77 % |
| Wait from blip to first real stay | 3.6 h | 3.3 h |
| Excess lead, single slot → 15 min | −1.9 → +1.4 h | −2.0 → +0.7 h |
| Heat at stake, single slot → 15 min | 8.9 → 16.9 % | 5.8 → 12.5 % |

**What this means:**
- In the reliable group (Elsys presence, PIR setting 5, 97.7 % agreement in the hold calibration), the early visits are **directly reported presence**, not motion noise. Someone is really there. They are short, at regular times (about 05:00–06:00 and about 07:00) and followed by a real stay 3–4 h later. That is the signature of **cleaning or security rounds**.
- RN2483 shows the same pattern.
- So, for these two groups, the **15-minute arrival is the better heating target**, and the single-slot arrival is a comfort-safe lower bound.
- A room's learner can pick up its regular short-visit time and ignore it. That is a feature for g3.
- The older Elsys PIR-1 presence group (8 rooms) is different: blips spread over 06:00–09:00, and the gap to a real stay is shorter. That looks more like real short stays.
- The other groups have 1–3 rooms each, too few to conclude anything. The single Elsys presence PIR2 room, with 45.7 % heat at stake, is an outlier to check.

**Caveats:**
- Visits that started before 05:00 are counted as starting at 05:00, which inflates the 05:00 column. RN2483 rooms have many occupied nights.
- A 15-minute stay can still be a cleaner, for example in a large lecture hall.
- Presence rooms carry their state between reports, which can lengthen visits.
- There is still no sensor → room map, so "room" means one sensor.

## s06: can unused room-days and real arrivals be predicted a week ahead? (B)
> **Note (2026-11-24, option A):** since then, s06's look-back reads the full-year history (s05d). The numbers in this section are the season-only version (kept in `out/s06_v1_season_history/`). For the change and the new scores, see "Option A: full-year room-day history" near the end of this file.


**Question:** with τ ≈ 200 h, savings come from setbacks lasting several days. Can simple week-ahead predictors find unused room-days, especially long runs of them, and the real (15-minute) arrival time? These predictors are the **reference points the LLM planner has to beat**; they are not the controller.

**Unit and planning rule:**
- Rooms come from `room_id` in `data/derived/sensor_map.csv` (placeholder: one sensor = one room).
- A room-day is used if any of its sensors has a 15-minute stay after 05:00. It is unknown (not scored, and it breaks runs) if no sensor has known occupancy after 05:00.
- Weeks start on Monday, and a week is predicted only from days before that Monday.

**Predictors:**
- P0: always used (status quo).
- P1: same weekday last week.
- P2: train-month profile per room × weekday. Unused if used < 50 %; arrival = 20th percentile.
- P3: the same profile, rolling over the previous 8 observations of that weekday (≥ 3 known, else P2).
- P4: P3 plus the known Christmas break dates.
- Oracle: the truth.

**Scores:**
- TP / FP (cold days: predicted unused, but people came) / FN (missed days), precision, recall.
- Setback value: runs of L predicted-unused days are valued as f(24L) × Σ gap_sum_day, with f(H) = 1 − (τ/H)(1 − e^(−H/τ)) and τ = 200 h, as % of the oracle. Two versions:
  - `value_all`: as carried out, FP days included. It can exceed 100 %, because setting back wrong days also counts.
  - `value_correct`: only correctly predicted days, with runs broken at FP days.
- Recall by the length of the true unused run.
- Arrival error: MAE, and the share of days where the prediction is more than 0.5 h too late.

The setback value **ranks predictors only**. It is not a saving estimate.

**Outputs**
- `s06_day_predictions.csv`: one row per room × test day. Truth (used, arrival, gap_sum_day), the inputs (p_used_train, arr_train, used_lag7, p_used_roll, arr_roll, …) and `<predictor>_used` / `<predictor>_arr` for every predictor.
- `s06_room_scores.csv`: one row per room × predictor: days, actual_unused, pred_unused, tp, fp_cold_days, fn_missed, precision, recall, value_oracle, value_all, value_correct, arr_days, arr_mae_h, arr_late_gt_0_5h_share, arr_early_median_h.
- `s06_summary.csv`: one row per family (and `all`) × predictor. The same counts, plus value_all_%_of_oracle and value_correct_%_of_oracle.
- `s06_run_recall.csv`: one row per family × predictor × run-length bin: true_unused_days, caught, recall.

**Results (test heating season, 79 rooms, 11,415 known room-days, 2,339 unused):**

Unused days by the length of their run: 1 day 221 · 2–3 days 941 · 4–9 days 179 · ≥ 10 days 998. **Holidays and weekends make up 83 % of unused days.**

| Predictor | Precision | Recall | Cold days | Value, correct days only (% of oracle) | Recall: 2–3 days / ≥ 10 days | Arrival MAE | Arrival > 0.5 h too late |
|---|---|---|---|---|---|---|---|
| P0 always used | – | 0 % | 0 | 0 % | 0 / 0 % | 1.93 h | 22 % |
| P1 last week | 66 % | 64 % | 760 | 49 % | 74 / 65 % | 1.72 h | 35 % |
| P2 train profile | 81 % | 41 % | 216 | 25 % | 67 / 26 % | 1.91 h | 21 % |
| P3 rolling 8 weeks | 90 % | 44 % | 110 | 26 % | 74 / 28 % | 1.65 h | 16 % |
| **P4 rolling + Christmas** | **85 %** | **78 %** | 324 | **90 %** | 78 / **97 %** | 1.65 h | 16 % |

**What this means:**
- **Knowing the calendar is worth the most.** Adding the Christmas dates lifts the correct-day value from 26 % to 90 % of the oracle, because long runs dominate. The weekly profile catches weekends (74–78 %).
- Single unused days can hardly be predicted (5–22 %), but they are worth little.
- "Last week" catches many days but causes 760 cold days. Not acceptable.
- **The arrival time is hard to predict a week ahead** (MAE about 1.65 h, 16 % of days more than 0.5 h too late). The weekly plan should set used / unused per day. The start time on the day itself needs a comfort-safe margin, or same-day signals.
- **Where the LLM planner can add value:** reading calendars and bookings (academic calendar, exam weeks, room reservations) to catch the remaining long runs and cut the 324 cold days. It has to beat P4 to pay for its own energy.
- **Unused days are rarer than expected:** about 60 % of weekend room-days have a 15-minute stay (s05). This limits the weekend saving and needs a check: are these real people, or weekend cleaning and security rounds?
- **RN2483 rooms:** only 10 % of their days are unused, and the profiles almost never predict unused (recall about 5 %). P4 works there only through the Christmas dates. This is consistent with their doubtful motion signal.

**Caveats:**
- τ is fixed at 200 h. The published τ comes after it is sourced (C).
- Christmas is the only holiday the predictors know.
- In October, the rolling profile looks back into March.
- One sensor = one room (placeholder map).

### s06 re-run with the UT calendar (2026-11-23)

**What was added:**
- The calendar from step k02 (`data/external/ut_calendar/ut_academic_calendar_2024_2026.csv`, see `data/external/README.md`).
- **P5** rolling + calendar: P3, plus every `university_closed` day predicted unused (Christmas closure weeks, public holidays, bridging / collective closure days).
- **P6** period profile + calendar: like P5, but the rolling profile is learned per weekday × period class (teaching = `lecture`, non-teaching = everything else), falling back to P3.
- New output **`s06_period_recall.csv`**: one row per family × predictor × calendar period, with room_days, true_unused_days, caught, cold_days and recall.
- P0–P4 are unchanged.

**Results (all rooms, test heating season):**

| Predictor | Precision | Recall | Cold days | Value, correct days only |
|---|---|---|---|---|
| P4 rolling + Christmas dates | 85 % | 78 % | 324 | **89.6 %** |
| P5 rolling + calendar | 85 % | 74 % | 304 | 82.5 % |
| P6 period profile + calendar | 81 % | 74 % | 422 | 82.5 % |

By calendar period (test):

| Period | Room-days | Unused | Recall P3 / P5 / P6 | Cold days P3 / P5 / P6 |
|---|---|---|---|---|
| christmas_closure | 1,014 | 811 (80 %) | 13 / 100 / 100 % | 9 / 203 / 203 |
| exam | 2,076 | 322 (16 %) | 58 / 58 / 58 % | 13 / 13 / 141 |
| lecture | 7,853 | 1,084 (14 %) | 64 / 64 / 64 % | 86 / 86 / 60 |
| spring_break | 472 | 122 (26 %) | 38 / 38 / 40 % | 2 / 2 / 18 |

**What this means:**
- **P5 is slightly below P4 for a known reason.** P4's hand-set Christmas dates include the weekend before the official closure (20–21 Dec 2025). P5 starts on Monday 22 Dec, so that weekend breaks the long run. A planner would naturally join closures to the weekends next to them.
- **P6 does not help as designed.** Its "non-teaching" class mixes Christmas (mostly unused) with exam weeks (mostly used), so it predicts exam weeks too empty: 141 cold days.
- **Exam weeks and the spring break are not emptier than lecture weeks** (16 % and 26 % vs 14 % unused). The spring break is a *student* holiday, so staff keep working. Most of these rooms behave like offices or labs, not lecture rooms. That fits the decision to leave the room map for later.
- **Rooms are occupied on 20 % of Christmas-closure room-days** (203 of 1,014), even though the university is closed. Setting those rooms back produces "cold days" there. Whether that comfort cost is acceptable while the university is closed is a policy decision.
- **The calendar's value in the test months is almost entirely the closures.** The data ends 4 Mar 2026, before Easter and the spring holidays, so public holidays add little here.

### s06 revised: calendar knowledge reserved for the LLM, confirmed dates only (2026-11-23)

**Changes, on the user's instructions:**
1. **Holiday / calendar predictors are only for the LLM planner's learning.**
   - Every predictor now has a `role`: `baseline` (P0–P3, no calendar), `llm_calendar_input` (C1–C3) and `reference` (oracle).
   - C1–C3 show what the confirmed UT calendar is worth as an **input to the LLM planner**. They are not controllers.
   - The hand-set Christmas dates (old P4) and the old P5/P6 are removed.
2. **No "cold days".** A predicted-unused day on which people came is now `fp_occupied_on_setback` / `occupied_on_setback_days`. It is a comfort **risk**, not a certain cold day, because presence can change during the day and the room controller can still call for heat.
3. **A weekend joins a closure only if it is directly adjacent, with no gap, and only to confirmed dates.**
   - The closure block = `university_closed` days, plus any Saturday–Sunday whose Friday before or Monday after is closed. Chains such as Good Friday → weekend → Easter Monday are joined.
   - A weekend before a Tuesday holiday does not join.
   - Weekends joined (Oct 2024–Mar 2026): 21–22 Dec 2024, 19–20 Apr 2025, 3–4 May 2025, 31 May–1 Jun 2025, 7–8 Jun 2025, 20–21 Dec 2025. Only the two December weekends fall in the heating-season data.

**The calendar predictors:**
- **C1** closed days: P3 plus `university_closed` days.
- **C2** closure blocks: P3 plus closure-block days.
- **C3** period profile + blocks: C2, but the rolling profile is learned per weekday × period class (lecture / exam / break), with closure-block days left out of the learning.

`s06_summary.csv` and `s06_room_scores.csv` gained a `role` column. `s06_period_recall.csv` has `occupied_on_setback_days` in place of `cold_days`.

**Results (all rooms, test heating season, 2,339 unused of 11,415 room-days):**

| Role | Predictor | Precision | Recall | Occupied on setback | Value, correct days only (% of oracle) | Recall ≥ 10-day runs |
|---|---|---|---|---|---|---|
| baseline | P3 rolling 8 weeks | 90 % | 44 % | 110 | 26.2 % | 28 % |
| llm_calendar_input | C1 closed days | 85 % | 74 % | 304 | 82.5 % | 90 % |
| llm_calendar_input | **C2 closure blocks** | 85 % | **78 %** | 324 | **89.6 %** | **97 %** |
| llm_calendar_input | C3 period profile + blocks | 85 % | 77 % | 320 | 89.0 % | 97 % |

By period, occupied-on-setback days for P3 / C1 / C2 / C3:

| Period | P3 | C1 | C2 | C3 |
|---|---|---|---|---|
| Christmas closure | 9 | 203 | 203 | 203 |
| Exam | 13 | 13 | 13 | 30 |
| Lecture | 86 | 86 | 106 | 85 |
| Spring break | 2 | 2 | 2 | 2 |

Recall in exam weeks: 58 % for P3, C1 and C2, but 47 % for C3.

**What this means:**
- **With confirmed dates only, C2 reaches the same value (89.6 %) as the earlier hand-set Christmas dates.** Joining the directly adjacent weekend is what closes the gap with C1 (82.5 %).
- **The confirmed closures are the calendar's main value as an LLM input.** They catch 97 % of unused days in long runs, against 28 % without the calendar.
- **C3 (period-aware profile) does not add value yet.**
  - For Elsys it is more precise (92 % vs 91 %; 124 vs 154 occupied-on-setback days).
  - But exam-week recall falls (58 → 47 %), because there are only about 2 exam weeks per quartile to learn from, and RN2483 gets slightly worse.
  - A worthwhile idea for the LLM, but it needs more seasons of data.
- **Occupied-on-setback during the Christmas closure (203 room-days, 20 %)** is context the LLM planner must learn: a closure does not guarantee an empty room. The policy for those rooms (set back or not) stays an open decision.
- **The arrival-time error is unchanged** (MAE about 1.65 h). The calendar does not help predict arrival times.

## s06b: who is in the rooms during the Christmas closures? (B2, context for the LLM, not rules)

**Question:** during the 2025-26 closure, 20 % of room-days had a 15-minute stay. How much occupancy is there, in which rooms, for how long, and does it look alike in both closures?

**User rules (2026-11-23):**
- Two Christmases are too little data for rules.
- The findings are **available to the LLM planner as descriptive context** (`s06b_llm_context.json`) and **never set rules**.
- It is **not** assumed that a room used during one closure must be heated in the next. Predictions stay based on empirical evidence (s06).
- In a simulation, the planner may only see closures that ended before the simulated week (no look-ahead).

**Closures:** confirmed Christmas closure plus directly adjacent weekends, same rule as s06. 2024-12-21..2025-01-05 (train) and 2025-12-20..2026-01-04 (test), 16 days each.

**Outputs**
- `s06b_room_closures.csv`: one row per room × closure: room_id, family, closure, academic_year, known_days, occupied_days (15 min), occupied_days_1slot, occupied_share, weekday_occ_days, weekend_occ_days, occ_hours_median (occupied 5-min slots × 5 min, from `occupancy_hourly`, max over the room's sensors), lecture_used_share (the room's share of used days in lecture weeks of the same season).
- `s06b_llm_context.json`: schema_version 1, `kind` = `observation`, `n_closures`, `caveat`, `use_note` (no look-ahead). Contents:
  - `fleet` (per closure): rooms, room_days, occupied_room_days, occupied_share, rooms_with_any_occupied_day, top5_rooms_share_of_occupied_days, median_occupied_hours_per_occupied_day;
  - `rooms` (per room): for each past closure, known_days, occupied_days, weekday / weekend occupied days, median_occupied_hours, lecture_week_used_share_same_season.

  There are no rule or decision fields.

**Results:**

| Closure | Rooms | Occupied room-days | Rooms with any | Top 10 rooms' share | Median occupied h per occupied day |
|---|---|---|---|---|---|
| 2024-25 | 35 | 229 (41 %) | 24 | 70 % | 23.0 h |
| 2025-26 | 74 | 225 (19 %) | 57 | 54 % | 4.4 h |

- Elsys rooms are occupied on 30 % / 12 % of closure room-days, with a median of 2–3.5 h per occupied day (short visits). RN2483 rooms are occupied on 54 % / 32 %, with a median of 23.7 h in 2024-25.
- Three RN2483 sensors report occupancy around the clock on every closure day: `…2038B7`, `…2032B4` and `…20495B` (24 h, 16 of 16 days), and `…1FCAC3` on 7 of 7 known days. This looks like a stuck motion signal, not people.
- Several of the busiest 2025-26 rooms are occupied on 10–12 of 16 days, including **every** closure weekend day, for about 3–7 h. These rooms are also busy in normal lecture weeks (95–100 % of days used). A regular visit (cleaning or security round) or a stuck signal are both possible. The data cannot tell.
- **The two closures are not alike.** Only 20 rooms have data in both. The rank correlation of occupied days is 0.20, and of 9 rooms with ≥ 2 occupied days in 2024-25, 5 were again so in 2025-26. This supports the rule that past closure use is not a basis for heating decisions.

## s07: conservative and optimistic τ from our own cool-down data (C)

**Decision (2026-11-23):** use our own measurements for both bounds. No verified office or university τ could be read in the literature: the relevant papers were blocked (403), and the readable sources are for houses or are illustrations. The TU Delft range of 10–200 h for Dutch houses (https://ocw.tudelft.nl/?p=41341) is used **only as a sanity check**.

**Method:**
- Input: the free-cooling decay stretches from s02 (whole-curve τ fit, both splits).
- Per room: **conservative τ = median**, **optimistic τ = lower quartile (p25)**, and p10 as an extra sensitivity.
- A room needs ≥ 3 free-cooling stretches for its own values; otherwise it gets its family's values (`tau_source` = `family`).
- Train-only values are kept alongside, for stability.

**Output:** `s07_room_tau.csv`, one row per room: room_id, family, n_free_all, n_free_train, tau_cons_h, tau_opt_h, tau_p10_h, tau_cons_train_h, tau_opt_train_h, tau_source.

**Results:** 1,756 free-cooling stretches in 83 rooms. 74 rooms have their own values, 11 use their family's.

| | Elsys | RN2483 |
|---|---|---|
| Family median / p25 / p10 (stretches) | 240 / 146 / 104 h | 211 / 142 / 101 h |
| Rooms with own values: median of tau_cons / tau_opt | 214 / 139 h | 211 / 158 h |
| Range over rooms, tau_cons | 78–1,068 h | 80–487 h |

Rooms inside the TU Delft 10–200 h range (sanity check): 36 % with tau_cons, 76 % with tau_opt, 92 % with p10.

**Important caveat: τ grows with the length of the cool-down.**

| Stretch length | n | Median τ |
|---|---|---|
| 12–24 h | 1,492 | 200 h |
| 25–48 h | 100 | 462 h |
| 49–96 h | 161 | 1,186 h |
| > 96 h | 3 | 1,666 h |

Christmas stretches give a median of 346–370 h, against 200–234 h for the others. Stretches that start with a larger indoor–outdoor gap also give larger τ.

There are two possible explanations, and the data cannot separate them:
1. The heating is still partly on during long empty periods. s02/s03 showed it stays on at Christmas, so long stretches are not free cooling.
2. The rooms behave like two time constants: room air and light parts cool fast at first, then the heavy building mass slows the cooling.

Either way, the measured values are **effective τ under today's operation**. The median is dominated by 12–24 h stretches, so for **multi-day setbacks** (weekends, Christmas) the real cooling may be even slower than tau_cons. That would mean smaller savings. The simulation must report this as a caveat, and tau_opt should be read as an optimistic bound, not as the expected value.

## s07b: why τ is so large for long cool-downs, and the pessimistic τ

**Decision (2026-11-23):** report the simulation with a three-case τ band: optimistic = tau_opt (s07), central = tau_cons (s07), pessimistic = tau_pess (this step, multi-day setbacks only). First check what drives the large long-stretch τ.

**Method:** read-only.
- Rebuild every free-cooling stretch of ≥ 25 h (264) and refit it in two parts with s02's method and grid: the first 24 h, and the rest.
- Count "clear rises" (≥ 0.2 °C in one empty hour) and note when they happen. An empty room can only warm up from heating or the sun, so a rise at night means heating.
- Flag rooms with tau_cons > 500 h. Nothing is excluded.

**Outputs:**
- `s07b_long_stretches.csv`, one row per long stretch: sensor, room_id, family, start_utc, hours, is_xmas, tau_h, tau_first24_h, tau_rest_h, n_clear_rises, n_clear_rises_night, rise_local_hours, max_rise_c.
- `s07b_room_tau_check.csv`, one row per room: room_id, family, tau_cons_h, tau_opt_h, tau_short_h (median of 12–24 h stretches, if ≥ 3), n_long, tau_long_h (median of ≥ 25 h stretches, if ≥ 3), tau_pess_h (family value), share_unchanged_steps, flag_high_tau.

**Results:** all 264 curves reproduced s02's τ.

**1. Long stretches are slow from the start, and get slower.** Short stretches (12–24 h) have a median τ of 200 h. The first 24 h alone of the long stretches gives:

| Family | First 24 h | Rest | Rest ÷ first (median) |
|---|---|---|---|
| Elsys | 633 h | 1,282 h | 1.7 |
| RN2483 | 356 h | 667 h | 1.9 |

Christmas stretches are higher still.

**2. Heating is clearly on during long empty periods.**
- 48 % of Elsys and 20 % of RN2483 long stretches have a clear rise at night.
- The rises cluster at fixed local hours: 05–07 h (120), 18 h (53) and 22 h (40). That is a heating schedule, not chance.
- Stretches with a night rise have a median τ of 1,186 h; those without, 633 h.

**3. High-τ rooms** (tau_cons > 500 h) are 4 Elsys sensors: A81758FFFE04857E, …048169, …04816B and …048167.
- Their temperature stays exactly the same from one hour to the next 40–50 % of the time, against 20 % for the fleet median. So they react slowly, but they are not stuck.
- Their short stretches also give 317–588 h.
- They are flagged and kept.

**4. Pessimistic τ** (family median of free-cooling stretches ≥ 25 h): **Elsys 925 h** (n = 194), **RN2483 527 h** (n = 70). 29 rooms have ≥ 3 long stretches of their own (`tau_long_h`, for information only).

**Interpretation:**
- Long "free-cooling" stretches are not really free: the heating schedule still runs (the 05–07 h rises), so their τ is **heating plus building**, not a property of the building alone. That makes tau_pess a genuinely pessimistic bound. It also confirms that heating runs in empty rooms at weekends, which is the energy a setback would save.
- Heating alone does not explain everything: stretches without a visible rise are still slow (633 h). Heating that only holds a temperature produces no rise, so it can't be ruled out. A building-mass effect can't be ruled out either.
- The short-stretch τ of about 200 h may in turn be **too fast**. Night cool-downs after an occupied day also release that day's warmth from people, equipment and sun.
- The true free-cooling τ for multi-day setbacks is therefore most likely between tau_cons and tau_pess. Valve or supply-temperature data from CFM would settle it.

## s08: room parameters, today's operation (S0) and a check of the setback plant

Design: `DESIGN-simulation.md` (decisions D1 and D3). The plant itself is in `plant.py`: small C-portable functions for free cooling, setback with a floor, recovery and warm-up lead.

**Run history:** the first run (2026-11-23) stopped in Part B with `TypeError: boolean value of NA is ambiguous`. Unknown 5-min occupancy (NA) was compared directly. Fix: unknown counts as not occupied, so it breaks a stay, as designed. A `np.diff` on timezone-aware times was also replaced by `Series.diff()`. The re-run completed.

**Outputs**
- `s08_room_params.csv`, one row per room:
  - room_id, family;
  - tau_opt_h, tau_cons_h, tau_source, tau_opt_train_h, tau_cons_train_h, tau_pess_h, flag_high_tau;
  - comfort_c, comfort_source;
  - rate_c_per_h, rate_source, rn2483_rate_flag;
  - m3_a, m3_k, flag_m3_k_negative.
- `s08_s0_hourly.parquet`, one row per room × UTC hour of the test heating season (2025-10-01 – 2026-03-04 local):
  - room_id, family, hour_utc, local_date, local_hour, local_weekday, temp_out_c;
  - temp_s0_c, s0_source (`measured` / `m3_fill` / `none`), fill_hours (hours since the last measurement);
  - occ_any (any occupied 5-min slot), occ_15min (hour touches a stay of ≥ 3 consecutive occupied slots), n_slots_known.
- `s08_plant_check.csv`: free_cooling, family, case (tau_cons_train / tau_opt_train), horizon_h, n, bias_c, rmse_c.

**Results**
- **Part A (85 rooms).**
  - Medians: comfort 20.4 °C (Elsys) / 20.3 °C (RN2483); warm-up speed 0.60 / 0.42 °C/h; τ 146 / 219 / 925 h (Elsys) and 152 / 211 / 527 h (RN2483).
  - 31 rooms use their family's warm-up speed.
  - 5 rooms have M3 k < 0 (flagged; only used for gap filling).
- **Part B (S0).**
  - 316,285 room-hours, of which 90.6 % (Elsys) and 81.1 % (RN2483) are measured; the rest is M3 fill.
  - **The fills are mostly long outages, not short gaps:** fill length median 1,448 h, p90 3,064 h. Whole sensor-months are missing, so those hours are model values.
  - Occupied hours: 109,485 (any slot), 94,117 (15-min stay); 42,417 hours have unknown occupancy.
  - S0 Σ(T_in − T_out) = 4.31 M degree-hours, of which 3.72 M on measured hours.
- **Part C (plant check, out of sample).** Each τ comes from train stretches only and is tested on test stretches. Bias = model − measured:

| Free-cooling stretches | 12 h | 24 h | 48 h |
|---|---|---|---|
| Elsys, tau_cons | +0.06 (RMSE 0.38) | −0.47 | −1.04 |
| RN2483, tau_cons | 0.00 (RMSE 0.43) | −0.68 | −1.89 (n = 6) |
| Elsys, tau_opt | −0.15 | −0.80 | −1.66 |

  On empty stretches where the heating stayed on, the model is 0.4 °C colder after 12 h, 1.0–1.5 °C after 24 h and 1.9–3.4 °C after 48 h. That gap is the heat today's operation keeps in empty rooms.

**Interpretation**
- With tau_cons the plant reproduces overnight cool-downs it has not seen (bias ≈ 0 at 12 h, RMSE ≈ 0.4 °C, the size of the sensor rounding).
- For 24–48 h it cools too fast (−0.5 to −1.9 °C). This is the same effect as in s07b: multi-day cooling is slower. **For weekends and closures, the central τ overstates the saving.** The pessimistic τ (≥ 24 h setbacks) is needed as the cautious side of the band.
- tau_opt is too fast even overnight, so it is a true optimistic bound.
- **S0 caveat:** M3-filled hours come mostly from months-long sensor outages. Savings on those hours would be model-made. The main results should therefore count **measured hours only**, with filled hours used just to keep the room model continuous. **Decided 2026-11-23 (D6): measured hours only.**

## `plant.py`: the room plant model (shared module)

These are the room-model functions s08 and s09 use. They are written in a C-portable style (plain floats and loops, no pandas or numpy) so they can be ported to C/C++ on the Pi.

| Function | What it does |
|---|---|
| `free_cooling_step(t_in, t_out, tau_h)` | One hour of 1R1C free cooling: `T − (1 − e^(−1/τ))·(T − T_out)` |
| `setback_step(t_in, t_out, tau_h, floor_c)` | Free cooling, but the heating holds the floor (16 °C). A room already below the floor is brought to it (conservative). |
| `recovery_step(t_in, rate, t_target)` | One hour of warm-up at the room's speed, never above the target (today's temperature) |
| `lead_hours(t_now, comfort, rate, tol)` | Whole hours needed to reach comfort − 0.5 °C |
| `predict_setback_end(t_start, t_out_list, tau, floor)` | Temperature at the end of a setback window |

## s09: rule-based planners, oracle and presence safeguard → setback simulation (run 2026-11-23/24, v2)

**Question:** how much of today's heat-loss measure Σ(T_in − T_out) is avoided when rooms are set back on planned-empty hours, and what does it cost in comfort? This gives the first saving %, and the reference the LLM planner must beat.

**In simple terms:** for every room and every hour of the test heating season, s09 asks "what would the room temperature have been if the heating had followed this plan instead of today's schedule?". When the plan says *empty*, the room cools (down to 16 °C at most). Before the planned arrival, it warms back up. When the plan says *in use*, the room is as warm as it really was. Then it compares heat loss (saving %) and counts the hours people were there while the simulated room was too cold (comfort cost).

### Planners
Per-day plans come from `s06_day_predictions.csv`, so they are identical to what s06 scored. Each planner uses only data from before that week's Monday.

| Planner | Day plan (heat / setback) | Planned arrival | On the day |
|---|---|---|---|
| `P0_start_only` | heat every day (isolates the morning-timing saving) | s06 P0 (the room's train 20th-percentile arrival) | plan only |
| `P3_no_calendar` | the room's last 8 same weekdays (no calendar): second reference (D2) | s06 P3 | plan only |
| `C2_rule` | P3 + confirmed closure blocks: **the S1-rule reference** (D2) | s06 C2 | plan only |
| `oracle` | actual use (upper bound); unknown days = heat | actual 15-min arrival | plan only |
| `C2_safeguard` (added 2026-11-24) | same plan as `C2_rule` | s06 C2 | **presence safeguard** (below) |

- A missing planned arrival uses the P3 arrival. An unknown day (`used` missing) counts as "heat" with the P3 arrival.
- Room-days without an s06 row are "heat from 00:00", i.e. no change.

### From plan to hours
- **Setback day:** all 24 h are "empty".
- **Heat day:** hours before floor(planned arrival) are "empty"; the rest of the day is "comfort".
- **Setback window:** a run of consecutive empty hours. It can span nights, weekends and closures, and is used only if it lasts ≥ 2 h (decision c).
- **Evenings of heat days stay as today:** there is no departure prediction yet, so evening savings are left out (conservative).

### Presence safeguard (`C2_safeguard`)
- If a **15-min stay** (`occ_15min`) is seen in an hour the plan called empty, the setback ends from that hour **for the rest of that local day**. Recovery starts at once.
- No early warm-up for such a window (the controller cannot know in advance), so there is **no look-ahead**.
- This is what a Pi or Thingy controller can do with the presence it already measures. It protects against any planner error: a rule mistake, a wrong LLM answer or a calendar change.

### Plant (`plant.py`)
- A window starts from the simulated temperature of the hour before. If that is missing, it starts from S0 (edge case C6).
- **Setback:** `setback_step` with τ and the 16 °C floor, never warmer than S0 in that hour.
- **Warm-up:** starts `lead_hours` before the planned arrival, from the temperature the plant predicts for the arrival. The prediction uses the actual outdoor temperature, i.e. a perfect weather forecast. The warm-up heads for **S0 at the arrival hour** (v2). A room that is already at or above that target keeps following the setback rule (no heating yet).
- **Late warm-up:** if the room is not back at S0 by the arrival, warm-up continues into the comfort hours. It stops as soon as the room has caught up with S0 (v2).
- S1 is never warmer than S0 during setback: the controller never heats more than today.

### τ cases
- optimistic: `tau_opt_h` for every window;
- central: `tau_cons_h`;
- pessimistic: `tau_cons_h`, but `tau_pess_h` for windows ≥ 24 h (decision D3).

### Scoring (decision D6: measured S0 hours only)
- **Saving %** = 1 − Σ(T_S1 − T_out) / Σ(T_S0 − T_out). Given per room and pooled (gap-weighted over rooms), per day class (weekday / weekend / closure block), and for the Christmas line 2025-12-20 – 2026-01-04.
- **Occupied on setback:** occupied hours (`occ_15min`; `occ_any` as a sensitivity) with T_S1 < comfort − 0.5 °C **while S0 was not** below it. These are the **extra** comfort problems compared with today. Causes:
  - `plan_miss`: the day was planned as setback;
  - `late`: a heat day where the warm-up was not finished (or people came before the planned arrival).

  Also reported as days and as extra degree-hours below comfort − 0.5 °C.

### Version history
- **v1 (first run, 2026-11-23).** Copies are kept in `out/s09_v1/`. The warm-up was capped at each hour's S0. When today's heating was still cool before the arrival, the cap held the simulated room down, and it then trailed behind today's jump at the arrival. This made even the oracle show 1,528 "late" hours (s09b: 984 of them were this artifact).
- **v2 fixes:**
  - the warm-up target is S0 at the arrival hour, not each hour's S0;
  - the late warm-up stops once the room has caught up with S0;
  - a room already warm enough does not cool again in the warm-up (`t > target`, not `t >= target`);
  - the guards and edge-case counters below.
- **v2 + safeguard (2026-11-24):** `C2_safeguard` added. The other four planners did not change.

### Guards (the run stops if one fails)
- `comfort_c`, `tau_opt_h`, `tau_cons_h`, `tau_pess_h` and `rate_c_per_h` must be present and > 0 for every simulated room (A5/A6).
- No duplicate room-hours and only 1-h steps in S0 (G1); no duplicate room-days in the s06 plans (A4).
- The vectorised "empty hours" code is checked against the original loop on the first 3 rooms; any difference stops the run.
- Rooms without parameters (A1) or without any plan (A2) are printed. **6 rooms have no plan** (`0004A30B001FBF00`, `0004A30B00201F01`, `A81758FFFE041E32`, `A81758FFFE041E33`, `A81758FFFE041E34`, `A81758FFFE048168`), with only 9 measured hours between them. They count as "no change".

### Results (85 rooms, 94,109 occupied measured hours; saving % optimistic / central / pessimistic)
> **Note (2026-11-24, option A):** these are the season-only-history results (kept in `out/s09_v2_season_history/`). s09 was re-run with the full-year look-back. See "Option A" near the end of this file (main reference now C2_safeguard 2.70 %, 773 h).


| Planner | Saving % | Extra cold occupied hours (central) | of which plan miss / late | Days affected | Christmas saving % (central) |
|---|---|---|---|---|---|
| P0_start_only | 0.56 / 0.51 / 0.51 | 854 | 0 / 854 | 462 | 0.34 |
| P3_no_calendar | 1.81 / 1.51 / 1.03 | 986 | 228 / 758 | 497 | 1.38 |
| **C2_rule** | 3.32 / **2.97** / 2.31 | 1,522 (1.62 %) | 796 / 726 | 561 | 12.63 |
| oracle | 3.62 / 3.20 / 2.37 | 557 (0.59 %) | 0 / 557 | 316 | 9.90 |
| **C2_safeguard** | 2.95 / **2.59** / 1.97 | **776 (0.82 %)** | 146 / 630 | 381 | 10.12 |

- **Where the heat loss is today** (share of S0): weekdays 62.7 %, weekends 24.4 %, closure 12.9 %.
- **C2_rule saving by day class** (central): weekday 0.97 %, weekend 2.98 %, closure 12.63 %.
- In the test season the only closure block is Christmas, so "closure" and "Christmas" are the same numbers. (`share_of_s0_xmas_pct` is empty in the summary; the share equals the closure share.)
- **By family** (central, C2_rule / oracle / C2_safeguard): Elsys 3.48 / 3.86 / 3.17 %; RN2483 2.19 / 2.16 / 1.68 %.
- **C2_safeguard ended 1,638 setback windows by presence.**

**What it means:**
1. **The rule planner already gets 93 % of the oracle's saving** (2.97 vs 3.20 %). The LLM's room to save more is small (about 0.2 points).
2. **C2_rule's weakness is comfort**: 796 plan-miss hours.
3. **The safeguard removes 82 % of the plan misses** and halves all extra cold hours (1,522 → 776), for −0.38 points of saving. Its Christmas saving (10.1 %) is close to the oracle's (9.9 %), so it mostly reacts to real use there.
4. For RN2483 rooms, C2_safeguard has fewer extra cold hours than the oracle (270 vs 403). The oracle has no safeguard, so its early arrivals and night stays stay cold.
5. **Consequence for s10/s11:** the fair LLM comparison is **LLM + safeguard vs C2_safeguard**, mainly on comfort at equal saving.
6. **Caveat:** the simulation assumes each room can be set back on its own. Whether CFM's heating can do that is the open CFM question.

### Edge-case report (`s09_edge_report.csv`)

| Column | Meaning | Values (all planners and τ cases) |
|---|---|---|
| `windows` | setback windows ≥ 2 h | 8,800 (C2_safeguard) – 11,415 (P0) |
| `windows_season_end` | window still open at the end of the data | 0–2 |
| `windows_end_at_gap` | window ending at a gap in the hours (C5) | 0 |
| `windows_start_still_late` | window starting before the previous warm-up had caught up (C4) | 2–11 |
| `warmup_hours_no_heat_needed` | warm-up hours where the room was already at target, so the setback rule continued (D3) | 1,148–2,470 |
| `warmer_than_today_h` | measured hours where S1 > S0 (cooled more slowly than today's heating cools) | 7,227–15,982 |
| `measured_hours_without_plan` | measured hours of rooms with no s06 plan | 9 |
| `cold_hours_occ_unknown` | extra cold hours whose occupancy was fully unknown | 0 |
| `cold_hours_occ_partly_known` | extra cold hours with 1–11 of 12 slots known (upper bound; overlaps the counted hours) | 300–986 |
| `windows_ended_by_presence` | windows ended by the safeguard | 0, or 1,638 for C2_safeguard |
| `occ_on_setback_h`, `measured_hours` | for reference | |

### s09b: why did even the oracle have "late" hours? (`s09b_late_recovery_check.py`, read-only)
- Classifies each extra cold hour by cause:
  - `A_cap_held`: today's cool S0 held the warm-up down (the v1 artifact);
  - `B_slow_warmup`: the warm-up started too late or is too slow;
  - `C_before_arrival`: people came during planned-empty hours (a planning miss);
  - `D_other`: should be 0.
- **On v1** (`out/s09_v1/s09b_late_hours.csv`): oracle 984 A / 319 B / 211 C; C2_rule 661 A / 243 B / 1,216 C. Most of the oracle's late hours were the artifact, which led to the v2 fixes.
- **On the final v2 output** (re-run 2026-11-24; totals match `s09_summary.csv` exactly: oracle 557, C2_rule 1,522):

  | Planner | A cap_held | B slow warm-up | C before arrival | median shortfall C |
  |---|---|---|---|---|
  | oracle | 22 (4 %) | 322 (58 %) | 213 (38 %) | 0.11 °C |
  | C2_rule | 38 (2.5 %) | 265 (17 %) | 1,219 (80 %) | 1.55 °C |

  - **A is almost gone** (oracle 984 → 22). On v2 output, A only means "S1 ≥ S0 earlier in the warm-up". The examples show rooms that were warmer than today and were then outpaced by today's jump at the arrival. That's real, not an artifact.
  - **B is the real warm-up limit:** the room heats at its measured speed (0.4–0.6 °C/h), while today's heating sometimes rises faster. Median shortfall is only about 0.2–0.3 °C.
  - **C for the oracle is night stays.** 234 of the oracle's 557 hours fall at 00–04 local. The oracle's arrival is the first 15-min stay from 05:00 (the s05b rule), so night stays fall in planned-empty hours. They are shallow (median 0.11 °C below the limit).
  - **C for C2_rule is the plan misses** (deep: median 1.55 °C), which is exactly what the safeguard removes.
- The run prints a harmless pandas deprecation warning (`inplace` in `DataFrame.drop`), raised inside the DuckDB → pandas conversion at line 48, not by our code.
- An earlier check run (before the final late-loop fix) had totals of 620 / 1,592. That file was overwritten by this re-run.

### Outputs (`analysis/sim/out/`)
- `s09_room_results.csv` (1,275 rows): one row per planner × tau_case × room:
  - planner, tau_case, room_id, family;
  - measured_hours, gap_s0, gap_s1, setback_hours, recovery_hours;
  - the edge-case counters above;
  - gap_s0/s1 for weekday, weekend, closure and xmas;
  - occupied_hours, occ_on_setback_h, occ_on_setback_plan_miss_h, occ_on_setback_late_h, occ_on_setback_days, extra_degree_h_below, and their `_any` twins;
  - saving_pct.
- `s09_summary.csv` (45 rows): one row per group (all / Elsys / RN2483) × planner × tau_case. It has saving_pct, the saving per day class and for Christmas, each day class's share of S0, the comfort sums, and occ_on_setback_share_pct.
- `s09_edge_report.csv` (15 rows): one row per planner × tau_case (table above).
- `s09_hourly_central.parquet` (1,581,425 rows): planner, room_id, hour_utc, temp_s1_c (4 decimals), mode (0 comfort, 1 setback, 2 recovery), for the central case.
- `s09b_late_hours.csv` (2,079 rows: one per extra cold hour of oracle + C2_rule, central τ, with its cause).
- `out/s09_v1/`: v1 copies of the summary, room results, hourly file and s09b.

### Not done yet (moved to s11)
Safeguard variants, as a sensitivity (agreed 2026-11-24). They run at central τ and the 16 °C floor only. All-day stays the main reference, chosen before the results:
- **off:** plan only;
- **all-day:** the current safeguard;
- **no-night:** stays before 05:00 local don't trigger (the same 05:00 rule as the s05b arrival definition);
- **hold:** heat only while occupied plus 2 h after the last stay.

## `llm_planner.py` and s10a: the fixed weekly LLM prompt (written 2026-11-23, run 2026-11-24)

**Why:** in the smoke test (`tools/README.md`), all three models copied the answer template (`heat|setback`) instead of choosing.

**Fix in `llm_planner.py`:**
- **Constrained output.** llama.cpp `-jf llm/plan_schema.json` forces the answer to be:
  - exactly 7 days in Mon–Sun order (`prefixItems` with a fixed `const` day per position);
  - each day `plan` ∈ {heat, setback};
  - `arrival_h` an integer 5–22 or null;
  - `confidence` ∈ {low, medium, high}.

  No extra text is possible.
- **Prompt content:**
  - a system text stating the goal and the two errors (setback while people come = comfort problem; heat while nobody comes = waste);
  - a compact history table (per weekday, the last 8 weeks: Y + arrival hour / N / ?);
  - the coming week's calendar (period, UNIVERSITY CLOSED, holiday or closure-day note);
  - observations marked as context, not rules.

  No answer template is shown.
- **Fixed call settings:** temperature 0, seed 42, reasoning off, context 2,048 (Hailo limit), ≤ 400 new tokens, single turn.
- **`parse_plan`:** keeps the last JSON block with 7 days in Mon–Sun order, else invalid (the simulation then falls back to the C2_rule plan).

**s10a (format test, not the comparison):**
- **Rooms**, picked by rule among rooms with ≥ 80 % known days: the room with a used-day share closest to 50 %, and the most-used room.
- **Weeks:** 2025-12-15, 2025-12-22 (Christmas closure) and 2026-01-12.
- **Models:** all three, so 18 calls.
- **History** comes from s05 (15-min stays), with no look-ahead. **Context** includes only the s06b Christmas 2024-25 observations, because that closure ended before these weeks.
- **Outputs:**
  - `s10a_prompt_test.csv`: model, room_id, week_start, day, valid, plan, arrival_h, confidence, actual_used, actual_arrival_h, wall_s;
  - `s10a_answers.jsonl`: the prompt, raw answer and timing per call.

### s10a run (2026-11-24)

**Fix 1: runner.** The first run was stopped after 3 calls, because every call failed after about 2 s with 0 tokens generated. The llama.cpp log said `Failed to initialize samplers: Unexpected empty grammar stack after accepting piece: <|im_start|>`.
- In b12359 the new chat-style `llama-cli.exe` pushes the chat-template token `<|im_start|>` through the JSON-schema grammar.
- `llm_planner.py` now uses **`llama-completion.exe`** (the classic runner, from the same approved b12359 download). It applies the grammar to the answer only.
- Flag changes:
  - `-rea off` → `--reasoning-budget 0`;
  - `--simple-io` → `--no-display-prompt`.
- The speeds are read from its `prompt eval time … tokens per second` / `eval time …` lines.
- Checked first with one call (`s10a_single_call_check.py`, writes nothing): valid JSON, 544 prompt + 242 answer tokens = 786 tokens (Hailo limit 2,048), 12.6 s.

**Fix 2: tighter schema.** The single-call check gave "heat" with `arrival_h` null. Each day now has exactly two allowed shapes (`anyOf`):
- `heat` + an integer hour 5–22;
- `setback` + null.

**Result** (all 18 calls valid; laptop CPU):

| Model | Valid calls | Wall s / call | Prompt tok/s | Gen tok/s | Days correct* | Occupied on setback* | Heated unused* | Arrival MAE* (h) | Confidence low / medium / high |
|---|---|---|---|---|---|---|---|---|---|
| Qwen2.5-1.5B | 6/6 | 13.0 | ≈ 215 | ≈ 28 | 0.52 | 0 | 10 | 3.75 | 34 / 0 / 8 |
| Qwen3-1.7B | 6/6 | 12.3 | ≈ 185 | ≈ 24 | 0.81 | 0 | 4 | 4.00 | 11 / 27 / 4 |
| Ternary-Bonsai-1.7B | 6/6 | 13.9 | ≈ 80 | ≈ 32 | 0.76 | 0 | 5 | 4.38 | 42 / 0 / 0 |

\* Scored on 21 known days per model only. 2 rooms × 3 weeks is far too small to rank the models.

**What it shows:**
- **The format works:** 100 % valid, well inside the token budget, about 12–14 s per room-week on the laptop CPU.
- **Only one room could be scored.** Room `0004A30B001F958F` (picked as "most used") has **no known days in any of the 3 test weeks** (`actual` = `???????`). The room rule only asked for ≥ 80 % known days over the season, not in these weeks. To be fixed in s10 (or s10a re-run): require known days in the chosen weeks.
- **Christmas closure week (all 7 days UNIVERSITY CLOSED, room unused all week):** no model planned all-setback.
  - Qwen2.5 heated Thu–Sun;
  - Qwen3 heated Tue–Fri;
  - Bonsai heated Mon–Wed.
  
  The C2 rule plans all 7 days as setback here. So the small models don't yet use the calendar the way the rule does.
- **Arrival hours are poorly read from the history table** (MAE about 4 h):
  - Bonsai gave 10 h on every heat day;
  - Qwen3 gave 9 h for Mon–Wed, where the history shows 15 h.
- **Weekends:** Qwen3 and Bonsai set back Sat/Sun in normal weeks. Qwen2.5 heated them.
- **The context line may mislead.** "Christmas closure 2024_25: 41 % of room-days in all rooms had a stay; median 23.0 h on those days": a 23-h median stay suggests always-on sensors, and it may push the models to heat.
- **Confidence is self-reported by the model and not calibrated:**
  - Bonsai always says "low";
  - Qwen2.5 says "low" even for Tuesday, which was used at 15 h in 8 of 8 weeks.

  It is not used by the controller.

### s10a run 2 (2026-11-24): improved prompt
Run 1's outputs are kept in `out/s10a_run1/`.

**Changes, each agreed before coding:**
- **P1 weekday summary:** per weekday, "used X of Y known open weeks; usual arrival H h (last 4 used weeks: …)". The usual arrival is the median of the last 4 used weeks (`weekday_summary`).
- **P2 confidence computed, not asked:** `confidence` is removed from the schema, and `day_confidence()` sets it afterwards:
  - low: < 4 known open weeks, < 60 % agreement, or a closed day on a weekday used ≥ half of the time;
  - high: ≥ 85 % agreement;
  - medium: otherwise.
- **P3 context line:** the 2024-25 "median 23 h" figure is dropped (inflated by always-"occupied" sensors). The line now gives the share of room-days with a stay and the share in the top-5 rooms.
- **P4 room pick:** rooms must also have ≥ 5 known days in each test week (72 candidates). The busy room is now `0004A30B002032B4`.
- **P5 (b) closed-day evidence:** the room's own use on past UNIVERSITY CLOSED days, before the week only. It is shown when the week has a closed day.
- **P7 closed days in the history:** shown as `C` and left out of the counts and the confidence. Run 1 counted the Christmas weeks as "not used".
- The C2_rule plan for the same room-weeks is scored as a reference. Token counts are logged. `--dry-run` prints the prompts only.

**Result** (all 18 calls valid; 42 known days per model):

| | Days correct | Occupied on setback | Heated unused | Arrival MAE (h) | Prompt + answer tokens | Wall s / call |
|---|---|---|---|---|---|---|
| C2_rule (ref) | 0.79 | 9 | 0 | 0.55 | – | – |
| Qwen2.5-1.5B | **0.88** | 3 | 2 | 0.19 | 835 + 192 | 12.1 |
| Qwen3-1.7B | 0.83 | 0 | 7 | 0.17 | 835 + 139 | 11.7 |
| Ternary-Bonsai-1.7B | 0.76 | 2 | 8 | 0.19 | 835 + 139 | 15.0 |

Run 1 for comparison: correct 0.52 / 0.81 / 0.76, arrival MAE 3.8 / 4.0 / 4.4 h.

**What it shows:**
- **Arrival hours are fixed by the summary:** MAE fell from about 4 h to about 0.2 h for all three models.
- **Tokens:** at most 895 + 192 = 1,087, inside the 2,048 Hailo budget. Dropping `confidence` cut the answer from ~240 to ~140–190 tokens.
- **Christmas week, mixed room (`A81758FFFE04857C`, unused all week, no past closed-day evidence):**
  - Qwen2.5 set back 6 of 7 days;
  - Bonsai set back 4;
  - Qwen3 only 3;
  - C2 set back all 7.
- **The "busy" room `0004A30B002032B4` is suspicious.** Its first stay is at 05 h on every day of the history, including weekends and 14 of 14 past closed days, and it is "used" on 94.7 % of its 337 known days. That is the always-"occupied" sensor pattern (b03), not real use.
  - The LLMs followed this evidence and heated it all Christmas week.
  - C2 set it back, which counts as 7 "occupied on setback" days for C2.
  - **So C2's 9 misses here mostly come from one doubtful sensor, and the LLM scores are flattered by it.**
- **Computed confidence works as intended:** "high" for days that repeat every week, and "low" for the Christmas days of the busy room (calendar vs history conflict).
- **Still too small to rank** (2 rooms × 3 weeks). The model choice is made in s10/s11 on all rooms and weeks.
- **Open point for s10:** how to treat always-"occupied" sensors, which make a room look used 24/7. Options:
  - flag them from the history (for example, first stay at 05 h on ≥ 90 % of days including weekends) and report them separately;
  - or leave them in and say so.

  Not decided: it affects both the planners and the comfort score.

## s05c: rooms that look "occupied around the clock" (profile + candidate flags, run 2026-11-24)
**Why:**
- The s10a "busy" room `0004A30B002032B4` had its first stay at 05 h on nearly every day, closed days included.
- b03 found a group of sensors that are "occupied" most nights.

Real 24/7 rooms can't be told apart from sensor behaviour (e.g. a PIR facing a heat source). So **nothing is removed or changed**. The user decided (2026-11-24) to **flag such rooms and report them apart**. This step only describes the rooms and counts the candidate rules; the rule is chosen afterwards.

**Method:**
- Per room, over all known data (train + test). That is fine because the flag is for reporting only, never a planner input.
- Hour-based: `night_occ_pct` (% of fully known hours 00–04 local with occupancy) and `all_hours_occ_pct`.
- Day-based (s05, heating seasons Oct–Mar):
  - `used_day_pct`;
  - `weekend_used_pct`;
  - `closed_used_pct` (UNIVERSITY CLOSED days, i.e. the Christmas closures; 14 or 28 known days);
  - `arrive_05_pct` (share of used days whose first 15-min stay starts in the 05 h).
- Candidate rules (counted, not applied):
  - **R1:** `arrive_05_pct` ≥ 90 and `weekend_used_pct` ≥ 90;
  - **R2:** `night_occ_pct` ≥ 50;
  - **R3:** `closed_used_pct` ≥ 90 with ≥ 5 known closed days.

**Results (90 rooms: 50 Elsys, 40 RN2483):**
- **Night occupancy** (median / 90th percentile / max): Elsys 0.3 / 16.8 / 53.0 %; RN2483 2.8 / 81.2 / 100 %. Most rooms are empty at night, and a group of RN2483 sensors is not.
- **Rooms per rule:** R1 4, R2 13, R3 10.
  - All three rules: 4 rooms. These are the 3 RN2483 sensors at 100 % (`…1FDEF2`, `…1FC68B`, `…1FFE27`, which stopped before the test months, b03) plus `…1FDF5F` (88.5 % of nights).
  - R2 and R3: 4 more rooms (`…1F958F`, `…2032B4`, `…1FFF1D`, `…201F01`).
  - R2 only: 5 rooms (`…201A5D`, `…203856`, `…1FCAC3`, `…201FF0`, Elsys `…041E34`).
  - R3 only: 2 rooms (Elsys `…041E32`, `…041E33`: 42–44 % of nights, all 14 closed days used).
  - **Union R2 ∪ R3: 15 rooms.**
- **Night % falls off gradually** (100, 100, 100, 88, 80, 74, 71, 71, 70, 67, 62, 56, 53 | 44, 42, 39, 28, 26, …). There is no clean gap, so any threshold is a choice.
- **The s10a test rooms:**
  - `0004A30B002032B4`: 74 % of nights, 100 % of closed days → R2 + R3, **not** R1 (arrive_05 83 %, weekends 81 %). So R1 alone is too narrow.
  - `A81758FFFE04857C`: 0 % of nights, 0 % of closed days → not flagged.
- **Display note:** in the terminal printout the rows of `…041E32` and `…041E33` overlapped (a line-wrap glitch). The CSV is correct.

**Proposed rule (to be confirmed):** flag = **R2 or R3** (15 rooms), i.e. occupied in ≥ 50 % of night hours, **or** used on ≥ 90 % of ≥ 5 known closed days.
- R1 misses the s10a room.
- R3 adds the two Elsys `…041E32/33` sensors from b03's list.
- Some of the 15 rooms have no plan or no data in the test season (e.g. `…201F01`, `…041E32/33/34` are among the 6 s09 rooms without a plan), so fewer rooms will matter in s09/s11.

## s09c: always-"occupied" rooms flagged and s09 reported apart (run 2026-11-24)
**Flag (user decision 2026-11-24):** `flag_always_occupied` = **R2 or R3** from s05c:
- R2: occupied in ≥ 50 % of fully known night hours (00–04 local);
- R3: used on ≥ 90 % of ≥ 5 known UNIVERSITY CLOSED days.

This flags **15 of 90 rooms** (12 RN2483, 3 Elsys `…041E32/33/34`), written to `out/room_flags.csv` with the rule and its evidence. Nothing is removed. The flag is a reporting split only, never a planner input.

**Method:** re-pools `s09_room_results.csv` with s09's formula (1 − Σgap_s1 / Σgap_s0, measured hours). There is no re-simulation. **Check:** re-pooling all rooms reproduces `s09_summary.csv` exactly (0.000 pp, 0 h difference).

**Results:**
- Only **7 of the 15 flagged rooms have measured test-season hours**. They hold **3.6 % of today's heat-loss measure**.

| Central τ | Main (72 unflagged rooms): saving % | Main: extra cold h (plan miss / late) | Main: share of occupied h | Flagged (7 rooms): saving % | Flagged: extra cold h (plan miss / late) |
|---|---|---|---|---|---|
| P0_start_only | 0.52 | 614 (0 / 614) | 0.74 % | 0.20 | 240 (0 / 240) |
| P3_no_calendar | 1.56 | 748 (206 / 542) | 0.91 % | 0.18 | 238 (22 / 216) |
| C2_rule | **3.02** | 1,054 (516 / 538) | 1.28 % | 1.65 | 468 (280 / 188) |
| oracle | 3.31 | 347 (0 / 347) | 0.42 % | 0.16 | 210 (0 / 210) |
| C2_safeguard | **2.68** | 776 (146 / 630) | 0.94 % | 0.00 | 0 |

- **Main saving %** (optimistic / central / pessimistic): C2_rule 3.38 / 3.02 / 2.35; oracle 3.75 / 3.31 / 2.45; C2_safeguard 3.06 / 2.68 / 2.04. Christmas closure (central): C2 12.5 %, C2_safeguard 10.4 %, oracle 10.1 %.

**What it shows:**
1. **The main results barely move.** Without the flagged rooms, the saving is slightly higher (C2 2.97 → 3.02 %), and C2 still reaches 91 % of the oracle.
2. **The flagged rooms produced a third of C2's cold hours** (468 of 1,522) and **35 % of its plan misses** (280 of 796) from just 3.6 % of the heat loss. Their sensors say "occupied" whenever a plan sets them back. In the main rooms, C2 has 1,054 extra cold hours (1.28 % of occupied hours).
3. **The safeguard neutralises these rooms by itself.** In the flagged rooms, C2_safeguard saves 0 % and causes 0 cold hours. The constant "presence" ends every setback at once, so the room is heated as today. All 776 safeguard cold hours are in the main rooms.
4. **The oracle saves almost nothing in flagged rooms** (0.16 %), because it trusts the sensor. So in these rooms any planner that "saves" only does so by ignoring the sensor. That can't be verified, which is why they are reported apart.
5. **Main reference for s10/s11:** C2_safeguard on unflagged rooms, **2.68 %** saving (central) with 776 extra cold hours (0.94 %). The flagged rooms get their own line. *(Superseded by the option A re-run below: 2.70 %, 773 h.)*

---

## Option A: full-year room-day history (s05d, re-run of s06 / s09 / s09c, 2026-11-24)

**Why.** `s05_room_days.csv` covers only October–March. Every planner looks back 8 weeks on the same weekday, so in the first test weeks (29 Sep to mid-Nov 2025) the look-back fell into the missing summer. The LLM prompt showed "?" there (the smoke test's prompt tokens rose from 549 to 836 as the history filled up), and the s06 rolling profile jumped back to March. **User decision: option A, full history.** Planning and scoring stay on the heating season. Only the look-back changes.

**Run:** `analysis/sim/run_option_a.ps1` in one terminal tab. It stops at the first failing step:
1. copies the old s06 outputs to `out/s06_v1_season_history/`, and the old s09, s09c and `room_flags.csv` to `out/s09_v2_season_history/`;
2. s05d;
3. s06;
4. s09 (0.3 min);
5. s09c;
6. deletes the 10 s10 smoke-test answers and their summary files (they were built with the old history);
7. `s10 --check`.

### s05d (`s05d_room_day_history.py`, new)
- **Method:** s05's arrival SQL, with **only the month filter removed** (and `split` carried from `occupancy_5min`). The definitions are unchanged: a 15-min stay = 3 consecutive occupied 5-min slots at or after 05:00, and an unknown slot breaks the run; unused = no stay and at least one known slot after 05:00.
- Nothing is filled or inferred. A day with no slot has no row.
- `occupied_before_5` is FALSE when no night slot is known. That is s05's own definition; the column is not used by any planner.
- **Guard:** on all **20,243** s05 days, all six columns and `split` are identical (**0 differences**). The allowed 31-March end-of-day case did not occur. There are 0 s05 days missing and 0 extra heating-season days.
- **Output:** 37,377 sensor-days, 90 sensors, 2024-08-01 to 2026-03-05.
- **Share of known days with a 15-min stay:** Aug 2025 **42.5 %** (summer holiday), Sep 2025 86.5 %, Jul 2025 59.6 %, Oct 2025 89.8 %.

### s06 change (`s06_unused_day_predictability.py`)
- **How the history is joined:** s05 rows are kept as they are (`in_s05` = TRUE), and s05d only **adds** days (outer merge; s05d values are used only where s05 has no row).
- **What reads the full year:** the look-back (lag 7, the 8-observation rolling share and arrival p20, C3's period rolling).
- **What stays heating-season only:** the P2 train profile (`in_s05` train days) and the scored test days (`in_s05` test days).
- **`gap_sum_day`:** filled with the room mean only on s05 days, as before. The new column `gap_sum_day_filled` marks those values. Added days keep it **empty**, and the run stops if one gets a value.
- **Check (stops on failure):** scored days and truth compared with `out/s06_v1_season_history/s06_day_predictions.csv`: 0 days only old, 0 only new, **0 differences** in used / arrival / gap_sum_day / split. Only the predictions changed.

**s06 scores, all rooms (before → after option A):**

| Predictor | Occupied-on-setback days | Recall | Value % of oracle (all) | Arrival MAE h |
|---|---|---|---|---|
| P1_last_week | 760 → 779 | 0.637 → 0.659 | 103.6 → 104.3 | 1.72 → 1.71 |
| P2_train_profile | 216 → 216 | 0.405 → 0.405 | 28.8 → 28.8 | 1.91 → 1.91 |
| P3_rolling_8wk | 110 → 151 | 0.444 → 0.448 | 29.5 → 30.3 | 1.65 → 1.61 |
| C2_closure_blocks | 324 → 365 | 0.782 → 0.786 | 120.4 → 121.2 | 1.65 → 1.61 |
| C3_period_profile_plus_blocks | 320 → 503 | 0.765 → 0.803 | 119.5 → 125.1 | 1.70 → 1.61 |

**Where the plans changed:**
- **C2:** only in the weeks of 29 Sep – 10 Nov 2025. Its occupied-on-setback days rose most in the first two weeks: 9 → 34 (week of 29 Sep) and 13 → 26 (week of 6 Oct). Cause: the look-back now contains the **August holiday weeks (42.5 % used)**, so a fixed "last 8 weeks" rule predicts empty rooms when teaching restarts. This is real behaviour of the rule, not a data error, and it is an exception a calendar-aware planner could handle.
- **C3:** its "break" class now learns spring break from summer-break days, giving 2 → 207 occupied-on-setback days in the spring-break week (23 Feb 2026). C3 is not simulated or used downstream; this is recorded only.

### s09 / s09c re-run: main = 72 unflagged rooms, central τ (before → after)

| Planner | Saving % | Extra cold h (plan miss / late) | Share of occupied h |
|---|---|---|---|
| P0_start_only | 0.52 → 0.52 | 614 → 614 | 0.74 % |
| P3_no_calendar | 1.56 → **1.63** | 748 → **887** (339 / 548) | 1.07 % |
| C2_rule | 3.02 → **3.10** | 1,054 → **1,193** (649 / 544) | 1.45 % |
| oracle | 3.31 → 3.31 | 347 → 347 | 0.42 % |
| **C2_safeguard** | 2.68 → **2.70** | 776 → **773** (151 / 622) | 0.94 % |

- **Main saving %** (optimistic / central / pessimistic): C2_rule 3.46 / 3.10 / 2.39; oracle 3.75 / 3.31 / 2.45; **C2_safeguard 3.08 / 2.70 / 2.06**. Christmas closure (central): C2 12.5 %, C2_safeguard 10.35 %, oracle 10.13 %.
- **Flagged (7 rooms):** C2_rule 1.62 % with 440 cold hours (258 / 182); C2_safeguard 0 / 0; oracle 0.16 %.
- **Flags:** unchanged (15 of 90), because s05c was not re-run and still profiles October–March. The s09c re-pooling check passed (0.000 pp, 0 h).

**What it shows:**
1. **The safeguard absorbs the early-October misses:** the main reference barely moves (2.68 → 2.70 %, 776 → 773 h).
2. **Without the safeguard, the rule gets worse on comfort** (+139 cold hours for C2, +139 for P3), because the summer holiday enters its look-back.
3. **New main reference for s10/s11:** C2_safeguard on the 72 unflagged rooms, **2.70 %** (central), **773** extra cold hours (0.94 %).

### s10 `--check` after option A
- **Prompts:** 4 of the 6 s10a prompts are identical. The 2 Christmas-week prompts (22 Dec 2025) differ **only in the closed-day evidence line**, because the history now includes the six spring 2025 closed days (18 Apr, 21 Apr, 5 May, 29 May, 30 May, 9 Jun, all Mon–Fri):
  - A81758FFFE04857C: "no evidence" → "used on 0 of 6 known days" (its data starts in Feb 2025, after the 2024 Christmas closure);
  - 0004A30B002032B4 (flagged): "14 of 14" → "20 of 20".
- **Check change (accepted by the user):** `--check` now accepts a difference only in that one line (same line count, all other lines identical) and prints the diff. Any other difference still stops. **Result: passed.**
- **Effect on s10:** all s10 prompts now use the full-year history, so the early test weeks show real August / September days instead of "?".

---

## s12: logistic-regression weekly planner (workflow step 1, run 2026-11-24)
**Why:** a cheap learned planner that gives an honest, checkable probability of use per room-day. It is small enough for a Thingy:53 or a Pi (10–11 weights). The LLM has to beat it.

**Versions:**
- **Fixed in advance:**
  - `LR_hist`: history only, no calendar (compare P3).
  - `LR_cal`: adds the confirmed closure blocks as a feature, and leaves past closed days out of the history (compare C2).
- **Post-hoc** (added after the first test results, user decision): `LR_cal_closure_posthoc` = LR_cal on normal days + C2's unchanged closure rule (set back on every closure-block day). Reason: LR_cal kept heating 61 % of closure-block days (median p = 0.55), because its closure weight is learned from very few closures. No setting was tuned and no new information is used.
- **Holiday / period features were drafted and removed** (user decision). They would overfit to one or two holidays of each kind, and one feature had been designed after seeing the test result. Calendar knowledge beyond closure blocks stays with the LLM.

**Method:**
- **Features**, all from days before the planning Monday: share of used days among the last 8 and the last 4 same weekdays, plus their known counts; last week's value, plus a missing flag; previous week's share, plus its known count; weekend. LR_cal also gets closure_block. Unknown days are never filled.
- **Training:** an L2-regularised logistic fit (numpy IRLS, λ = 1 on standardised features), refitted for each of the 23 test weeks on all known room-days before that Monday. All months are used (full-year history, option A): 25,669 → 37,041 rows.
- **Thresholds, fixed in advance:** heat if p ≥ 0.5 (main) or p ≥ 0.3 (`_t03`, comfort-first).
- **Arrival:** the 20th percentile of same-weekday arrivals in the last 8 weeks (fallback chain recorded in `arr_source`; 94.6 % come from the first source).
- **Check:** this script's history reproduces s06's truth on all 11,415 scored days (0 differences).

**Results, 72 main rooms, 10,931 scored test days (day level, before any hourly simulation):**

| Planner | Correct | Occupied on setback | Heated unused | Recall unused | Brier | ECE |
|---|---|---|---|---|---|---|
| P3_rolling_8wk | 86.8 % | 151 | 1,290 | 0.45 | 0.126 | 0.131 |
| C2_rule | 92.3 % | 339 | **500** | **0.79** | 0.085 | 0.111 |
| LR_hist | 86.3 % | 568 | 927 | 0.60 | 0.106 | **0.042** |
| LR_hist_t03 | 87.0 % | 330 | 1,092 | 0.53 | 0.106 | 0.042 |
| LR_cal | 86.7 % | 316 | 1,139 | 0.51 | 0.083 | 0.048 |
| LR_cal_t03 | 87.4 % | **130** | 1,247 | 0.47 | 0.083 | 0.048 |
| LR_cal_closure_posthoc | 91.3 % | 409 | 541 | 0.77 | **0.072** | 0.044 |
| **LR_cal_closure_posthoc_t03** | **92.5 %** | 241 | 582 | 0.75 | **0.072** | 0.044 |

- **Arrival MAE** is about 1.7 h for all (the same p20 rule). **Flagged rooms (7):** every planner heats almost every day (LR 99.6–100 % correct, C2 94.6 %).

**What it shows:**
1. **The probabilities are honest.** ECE 0.04–0.05 against 0.11–0.13 for the rules; for example, LR_cal days at 0.8–0.9 were used 88 % of the time. This is the measured confidence the controller needs.
2. **On normal days LR is better for comfort.** LR_cal_t03 has 42 wrong setbacks on non-closure days against C2's 140, and October 25 against 75: LR copes better with the summer look-back.
3. **Weak spot: closures.** The pre-registered LR_cal heats most closure-block days. The post-hoc combination fixes that.
4. **The post-hoc `_t03` is the best day-level planner:** 92.5 % correct, 29 % fewer occupied-on-setback days than C2 (241 vs 339), at 82 more heated-unused days (582 vs 500). It is labelled post-hoc everywhere.
5. **After Christmas (January),** every planner sets back rooms that are used again (LR_hist 400, LR_cal 198, C2 141), because the empty holiday weeks sit in the look-back. The presence safeguard is meant for this.
6. **Not yet known: the saving %.** That needs the hourly simulation (s09 plant + safeguard) of these plans, which is the next step.

---

## Time-series models: downloaded and installed (2026-11-24, user approval)
- **List and licenses:** `DOWNLOADS-timeseries.md` (version 3).
  - Kept: Chronos-2 (Apache-2.0), Chronos-2-small (Apache-2.0), TimesFM 2.5 transformers version (Apache-2.0).
  - Dropped: Timestral (revenue clause), TimesFM 3.0 / Moirai (non-commercial), TTM (needs Python < 3.14).
- **Packages** into `.venv`: `pip install torch==2.15.0 chronos-forecasting==2.3.2 transformers==5.24.0`. 35 packages installed successfully.
- **Weights** with `tools/download_ts_models.ps1` (curl, official repos, only `model.safetensors` + `config.json`). All three files have exactly the expected sizes:
  - `models/chronos-2/` 477,930,472 B;
  - `models/chronos-2-small/` 111,749,048 B;
  - `models/timesfm-2.5-200m-transformers/` 925,187,448 B.

### s12b: hourly simulation of the s12 plans (`s12b_simulate_logistic.py`, run 2026-11-24)
**Method:**
- s09 v2's plan-to-hours, safeguard and plant functions are copied with unchanged logic (s09 is not touched). Same constants, three τ cases, same scores.
- **12 LR runs:** 6 plans × without / with the presence safeguard (`_sg`).
- **Guards:** the s12 plans cover exactly s06's 11,415 test room-days. C2_rule, C2_safeguard and oracle are re-simulated and **reproduce `s09_room_results.csv` exactly** (765 rows, 0 difference in gap_s1 and in cold hours).

**Results, main = 72 unflagged rooms, central τ** (saving % optimistic / central / pessimistic in brackets):

| Planner | Saving % | Christmas closure saving | Extra cold occupied h (plan miss / late) | Share of occupied h |
|---|---|---|---|---|
| C2_rule | 3.10 (3.46 / 2.39) | 12.5 % | 1,193 (649 / 544) | 1.45 % |
| **C2_safeguard (reference)** | **2.70** (3.08 / 2.06) | 10.4 % | **773** (151 / 622) | 0.94 % |
| oracle | 3.31 (3.75 / 2.45) | 10.1 % | 347 (0 / 347) | 0.42 % |
| LR_hist | 2.98 | 5.7 % | 2,266 (1,728 / 538) | 2.75 % |
| LR_hist_sg | 2.15 | 5.2 % | 991 (433 / 558) | 1.20 % |
| LR_hist_t03_sg | 1.89 | 4.1 % | 829 (258 / 571) | 1.00 % |
| LR_cal_sg | 1.74 | 3.2 % | 802 (221 / 581) | 0.97 % |
| LR_cal_t03 | 1.65 | 3.0 % | 781 (228 / 553) | 0.95 % |
| LR_cal_t03_sg | 1.57 (1.89 / 1.09) | 2.5 % | **707** (73 / 634) | 0.86 % |
| LR_cal_closure_posthoc *(post-hoc)* | 3.17 (3.53 / 2.46) | 12.5 % | 1,551 (999 / 552) | 1.88 % |
| LR_cal_closure_posthoc_sg *(post-hoc)* | 2.67 (3.04 / 2.04) | 10.3 % | 847 (266 / 581) | 1.03 % |
| LR_cal_closure_posthoc_t03 *(post-hoc)* | 2.90 (3.22 / 2.29) | 12.5 % | 986 (434 / 552) | 1.19 % |
| **LR_cal_closure_posthoc_t03_sg** *(post-hoc)* | **2.61** (2.96 / 2.00) | 10.3 % | **762** (127 / 635) | 0.92 % |

**Flagged rooms (7):** every planner with the safeguard gives 0 % / 0 h. Without it, LR_hist / LR_cal save 0.16–0.24 % (210–212 h, mostly late), and the post-hoc version equals C2 (1.62 %, 440 h).

**What it shows:**
1. **The pre-registered LR planners do not beat the C2 reference on energy.** They miss the closure weeks (Christmas saving 2.5–5.7 % against 10.4 %), so they save 1.6–2.2 % with the safeguard against 2.70 %. The comfort-first `LR_cal_t03_sg` has the fewest cold hours of all real planners (707), but at 1.1 pp less saving.
2. **The post-hoc LR + closure rule (t03, safeguard) roughly ties the reference:** 2.61 % / 762 h against 2.70 % / 773 h. The 29 % fewer wrong setback days at day level (s12) shrink to 24 fewer plan-miss hours (127 vs 151), because the safeguard already ends most wrong setbacks on the day.
3. **Late warm-up is now the bigger comfort cost:** 550–635 extra cold hours for every planner (347 even for the oracle) against 73–266 from plan misses. Late hours come from the arrival estimate (the same 20th-percentile rule in all planners) and the warm-up model, not from the heat / setback choice. **The next lever for comfort is a better arrival prediction,** for any planner including the LLM.
4. **The logistic model's real contribution is the honest probability** (s12: ECE 0.04–0.05). Energy and comfort are about the same as the rules once the closure rule and the safeguard are in place.
5. **Main reference stays C2_safeguard (2.70 %, 773 h).** The post-hoc result is reported as post-hoc and cannot replace a pre-registered reference.

---

## s10: full LLM planner run (started 2026-11-24; finished 2026-11-25, results in "s10 final + s10b results" below)
**What it does:** the weekly LLM planner of the design, replayed over the test winter. For every room and every planning Monday, one call:
- **Scope:** 79 rooms (72 unflagged first, then the 7 flagged rooms) × 23 Mondays (2025-09-29 → 2026-03-02) = **1,817 calls per model**.
- **Prompt:** the s10a run 2 prompt (`llm_planner.py`), built by `llm_inputs.py` from data before that Monday only (no look-ahead). It contains:
  - the per-weekday summary of the last 8 weeks (e.g. "used 7 of 8 weeks, usual arrival 09 h"; closure days marked "C" and not counted);
  - the room's record on past university-closed days (full-year history since option A);
  - the calendar of the coming week. Calendar knowledge beyond the closure blocks is given only to the LLM, never to the rule or learned planners.
- **Answer:** JSON, 7 days, each "heat" with an arrival hour 05–22 or "setback" with none. Confidence is computed from the history, not asked.
- **Engine:** llama.cpp `llama-completion` on the laptop **CPU** (not the GPU, user decision), quantised GGUF models.
- **Invalid answer, error or timeout:** that week falls back to the C2_rule plan; counted and reported.
- **Resumable:** every call is appended to `out/s10/answers_<model>.jsonl` at once; a re-start skips the room-weeks already done.
- **After each model run** (and with `--summary`): `plans_<model>.csv`, `s10_day_predictions.csv` and `s10_summary.csv` (valid %, fallback %, time and tokens per call, tokens over the 2,048 Hailo budget, day scores with C2_rule on the same room-days).

**Models, in this order:** Qwen2.5-1.5B (Q4_K_M), Qwen3-1.7B (Q4_K_M), Ternary-Bonsai-1.7B (Q2_0).

**Progress so far (Qwen2.5, started 2026-11-24 about 17:00):** all first 25 answers valid, 13.4–15.1 s per call, 828–925 prompt + 191–197 generated tokens. About 7 h per model, so the three models end around the afternoon of 2026-11-25.

**Not in this step:** the hourly simulation of the LLM plans (saving %, comfort) → next step (s12b style, with the s09 reproduction guard), compared as LLM + safeguard against C2_safeguard (2.70 %, 773 h).

Small doc fix: the s10 docstring said 1,698 calls per model; corrected to 1,817 (79 × 23), the number the run prints.

## s13: time-series planners, zero-shot (written 2026-11-24; results in "s13 results" and "s13 v2" below)
**Why:** do pretrained forecasters plan rooms better than C2, the logistic model and the LLM? They forecast **hourly** occupancy, so they also give an arrival hour, the comfort lever found in s12b. Zero-shot: the models are not fitted to our data.

**Versions** (all Apache-2.0, CPU only):

| Version | Model | Extra input |
|---|---|---|
| `chronos2` | Chronos-2 (120M) | none |
| `chronos2_cal` | Chronos-2 | closure blocks, past + known future (0/1 per hour) |
| `chronos2s` | Chronos-2-small (28M) | none |
| `chronos2s_cal` | Chronos-2-small | closure blocks |
| `timesfm25` | TimesFM 2.5 (200M, transformers version) | none (no covariates in this version) |

The closure covariate is exactly the calendar information C2 and LR_cal get, nothing more (user rule). The script stops if its closure blocks differ from s06's.

**Input per room and Monday (no look-ahead):**
- **Target:** hourly occupied share = occupied 5-min slots / known slots (`occupancy_hourly.parquet`, Elsys + RN2483; room = max over its sensors) on a regular local-hour grid. Unknown hours stay NaN; nothing is written back to the data.
- **Context:** the 1,344 h (8 weeks) before Monday 00:00, the same look-back as the other planners. Chronos-2 masks unknown hours itself. **TimesFM cannot read gaps**, so for TimesFM only, leading unknown hours are cut and inner gaps are filled linearly just before the call (a model-input step, never saved).
- **Horizon:** 168 h. Chronos-2 in one call; TimesFM in 128 h + 40 h (its median is appended to the context for the second part).

**From forecast to plan** (rules fixed in advance, no tuning on test data):
- stay hour = occupied share ≥ 0.25 (15 min, the s05 stay);
- P(stay) per hour from the forecast quantiles (Chronos-2: 21 levels; TimesFM: 9), linear between levels;
- p_used for a day = the highest hourly P between 05 and 23 h;
- heat if p_used ≥ 0.5 (main) or ≥ 0.3 (`_t03`), as in s12;
- arrival = first hour from 05 with P ≥ 0.3. No such hour → the simulation uses the P3 arrival, as s09 does;
- a room with no known hour in its 8 weeks gets no forecast, is planned "heat", and is counted (`no_forecast`).

**Scores:** the s12 day scores and calibration (Brier, ECE, 10 bins) on the s06 scored test days, main and flagged rooms apart, with P3, C2 and LR_cal alongside; arrival error. **CPU time** per weekly batch and per room is stored for each model (basis for the Pi estimate), with a note of whether s10 was running.

**Options:** `--only <versions>`, `--weeks N` (smoke test), `--note "<text>"`.

**Status:** written and syntax-checked. At first it was queued after the three LLM runs; on the user's request it was moved first (chain v2, started 19:22, with the s10 run paused so the CPU is free and the timing is clean). First timing: Chronos-2 loads in 6.3 s (10 torch threads) and forecasts 79 rooms × 168 h in 6.2 s per week. The energy simulation of these plans will be s13b.

## Overnight chain: `run_overnight.py`

### Version 2 (started 2026-11-24 19:22, user request: time-series models first)
- **Pause:** the waiting v1 chain was stopped first (so it could not restart Qwen2.5), then the Qwen2.5 run with Ctrl-C at **645 of 1,817** room-weeks.
- **Check after the pause:** `answers_qwen25.jsonl` has 645 lines, all complete JSON, all valid, 645 unique room-weeks (no half-written line); no llama process left running. The call in progress at the stop (one room-week) was not saved and will be redone.
- **New order:** s13 (`--note "s10 paused, CPU free"`) → s10 Qwen2.5 (resumes at 646) → Qwen3 → Bonsai → s10 `--summary`. No waiting step any more.
- A failing step is logged and the chain goes on, so an s13 error does not cost the LLM night.
- **Restart:** `run_overnight.py` re-runs everything still missing, s13 included (about 30 min, same result); `run_overnight.py --skip-s13` restarts only the LLM part.
- **Expected end:** the LLMs need about 30–45 min more than in v1, so mid-to-late afternoon of 2026-11-25.

### Version 1 (started 2026-11-24 17:16, replaced by v2 at 19:22)
- **Why Python:** Windows blocks `.ps1` scripts on this laptop. That setting was left as it is; the first `.ps1` version was deleted and the chain was rewritten in Python.
- **Steps:**
  1. wait (checked every 60 s) until the Qwen2.5 run already going in another tab has finished; it is not touched;
  2. s10 Qwen2.5 again: it resumes, so it only does missing room-weeks (normally 0), a completeness check;
  3. s10 Qwen3-1.7B;
  4. s10 Ternary-Bonsai-1.7B;
  5. s10 `--summary` (all models, from the logs, no LLM calls);
  6. s13 with `--note "after s10, CPU free"`.
- A failing step is logged and the chain goes on. All output is also appended to `out/overnight_log.txt`.
- While running it asks Windows not to sleep (a per-process request, no setting changed). The laptop must stay plugged in with the lid open.
- **If it stops:** run `run_overnight.py` again; every LLM run continues where it stopped.

## s13 results (run 2026-11-24 19:22–19:40, chain v2, CPU free)
**Run:** all 5 versions × 23 weeks in 17.5 min. Every scored day had a forecast (`no_forecast` = 0 for all versions).

**CPU time per weekly batch** (79 rooms × 168 h, laptop CPU, 10 torch threads):

| Version | Per week | Per room |
|---|---|---|
| chronos2s | 1.7 s | 0.02 s |
| chronos2s_cal | 3.2 s | 0.04 s |
| chronos2 | 6.1 s | 0.08 s |
| chronos2_cal | 11.9 s | 0.16 s |
| timesfm25 | 21.7 s | 0.28 s |

For comparison, one LLM answer (one room-week) takes about 12 s.

**Day scores, main = 72 unflagged rooms, 10,931 known days:**

| Planner | Correct % | Occupied on setback | Heated unused | Arrival MAE h | Late > 0.5 h |
|---|---|---|---|---|---|
| P3_rolling_8wk | 86.8 | 151 | 1,290 | 1.70 | 17.2 % |
| **C2_rule** | **92.3** | 339 | **500** | 1.70 | 17.1 % |
| LR_cal | 86.7 | 316 | 1,139 | 1.71 | 17.2 % |
| chronos2 / _t03 | 85.4 / 87.8 | 927 / 346 | 673 / 989 | 1.65 / 1.67 | 17.1 / 18.7 % |
| chronos2_cal / _t03 | 87.2 / 90.0 | 866 / **290** | 536 / 799 | 1.64 / 1.65 | 16.0 / 17.3 % |
| chronos2s / _t03 | 84.7 / 87.5 | 908 / 442 | 762 / 925 | 1.58 / 1.61 | 19.6 / 21.0 % |
| chronos2s_cal / _t03 | 88.2 / 90.2 | 761 / 326 | 531 / 747 | 1.60 / 1.62 | 19.0 / 20.1 % |
| timesfm25 / _t03 | 84.0 / 86.0 | 955 / 637 | 793 / 894 | 1.64 / 1.66 | 17.2 / 18.9 % |

**Probability quality, main rooms:** Brier / ECE are chronos2s_cal 0.092 / 0.091, chronos2_cal 0.099 / 0.107, chronos2 0.107 / 0.092, chronos2s 0.113 / 0.096, timesfm25 0.130 / 0.114. For comparison: C2 0.085 / 0.111, LR_cal 0.083 / 0.048, P3 0.126 / 0.131.

**Flagged rooms (7, 484 days):** every time-series version heats every day (100 % correct, 0 occupied on setback); C2 has 26 occupied-on-setback days there.

**What it shows:**
1. **Zero-shot time-series planners do not beat C2 on the heat / setback choice.** The best, `chronos2_cal_t03` and `chronos2s_cal_t03` (90.0–90.2 % correct, 290–326 occupied on setback), have about C2's wrong setbacks but 300 more heated-unused days.
2. **The closure input helps every Chronos version** (fewer errors of both kinds), and **the small model is as good as the large one.** That is the Pi-friendly result: 0.02–0.04 s per room-week.
3. **The probabilities are systematically too low** (e.g. chronos2_cal days given 0.35 were used 62 % of the time). This is built in: p_used = the highest single-hour P(stay), a lower bound of P(day used). That is why 0.3 works better than 0.5. Recalibrating it now would be post-hoc tuning, so it is not done.
4. **TimesFM's probabilities are almost all 0 or 1** (1,664 days at P = 0 were used 22 % of the time): its quantile spread is very narrow for this data. It is the weakest version. Not investigated further; the gap fill (TimesFM only) may play a part.
5. **The arrival estimate is not clearly better:** MAE 1.58–1.67 h against 1.70 h for the 20th-percentile rule, with the same or a larger share of late arrivals (16–21 %). The hoped-for comfort lever is not there at day level; the hourly simulation (s13b) will show its effect on late warm-up hours.

## s13 v2: full-year look-back + calibration (written 2026-11-24, run 20:08–23:06; results below)
Script: `s13v2_timeseries_planner.py`; outputs in `out/s13v2/` (v1 outputs untouched). All changes are fixed before any v2 result:
1. **Look-back 8,192 h (about 49 weeks)** instead of 1,344 h, the Chronos-2 maximum (TimesFM gets the same). Early-October forecasts then also see last October. Before the data starts the context is unknown (NaN), never filled.
2. **Platt calibration** of the day probability: P = sigmoid(a + b·logit(p_raw)), refitted for every Monday and version on the known room-days of weeks forecast **before** that Monday. All rooms are pooled, with no room flag and no calendar. The fit is s12's L2 logistic fit. The models also forecast 17 warm-up Mondays (2025-06-02 → 2025-09-22) that are only used for calibration, never scored. A guard stops the script if any calibration row is on or after the Monday. The thresholds 0.5 / 0.3 now apply to the calibrated probability.
3. **Hybrid `C2+<version>_arr`** (improvement option 5, defined before the v2 results): C2's heat / setback, the time-series arrival hour (none → P3 arrival). At day level only the arrival scores change; the comfort effect needs s13b.
4. **TimesFM drop rule:** timesfm25 is kept only if its v2 calibrated Brier is lower than its v1 Brier (0.130) **and** not higher than chronos2s v2 (same information, 7–10× faster). The script prints KEEP or DROP.

Unchanged from v1: the target, the stay rule, the arrival rule, the closure covariate, the scored days and the scores. Truth for the calibration: s05d with the s06 / s12 room rules, checked against s06 on every scored day. Options: `--only`, `--test-weeks N` (smoke test), `--note`.

### s13 v2 run, chain v3 and the follow-up chain (2026-11-24 evening)
- **Chain v3 (user request: s13 v2 before the LLMs):** the chain v2 was paused during Qwen2.5 at **780 of 1,817** room-weeks. Check after the pause: 780 lines, all complete JSON, all valid, no duplicates, no process left. `run_overnight.py` step 1 is now s13 v2 (v1 is done); the LLM steps resume after it. Started 20:08.
- **s13 v2 timing so far:** the first week of Chronos-2 took 109 s (one-off start-up), the following weeks about 31 s, about 5× v1 for 6× the context. Estimate for all 5 versions × 40 weeks: about 2.5–3 h (TimesFM the least certain).
- **Forecast cache** added to `s13v2_timeseries_planner.py` (20:15; the running process started before it and does not use it): after each version, its raw forecasts and timing are saved (`forecast_<v>.csv`, `timing_<v>.csv`); a later run loads a version whose forecasts cover all its Mondays instead of re-running it. The calibration and the scores are always recomputed.

### s13 v2 and s13b results (read 2026-11-25; main = 72 unflagged rooms, 10,931 scored days, central τ)
Run: s13 v2 20:08–23:06 (2 h 58 min), s13b 23:06–23:07. **s13b guard passed:** C2_rule, C2_safeguard and oracle reproduce `s09_room_results` exactly (765 rows, 0 differences). No scored day without a forecast.

**Day level (s13 v2).** Calibration fixed the probabilities, but the day decisions are still worse than C2.
| | correct % | occupied on setback days | heated unused days | Brier |
|---|---|---|---|---|
| C2_rule | 92.3 | 339 | 500 | 0.085 |
| LR_cal (s12) | 86.7 | 316 | 1,139 | 0.083 |
| chronos2s_cal (v2, P ≥ 0.5) | 91.3 | 162 | 793 | **0.070** |
| chronos2s_cal_t03 (v2) | 90.1 | 103 | 979 | |
| chronos2_cal (v2) | 89.8 | 155 | 961 | 0.079 |
| chronos2s_cal_t03 (v1, for comparison) | 90.2 | 326 | 747 | 0.092 |
- Calibration removed the systematic under-estimate (ECE 0.09–0.12 raw → 0.02–0.04). The longer look-back on its own also helped (raw Brier chronos2s_cal 0.092 → 0.084).
- chronos2s_cal v2 has the best probability of any planner (Brier 0.070). It misses half as many used days as C2 (162 vs 339) but heats 293 more unused days.
- The small model stays as good as the large one and is 3.7× faster.
- **TimesFM: DROP** by the rule fixed in advance (v2 Brier 0.102 < v1 0.130, but > chronos2s v2 0.089). Its probabilities are still nearly 0/1 (`_t03` = `_t05` exactly), and it took 148 s per week vs 8.8 s for chronos2s.
- Timing per weekly batch of 79 rooms at an 8,192 h look-back: chronos2s 8.8 s, chronos2s_cal 16.9 s, chronos2 32.6 s, chronos2_cal 59.8 s, timesfm25 148 s.

**Hourly level (s13b), with the presence safeguard.** Reference C2_safeguard: 2.70 % (central; optimistic 3.08, pessimistic 2.06), 773 extra cold occupied hours (151 plan miss + 622 late).
| planner | saving % | cold h | plan miss h | late h | Christmas-closure saving % |
|---|---|---|---|---|---|
| C2_safeguard (reference) | 2.70 | 773 | 151 | 622 | 10.35 |
| C2+chronos2s_arr_sg (hybrid) | 2.90 | 1,354 | 151 | 1,203 | 10.35 |
| C2+chronos2_cal_arr_sg (hybrid) | 2.84 | 1,099 | 151 | 948 | 10.35 |
| C2+timesfm25_arr_sg (hybrid) | 2.80 | 959 | 151 | 808 | 10.35 |
| TS_chronos2s_cal_sg | 2.37 | 1,218 | 110 | 1,108 | 6.71 |
| TS_chronos2_cal_sg | 2.16 | 1,065 | 93 | 972 | 5.34 |
| TS_chronos2s_cal_t03_sg | 2.10 | 1,159 | 53 | 1,106 | 5.03 |
| TS_chronos2_cal_t03_sg | 1.92 | 1,032 | 49 | 983 | 3.79 |
- **No time-series planner beats the reference on both saving and comfort.** Every TS planner has a lower saving and more cold hours. Without the safeguard the picture is the same (best TS 2.56 % / 1,428 h vs C2_rule 3.10 % / 1,193 h).
- **Why the saving is lower:** the TS planners heat more unused days and save much less in the Christmas closure (4–7 % vs C2's 10–12.5 %). C2's closure rule is a calendar fact; the forecast only sees the closure covariate and history.
- **Why the comfort is worse despite fewer missed days:** plan-miss hours are lower than C2 (49–110 vs 151), but late hours are much higher (950–1,200 vs 622). The TS arrival hour is closer on average (MAE 1.61–1.66 h vs 1.70 h) but less often early: early median 1.5 h vs 1.63 h, late share 0.19–0.21 vs 0.17 for chronos2s. A late warm-up costs cold occupied hours, while an early one only costs a little energy, so a smaller symmetric error does not help.
- **The hybrid (option 5)** shows this on its own: it has the same days as C2 (plan miss 151 in every hybrid), and only the arrival hour changes. It gains 0.10–0.20 pp saving for 186–581 extra cold hours, all "late". This is a trade-off along the arrival-time axis, not a better plan. The same direction could be reached by starting C2's warm-up later, which is not tested.
- Flagged rooms (7): every TS planner without the safeguard equals the oracle (0.16 %, 210 h); with the safeguard 0 % / 0 h, as for C2_safeguard.
- Status: all s13 v2 planners are a **revision** (settings chosen after the v1 test results), and the hybrids are defined before the v2 results. Since none beats the reference, the open question of which one to pre-declare does not change the conclusion.

## `simulate_plans.py`: shared hourly simulation (s13b, s10b; written 2026-11-24)
- **Built from s12b's text by a small script,** so the copied s09 v2 parts (day_plans, take, hourly_empty, apply_safeguard, simulate, the room loop and the s09 guard) are character-identical; same constants, τ cases and scores.
- **`--source s13v2` (= s13b):** for each time-series version v: `TS_v`, `TS_v_t03` and the hybrid `C2+v_arr`, each without and with the safeguard (`_sg`).
- **`--source s10` (= s10b):** `LLM_<key>` per model, without and with the safeguard.
- **Guards:** a plan for every s06 test room-day (stops on a partial LLM run); C2_rule, C2_safeguard and oracle must reproduce `s09_room_results.csv` exactly.
- Outputs `<step>_room_results.csv`, `<step>_summary_split.csv` next to the source's plans.

## s15: comparison of all simulated planners (`s15_compare_planners.py`, written 2026-11-24)
- Reads the finished summaries of s09c, s12b, s13b, s10b and, since 2026-11-25/26, s16, s17, s18b and s19b (main = 72 unflagged rooms). It skips those not run yet, and computes nothing new except the difference to C2_safeguard.
- Labels how much each planner was shaped after seeing test-season results:
  - reference / baseline;
  - pre-registered;
  - post-hoc: s12 LR + closure rule, and s19b `VT10adw` (the adaptive fix);
  - revision (s13 v2);
  - hybrid (C2 + time-series arrival);
  - sensitivity (s16);
  - upper bound (s17);
  - tuned 2024-25 (s18b, s19b).
- s19b's re-run of the s18b comparison row is not listed twice.
- Two tables: with the safeguard (the design) and without (planner quality alone). Output `out/s15_planner_comparison.csv`.
- **Test on s09c + s12b:** reproduces the known numbers (C2_safeguard 2.70 % / 773 h; post-hoc LR t03_sg 2.61 % / 762 h; oracle 3.31 % / 347 h).

## Follow-up chain: `run_followups.py` (started 2026-11-24 20:15, user request: all results together tomorrow)
- Runs next to the overnight chain:
  1. waits until s13 v2 has finished → s13b → s15;
  2. waits until the overnight chain (Qwen2.5 rest, Qwen3, Bonsai, s10 summary) has finished → s10b → s15 (final table).
- s13b runs alongside the LLM for a few minutes, which slows the LLM slightly in that time (its per-call timing in those minutes is a little high).
- A step starts only if its input was written after the script started; a failing step is logged and the chain goes on. Log `out/followups_log.txt`; asks Windows not to sleep.
- **Expected:** s13b and the first s15 around 23:00 tonight; s10b and the final s15 after the LLMs, around the evening of 2026-11-25.

### Stop on 2026-11-25 09:39 and restart
- **What happened:** the overnight chain and the follow-up chain both stopped at 09:39, during Bonsai at 278 of 1,817 room-weeks. There was no Windows restart or sleep. The Windows event log shows the Claude desktop app being re-activated at 09:39 (most likely an app update), which closed its Terminal panel tabs and the processes in them.
- **Data check after the stop:** Qwen2.5 and Qwen3 complete (1,817 each). Bonsai 278 lines, all parse, all valid, unique. s13 v2, s13b and the first s15 were already done.
- **Restart (10:15, user request "restart bonsai first"):** `s10_llm_planner.py --model Ternary-Bonsai-1.7B` on its own in a Terminal panel tab (no chain). It resumed at room-week 279 (room 0004A30B001FE21C, 2025-10-13), about 15 s per call, about 6.5 h left. Its output is not in `overnight_log.txt`; the answers go to `answers_bonsai.jsonl` as before.
- **Still to start after Bonsai:** `s10_llm_planner.py --summary`, then s10b (`simulate_plans.py --source s10`), s16 and the final s15.
- **`run_rest.py` (written 10:30, user request):** one chain for all of it: Bonsai (resume) → s10 summary → s10b → s16 → s15. It is meant for the user's **own PowerShell window**, outside the Claude app, so an app update cannot stop it.
  - It refuses to start while another `s10_llm_planner.py` runs, which would put duplicate answers in the same file. The check was tested: it finds the running Bonsai.
  - A failing step is logged and the chain goes on. The log is `out/rest_log.txt`, and the script asks Windows not to sleep.
  - It is safe to re-run: Bonsai resumes, and the other steps are recomputed. s10b stops itself if any LLM plan is missing.

### s10 interim results: Qwen2.5 and Qwen3 finished (read 2026-11-25; Bonsai still running)
Day level, main = 72 unflagged rooms, 10,931 known test days (from the summary each run printed; no hourly simulation yet, that is s10b).
| planner | correct % | occupied on setback days | heated unused days | arrival MAE h |
|---|---|---|---|---|
| C2_rule | 92.3 | 339 | 500 | 1.69 |
| chronos2s_cal (s13 v2, for comparison) | 91.3 | 162 | 793 | 1.62 |
| Qwen2.5-1.5B | 83.9 | 776 | 988 | 1.55 |
| Qwen3-1.7B | 80.8 | 490 | 1,613 | 1.59 |
- Both LLMs are worse than C2 on **both** error types: more used days planned as setback, and more unused days heated. They are also worse than the calibrated time-series model on both.
- The arrival error is slightly smaller (1.55–1.59 h vs 1.69 h). s13b showed that a smaller average arrival error can still mean more late (cold) hours, so this needs s10b.
- Flagged rooms: Qwen2.5 11 and Qwen3 3 occupied-on-setback days vs C2's 26. With the safeguard, C2 already gets 0 here.
- All 1,817 calls valid for both models (no fallback days). Qwen2.5 12.2 s per call, 6.2 h in total; Qwen3 11.6 s, 5.8 h.

### s10 final + s10b results (run_rest.py, 2026-11-25 10:12–16:53; no failures, all 1,817 calls valid per model)
- **Bonsai (day level, main):** 79.5 % correct, 1,064 occupied-on-setback days, 1,175 heated unused days, arrival MAE 1.56 h. That is worse than C2 (92.3 / 339 / 500) on both error types, like Qwen2.5 and Qwen3. Bonsai took 15.8 s per call, 7.9 h in total (Qwen: about 12 s, 6 h).
- **s10b guard passed** (C2_rule, C2_safeguard and oracle reproduce s09 exactly).

| planner (main, central τ) | saving % | cold h | plan miss h | late h | Christmas closure saving % |
|---|---|---|---|---|---|
| C2_safeguard (reference) | 2.70 | 773 | 151 | 622 | 10.35 |
| LLM_qwen25_sg | 2.03 | 1,409 | 348 | 1,061 | 5.71 |
| LLM_bonsai_sg | 1.75 | 1,566 | 613 | 953 | 2.79 |
| LLM_qwen3_sg | 1.26 | 1,178 | 181 | 997 | 1.98 |
| LLM_qwen25 (no safeguard) | 2.89 | 3,449 | 2,456 | 993 | 6.79 |
| LLM_bonsai (no safeguard) | 2.65 | 4,659 | 3,746 | 913 | 3.24 |

- **No LLM beats the reference on either axis.** With the safeguard, every LLM saves less and has more cold hours. These planners were pre-registered (prompt fixed before the full run), so this is a fair test.
- **The LLMs barely use the closure calendar** they were given: Christmas-closure saving is 2–7 % vs C2's 10–12.5 %. That is the main reason for the lower saving.
- Late hours (950–1,060) are higher than C2's 622, although the arrival MAE is smaller, the same pattern as the time-series models.
- Flagged rooms: 0 % / 0 h for every LLM with the safeguard (as for C2_safeguard).

## s16: C2 with its own arrival shifted (`s16_c2_arrival_shift.py`, written and run 2026-11-25)
**Result (run 16:53, guard passed; C2 arrivals are mostly non-integer (9,843 of 11,415), none clipped):**

| planner (main, central τ, with safeguard) | saving % | cold h | plan miss h | late h |
|---|---|---|---|---|
| C2_arr−1h_sg | 2.54 | **335** | 151 | 184 |
| C2_safeguard (shift 0) | 2.70 | 773 | 151 | 622 |
| C2_arr+1h_sg | 2.96 | 1,736 | 151 | 1,585 |
| C2_arr+2h_sg | 3.19 | 2,723 | 151 | 2,572 |
| oracle (no safeguard), for scale | 3.31 | 347 | 0 | 347 |

- **Hybrids vs this curve:** the hybrids lie on or slightly above the shifted-C2 curve. Each extra cold hour costs 0.00027 pp (0 → +1 h chord) to 0.00037 pp (−1 → 0 h) of saving.
  - chronos2s: +0.20 pp for +581 h, where the curve gives 0.16–0.21;
  - chronos2_cal: +0.14 pp for +326 h, curve 0.09–0.12;
  - timesfm25: +0.10 pp for +186 h, curve 0.05–0.07.
  - So the forecast arrival carries a little information beyond "start later", worth at most a few hundredths of a percentage point. **The hybrid gain is mostly a later warm-up start.**
- **Bigger finding: one hour earlier.** Starting C2's warm-up one hour earlier cuts the extra cold hours from 773 to 335 (−57 %, about the oracle's 347) for −0.16 pp saving. The curve is steep on the comfort side: late hours fall 622 → 184.
  - **Caveat:** this is a post-hoc sensitivity on the test season (status "sensitivity"), not a new reference. A shift (or a different arrival percentile) has to be chosen on non-test data before it can be used. That belongs in s11.
- Flagged rooms: 0 % / 0 h with the safeguard for every shift.

### s16 design
- **Question (user request after s13b):** is the hybrid's gain (+0.10–0.20 pp saving for +186–581 cold hours, all late) more than a later warm-up start?
- **Planners (fixed before any result):** C2's heat / setback days, arrival = C2 arrival −1 / +1 / +2 h (missing → P3 arrival, then shifted; clipped to 0–23 h), each without and with the safeguard. Shift 0 = C2_rule / C2_safeguard.
- **Whole hours only:** the plan uses floor(arrival), so a 0.5 h shift of an integer arrival changes nothing.
- **Reading the result:** the shifted-C2 points draw a saving vs cold-hours curve. A hybrid above that curve means the forecast arrival adds information; a hybrid on or below it means it is only a later start.
- **Method:** a copy of `simulate_plans.py`; only the header and the planner section differ. The copied s09 code was checked to be identical (diff), and the s09 reproduction guard is kept. Outputs `out/s16/`.
- **s15** now also reads s16 (status "sensitivity"); a backup of s15 from before this change is in `out/s15_compare_planners_backup_2026-11-25.py`.
- **`run_after_llm.py`:** a waiter written to run s16 + s15 after the follow-up chain. At 10:06 it found the follow-up chain already gone (stopped at 09:39) and started s16 at once. I stopped it within seconds; nothing was written. Not used now.

## s17: oracle departure test, how much saving is in the evenings? (`s17_departure_oracle.py`, written and run 2026-11-25)
- **Why (user approval after the s16 discussion):** a better day model can gain at most about 0.2 pp (C2_rule 3.10 % vs oracle 3.31 %). Evenings are not used at all yet: every heat day stays warm from the arrival until midnight. This step measures the size of that opportunity with the **true** departure, so it is an **upper bound** (knowledge of the future), not an achievable planner. A departure model is worth building only if this bound is large.
- **Departure rule (fixed before any result):**
  - Departure = the last local hour of the day with a 15-min stay. The hours after it, up to midnight, count as empty and join the night setback window.
  - The rule applies only on planned heat days with a real stay and a plan row, and only if **every** hour after the last stay has known occupancy (`occ_15min` not missing). Otherwise the evening stays as today, because unknown hours could hide people.
- **Planners:**
  - C2_rule, C2_safeguard and oracle as check rows (must reproduce s09 exactly);
  - `C2_dep_oracle` (C2 plan + true departure), without and with the safeguard;
  - `oracle_dep_oracle` (true days, arrival and departure: the total upper bound).
- **Method:** built from `simulate_plans.py`. The copied s09 functions are identical (diff checked). Besides the header and the planner section, the only change is one line in the room loop that adds the evening hours to the empty mask for the departure planners. Outputs in `out/s17/`, and s15 reads s17 (status "upper bound").

### s17 result (run 2026-11-25, guard passed: C2_rule, C2_safeguard and oracle reproduce s09 exactly)
30,304 hours lie after a true departure with known occupancy (all rooms, all days). Main = 72 unflagged rooms:

| planner | saving % opt / **central** / pess | cold h | plan miss h | late h |
|---|---|---|---|---|
| C2_safeguard (reference) | 3.08 / **2.70** / 2.06 | 773 | 151 | 622 |
| C2_dep_oracle_sg | 3.58 / **3.12** / 2.44 | 918 | 156 | 762 |
| C2_rule | 3.46 / **3.10** / 2.39 | 1,193 | 649 | 544 |
| C2_dep_oracle | 4.10 / **3.64** / 2.87 | 1,502 | 659 | 843 |
| oracle | 3.75 / **3.31** / 2.45 | 347 | 0 | 347 |
| oracle_dep_oracle | 4.56 / **3.99** / 3.02 | 783 | 0 | 783 |

- **The evening opportunity is about twice the day-plan opportunity.** A perfect departure adds +0.42 pp to C2_safeguard (+0.38 to +0.50 over the τ cases) and +0.68 pp to the oracle. Perfect day plans add only +0.21 pp (C2_rule → oracle).
- **It costs comfort:** +145 cold hours with the safeguard (773 → 918), almost all "late" (622 → 762). The evening setback makes the room colder by the next morning, so more warm-ups finish late. Plan misses barely change (151 → 156).
- **This is an upper bound:** a departure model has to predict the last stay, and a hold time after the predicted departure would give back part of the saving. An achievable share has to come from a departure model fitted on train data and chosen on 2024-25.
- Flagged rooms: no change (their sensors show stays late into the night, or unknown evenings).

## s18: arrival + departure models (design 2026-11-25, `DESIGN-arrival-departure.md`; s18a, s18 and s18b written and run 2026-11-25, see below)
- **Why:** late warm-ups cause most cold hours (s16), and evenings hold about twice the day-plan saving (s17, upper bound +0.42 pp). Both models belong together: a late departure estimate protects the evening, and an early arrival estimate wins back the colder mornings.
- **Plan:**
  - s18a builds the departure history (last 15-min stay per room-day from 2024-08, only with known evenings; guard: it must reproduce s17 on the test season).
  - s18 fits pooled linear quantile regressions (numpy, Pi-portable) on each room's own same-weekday history, refitted every Monday on earlier weeks only, and chooses the quantile on the 2024-25 season.
  - s18b tests once on the test season against C2_safeguard and a simple rolling-quantile rule.
- **Decided (user, 2026-11-25):** D1 = day-level coverage on 2024-25; D2 = 90 % / 90 % (95 % / 95 % as a second pre-declared setting).

### s18a: departure history (`s18a_departure_history.py`, written and run 2026-11-25)
- **Builds the s08 hourly occupancy for the whole period** (2024-08-01 → 2026-03-04, 85 rooms) with s08's rules:
  - `occ_any` from sensor_hourly ⋈ occupancy_hourly;
  - `occ_15min` = the hour touches a run of ≥ 3 occupied 5-min slots, where an unknown slot or a gap breaks the run (computed per sensor in DuckDB);
  - unknown where `occ_any` is unknown.
- **Per room-day:**
  - `last_stay_h`;
  - `evening_known` (every later hour known);
  - `departure_h` (= `last_stay_h` only if the evening is known; the s17 rule; nothing is filled);
  - `used_after_5` (a stay at or after 05 h);
  - split train (< 2025-09-01) / test.
- **Guards:**
  - G1: `occ_15min` equals s08 on the whole test grid. Only the grid's first hour may differ, because s08 read the 5-min data from that hour, so a stay starting just before was shorter there.
  - G2: `departure_h` equals s17's departure on **every** test-season room-day.
- **Output:** `out/s18/s18a_departure_history.csv`, plus the share of used days with a known departure and departure quantiles per weekday.

**s18a result (run 2026-11-25, about 8 min):**
- **G1 passed:** 0 differences in `occ_15min` on all 316,285 test room-hours (none in the first hour either).
- **G2 passed:** 0 differences in the departure on all 13,175 test room-days (9,053 with a departure).
- **Coverage:** grid of 85 rooms × 13,945 h; `occ_15min` known for 73.1 % of hours. 49,385 room-days, of which 27,322 used (stay at or after 05 h). A departure is known on 27,278 of them (99.8 %): on used days the evening is almost always observed.
- **Departure hour on used days (quantiles 10 / 50 / 90):** Mon–Thu 15 / 20 / 23, Fri 13 / 18 / 23, Sat–Sun 16 / 19 / 23. Median train 19 h, test 20 h.
- **Point for s18:** the 90th percentile is 23 h on every weekday, the last hour of the day. A model that is "not too early on 90 % of days" may then keep many evenings heated. The late stays may also be short visits (cleaning rounds, as s05b found for early mornings) rather than real use. To be checked before the model is fixed, by looking at how long the last stay lasts.

### s18a check: what are the late last-stays? (`s18a_check_late_stays.py`, run 2026-11-25, read-only, TRAIN period only)
- **Method:** for 16,176 used train room-days with a known departure, the day's last 15-min stay from the 5-min runs (same run rule as s08 / s18a). It was found for 14,953; the rest end in a stay that crosses midnight, which is counted on the next day here. "Late" = departure at or after 22 h.

| group | used days | late share | late last stay, median length | late ≤ 30 min | late = short isolated visit (≤ 30 min, ≥ 2 h after the previous stay) | late = the day's only stay |
|---|---|---|---|---|---|---|
| main (unflagged) | 12,820 | **24.0 %** | **150 min** | 16.6 % | **2.3 %** | 20.4 % |
| flagged | 3,356 | 65.3 % | 130 min | 9.3 % | 2.4 % | 54.6 % |

- **The late last-stays are not short visits.** They last about 2.5 h, and only 2.3 % look like a cleaning or security round. Leaving the short visits out does not change the main rooms' departure quantiles (10 / 50 / 90 = 14 / 19 / 23 h).
- **They are widespread:** 34 of 74 main rooms (≥ 20 used days) end at or after 22 h on ≥ 25 % of their used days. The flagged rooms are the most extreme (56–82 %), as expected.
- **Open:** from occupancy alone we cannot tell real late use from a sensor that keeps reporting presence. A cross-check with the sensors' light readings during these late stays would tell (people at 23 h should switch on the light).
- **Consequences for s18:**
  1. Flagged rooms stay out of the model fit (they are reported apart and get 0 % / 0 h with the safeguard anyway).
  2. A pooled 90 % "not too early" departure will be close to 23 h for many rooms. The evening saving can only come from rooms and weekdays that are consistently empty early, so it will be well below the s17 bound (+0.42 pp). The per-room same-weekday features are what make that possible.

### s18a light check: are the late stays real people? (`s18a_check_light.py`, run 2026-11-25, read-only, train heating months Oct 2024 – Mar 2025, 21:00–23:59)
- **Method (rule fixed before the result):**
  - 5-min slots, labelled stay (part of a 15-min stay, as in s08) or empty (known not occupied); slots with light only.
  - Per room: dark level = 90th percentile of light in empty late slots. A stay slot is lit if its light > max(10 lux, dark level).
  - Verdict: lit if ≥ 50 % of late stay slots are lit; dark if ≤ 20 %; mixed otherwise; too_few if < 50 stay or empty slots.
- **Data:** 69,320 late stay slots and 224,670 empty slots, 89 rooms.

| group | verdict | rooms | late stay slots | lit share (median) | light in stay / empty (median lux) |
|---|---|---|---|---|---|
| main | **lit** | 39 | 10,823 (46.7 %) | 92 % | 43 / 0 |
| main | **dark** | 18 | 11,768 (50.8 %) | 3 % | 6 / 1 |
| main | mixed | 3 | 517 | 22 % | 15 / 0 |
| main | too_few | 14 | 55 | | |
| flagged | dark | 10 | 22,993 | 2 % | 0 / 0 |

- **Confirmed real:** in 39 main rooms the late stays are lit (light 43 lux vs 0 when empty). People really are there in the evening.
- **Not confirmed (18 main rooms, half of all late stay slots):** light cannot confirm presence there, for two different reasons:
  1. **The light sensor sees almost nothing at night, empty or not** (e.g. the 8 sensors `A81758FFFE04816x`, 0–3 lux in both). Either the light sensor is shaded or the presence is not real; to tell, their daytime light must be checked.
  2. **The room is often lit when empty too** (e.g. `…0464A5`: 83 lux in stays, dark level 85), i.e. lights left on, so light cannot separate the cases.
- **How "dark" rooms judged presence:** 85 % of their late stay slots come from the device's own reported presence, with motion in only 12 % (lit rooms: 58 % reported, 37 % motion). More reported presence without motion fits the earlier finding that the older Elsys PIR-1 presence holds longer than motion. This is suggestive, not proof.
- **Flagged rooms:** all dark (0 lux), consistent with the always-"occupied" flag.
- **For s18 (proposal):** do not remove any data (faithful rule). Fit on all main rooms, and report s18b results apart for the "lit" and "dark" rooms (reporting split only, like the flagged rooms). The safeguard protects a wrong evening setback in either case.
- **Decided (user, 2026-11-25), D3:** the s18 models are **fitted on confirmed rooms only**: the 39 "lit" main rooms plus the 14 "too_few" main rooms, 53 in total. The too_few rooms are empty in the evenings: departure median 16 h, 10 % of used days ending ≥ 22 h, almost no late stays to confirm. The 21 unconfirmed main rooms (18 dark + 3 mixed) stay out of the fit but are simulated and **reported apart**, like the flagged rooms. No data is deleted; the light verdicts come from `out/s18/s18a_check_light_rooms.csv` (train only).
- **Other presence signals (checked 2026-11-25):** only light and motion in the slot can confirm presence independently. Sound is on 2 sensors and CO₂ on 1. Temperature and humidity are too weak, and the Elsys device presence is what is being checked.

### s18: arrival + departure models, fit and tuning (`s18_arrival_departure_models.py`, written and run 2026-11-25)
- **Targets** (used room-days only, nothing imputed):
  - arrival A = the earliest `first_arrival_15min` of the room's sensors (from s05d, rebuilt with s06's steps);
  - departure D = s18a `departure_h`.
- **Features** for a day in the week of Monday M (all from before M):
  - the same-weekday rolling window of s06 (last 8 same-weekday rows, ≥ 7 days back): 20th / 50th / 80th percentile and the number known (< 3 → the 28-day value);
  - the room's 28-day median before M;
  - weekday (6 dummies);
  - whether the previous day was in a closure block (confirmed calendar, the s06 rule).
- **Models:**
  - **QR:** pooled linear quantile regression (pinball loss, IRLS in numpy; the prediction is a dot product, Pi-portable). Fitted on the 53 confirmed rooms only (D3), closure-block days left out, and refitted every Monday on rows before it.
  - **rule:** the room's own same-weekday rolling quantile (C2's arrival = this rule at q = 0.2).
- **Tuning (D1, D2) on validation Mondays 2024-10-07 → 2025-03-03**, on used, non-closure days of the confirmed rooms:
  - on time = floor(predicted arrival) ≤ actual; not early = floor(predicted departure) ≥ actual (the same floor the simulation uses);
  - choice = the latest arrival q / earliest departure q reaching 90 % (and 95 %), with grids q_A 0.02–0.30 and q_D 0.70–0.98;
  - unconfirmed and flagged rooms are reported apart.
- **Guards:**
  - G1: the rule at q = 0.2 must reproduce s06's `arr_roll` on every test day;
  - G2: no fit row on or after its Monday.
- **Unit check** (synthetic data only): the IRLS fit recovers slope 3.00 and puts exactly 10 / 50 / 90 % of points below the q = 0.1 / 0.5 / 0.9 lines.
- **Outputs** (`out/s18/`): `s18_validation.csv`, `s18_choice.csv`, `s18_test_predictions.csv` (chosen settings, test season, **not scored** here; s18b scores them once), `s18_coefficients.csv`. The option `--val-weeks N` runs a smoke test on the first N validation Mondays and writes no test predictions.

**s18 result (run 2026-11-25, validation 2024-25 only; test predictions written, not scored):**
- **G1 passed:** the rule at q = 0.2 reproduces s06 `arr_roll` on all 10,338 test days with a value. Rooms: 53 confirmed (fit), 21 unconfirmed, 15 flagged, 1 without a light check.
- **Arrival (confirmed rooms):** C2's own rule (q = 0.2) is on time on only 85.0 % of used days (1.60 h heated before the arrival).
  - QR q = 0.15: 90.1 % / 2.27 h (90 % setting); q = 0.05: 96.6 % / 3.06 h (95 % setting).
  - Rule q = 0.05: 90.6 % / 1.97 h; q = 0.02: 91.7 %, so the 95 % target is not reached.
- **Departure (confirmed rooms):** QR q = 0.98: not early on 93.6 % of used days, 2.44 evening hours set back per used day. This is both the 90 % and the 95 % setting; 95 % is not reached, and q = 0.95 gives 87.3 % / 3.59 h.
  - **The rule cannot reach 90 %** (max 82.4 % at q = 0.98), because a quantile of the last 8 departures cannot exceed their maximum. Here the model clearly beats the rule.
- **Caveat 1:** the rule was scored on fewer days than QR (arrival 967 vs 1,608), because the rule has no fallback when fewer than 3 same weekdays are known. QR falls back to the 28-day median. The comparison is not yet on the same days.
- **Caveat 2:** the confirmed-room model fits the unconfirmed rooms poorly (QR arrival on time 73.5 %, departure not early 84.1 %).

**s18 v2 (re-run 2026-11-25, user-approved fix of caveat 1; v1 outputs backed up in `out/s18/v1_rule_no_fallback/`):**
- **Change:** when fewer than 3 same weekdays are known, the rule now falls back to the same quantile of the room's last 28 days (`{t}_r28_{q}`), as QR falls back to its 28-day median. Both models are now scored only on days where both have a prediction. Nothing else changed.
- **Chosen settings (confirmed rooms, 1,608 validation days, same days for both):**

  | name | model | q | coverage | mean hours | note |
  |---|---|---|---|---|---|
  | A_QR_90 | arrival QR | 0.15 | 90.1 % on time | 2.27 h heated early | |
  | A_QR_95 | arrival QR | 0.05 | 96.6 % | 3.06 h | |
  | A_rule_90 = A_rule_95 | arrival rule | 0.02 | 90.7 % | 2.39 h | 95 % not reached |
  | D_QR_90 = D_QR_95 | departure QR | 0.98 | 93.6 % not early | 2.44 h set back | 95 % not reached |
  | D_rule_90 = D_rule_95 | departure rule | 0.98 | 78.0 % | 4.58 h | 90 % not reached |

- C2's own arrival (q = 0.2) is on time on 81.65 % of these days.
- Where a 90 % and a 95 % setting chose the same q, their s18b rows are identical; that is expected, not a bug.

### s18b: one test of the s18 models (`s18b_simulate_models.py`, written and run 2026-11-25)
- **Method:** the s09 plant, τ cases and scores, copied from `simulate_plans.py` (identical by diff). C2's day plan stays; only the hour rules change.
  - Arrival column A replaces C2's arrival; if A is missing (85 of 11,415 test room-days), C2's arrival is used.
  - Departure column D: on heat days, hours after floor(D) count as empty (only if floor(D) ≥ floor(arrival)). If D is missing, there is no evening setback.
  - Every planner is run with and without the safeguard (`_sg`). If someone comes back in the evening, the safeguard ends the setback for the rest of that day.
  - Cold hours split: plan miss / late / evening (occupied in an hour after the predicted departure).
  - Groups: main 72 unflagged; main confirmed (53); main unconfirmed (21, reported apart, not used in the fit); flagged apart; all.
- **CHECK passed:** C2_rule, C2_safeguard and oracle reproduce `s09_room_results` exactly (765 rows, 0 unmatched, max differences 0).

**s18b result (test season 2025-09 → 2026-03, central τ, with safeguard; extra cold occupied hours, plan miss / late):**

| planner | main 72 | confirmed 53 | unconfirmed 21 |
|---|---|---|---|
| C2_safeguard (reference) | 2.70 % / 773 h (151 / 622) | 2.93 % / 633 h | 2.15 % / 140 h |
| C2+A_QR_90_sg | 2.54 % / 339 h (151 / 188) | 2.75 % / 255 h | 2.05 % / 84 h |
| C2+A_QR_95_sg | 2.43 % / 193 h (151 / 42) | 2.64 % / 122 h | 1.94 % / 71 h |
| C2+A_rule_90_sg | 2.56 % / 393 h (151 / 242) | 2.77 % / 306 h | 2.05 % / 87 h |
| C2+D_QR_90_sg | 2.75 % / 793 h (151 / 642) | 2.98 % / 651 h | 2.18 % / 142 h |
| C2+D_rule_90_sg | 2.99 % / 824 h (152 / 671) | 3.14 % / 668 h | 2.63 % / 156 h |
| **C2+A_QR_90+D_QR_90_sg (main candidate)** | **2.59 % / 360 h (152 / 208)** | 2.80 % / 275 h | 2.09 % / 85 h |
| C2+A_QR_95+D_QR_95_sg | 2.48 % / 203 h (152 / 51) | 2.69 % / 130 h | 1.98 % / 73 h |
| C2+A_rule_90+D_rule_90_sg | 2.87 % / 450 h (153 / 297) | 2.99 % / 339 h | 2.57 % / 111 h |

- Saving per τ case for the main candidate: 2.95 / 2.59 / 1.95 % (optimistic / central / pessimistic); C2_safeguard 3.08 / 2.70 / 2.06 %.
- **Reading:**
  - **The arrival model does the comfort work.** A_QR_90 more than halves the cold hours (773 → 339) for −0.16 pp saving. It almost equals the s16 "−1 h" sensitivity (2.54 % / 335 h), but now with a setting chosen on 2024-25, not on the test season.
  - **The QR departure is very cautious:** q = 0.98 sets back only a few evening hours (+0.05 pp, +20 h).
  - **The rule departure saves more** (+0.29 pp) because it is less cautious (78 % not early on validation). Its cost is small (+51 h), because returns are caught by the safeguard and counted as "late", not "evening". Evening cold hours are about 0 with the safeguard everywhere.
  - **Best balance found:** C2+A_rule_90+D_rule_90_sg, 2.87 % / 450 h: more saving than C2_safeguard (+0.17 pp) and 42 % fewer cold hours. This combination is labelled "tuned 2024-25". It was one of the pre-declared s18b rows, but it is not the main candidate chosen before the test.
  - **Confirmed vs unconfirmed rooms:** the pattern is the same in both groups. The unconfirmed rooms save less and have fewer cold hours in every planner.
- **Status in s15:** "tuned 2024-25" (settings chosen on 2024-25, tested once).

## s19: custom "predict + observe" planner, vacancy timeout (design 2026-11-25, `DESIGN-vacancy-timeout.md`; s19a, s19b, s19c and the adaptive fix written and run 2026-11-26)
- **Finding that shaped it:** the plant already starts each warm-up early per room (`lead_hours` from τ and outdoor temperature, `simulate_plans.py` lines 158–160), so a learned warm-up margin would only repeat the physics. It was dropped.
- **Planner:** C2 days + s18 rule arrival (q 0.02) + a vacancy timeout. On a heat day, after the first stay and from hour H0, k known hours with no occupied slot at all set the room back for the rest of the day. The safeguard re-heats if someone returns.
- **User decisions:** the timeout only (no no-show rule, no hourly probability model); k and H0 chosen on 2024-25 by a return-rate target (≤ 10 %, second setting ≤ 5 %), confirmed rooms only; one test (s19b).

### s19a: tuning the timeout (`s19a_vacancy_timeout_tuning.py`, written 2026-11-25, run 2026-11-26)
- **Hourly data:** s18a's hourly rebuild (sections 1a–1c and `day_table`) is copied unchanged (checked by diff) and now saved as `s19/s19a_hourly_occupancy.parquet` for s19b.
  - **G1:** it must reproduce `s18a_departure_history.csv` for every room-day (departure, last stay, known hours, used), or the run stops.
  - Also reported, not changed: hours with a 15-min stay but `occ_any` false.
- **Days:** used days (a 15-min stay at or after 05 h, as s18) from 2024-10-01 to 2025-03-31. Room groups are copied from s18; the choice is made on the confirmed rooms only.
- **Replay per day,** for k = 1, 2, 3 and H0 = 12, 14, 16, 17, 18:
  - The timeout fires at the end of hour h when there was a stay earlier that day, h + 1 ≥ H0, and the last k hours are known with no occupied slot. An unknown hour resets the count.
  - The setback runs from h + 1 until a return (a 15-min stay; the safeguard re-heats from that hour), the first unknown hour, or midnight.
- **Scores per setting:**
  - fired % of used days;
  - return rate (among fired days with all later hours known; fired days with an unknown later hour are counted apart);
  - mean hours set back per used day;
  - median fire hour.
  - For scale: the oracle evening (23 − true departure hour).
- **Choice (fixed before the result):** the most hours set back with a return rate ≤ 10 % (VT10) and ≤ 5 % (VT05). Ties go to the larger k, then the later H0.
  - **Stability rule (user, 2026-11-25, before any run, against overfitting):** the target must hold on the whole season **and** in each half (Oct–Dec 2024, Jan–Mar 2025).
  - If no setting qualifies, the lowest worse-half return rate is taken and marked "not reached".
- **Spread over rooms (report only):** per-room return rate for the chosen settings (rooms with ≥ 10 fired days), the median and 90th percentile, and the share of rooms above 20 %. Written to `s19/s19a_room_spread.csv`.
- **Checks before any run:**
  - unit check on synthetic days: a normal evening, an evening with a return, an unknown hour resetting the count, and a day without a stay all give the hand-computed result;
  - sections 3–5 run end to end on a synthetic season, in a temporary folder that was then deleted; the fallback and its marking work.
**s19a result (run 2026-11-26, about 8 min, Terminal tab "s19a timeout tuning"):**
- **G1 passed:** 49,385 room-days equal s18a, 0 differences. Hours with a 15-min stay but `occ_any` false: 0.
- Tuning days (used, Oct 2024 – Mar 2025): confirmed 2,825, unconfirmed 1,740, flagged 1,646. Here 85 s08 rooms: 53 confirmed, 21 unconfirmed, 11 flagged.
- **For scale:** the oracle evening (hours after the true last stay) is 4.99 h per used day in the confirmed rooms.
- **Choice (confirmed rooms):**

  | setting | k | H0 | return rate season / H1 / H2 | fired | hours set back per used day |
  |---|---|---|---|---|---|
  | **VT10** | 1 h | 17 h | 7.3 / 4.4 / 8.1 % | 85.5 % of used days | **3.55 h** (71 % of the oracle evening) |
  | VT05 | 2 h | 16 h | 3.9 / 4.3 / 3.8 % | 75.5 % | 2.88 h |

- **The stability rule changed the choice:** k 1 / H0 16 met 10 % on the season (9.6 %) but not in Jan–Mar (10.3 %), so it was rejected. This is the case the rule was added for.
- **Spread over rooms:**
  - VT10: per-room return rate median 7.7 %, 90th percentile 18.5 %; 3 of 53 rooms above 20 %.
  - VT05: median 4.0 %, 90th percentile 10.8 %, no room above 20 %.
- **Other groups (information only), with VT10's setting:**
  - unconfirmed: return rate 20.6 %;
  - flagged: 33.0 %.
  - Their sensors report presence on and off in the evening, so the timeout fires and then sees a "return". This supports keeping them out of the fit. It is also where the adaptive VT10ad should matter.
- Hours set back are higher in Oct–Dec (5.5 h) than in Jan–Mar (3.1 h) for every setting: people leave earlier in the autumn term. The return rates are close in both halves.
- Outputs: `s19/s19a_grid.csv` (season + halves, all groups), `s19a_choice.csv`, `s19a_room_spread.csv`, `s19a_hourly_occupancy.parquet`.
- Pandas 3.1 prints two deprecation warnings from inside DuckDB's `.df()`; they come from the library, not our code, and do not change the result.

- **Planned for s19b (design, user 2026-11-25):** an adaptive variant VT10ad. Each Monday, a room's k goes up by 1 (maximum 4) if its return rate over the last 28 days is above 10 % with at least 5 fired days. Also a seasonal re-tune on the previous season as the deployment procedure; s19b tests one round of it.

### s19b: one test of the timeout planners (`s19b_simulate_timeout.py`, written and run 2026-11-26)
- **Planners** (C2 days in all of them; each with and without the safeguard):
  - C2+A_rule_90+VT10 (main candidate: k 1 h, H0 17 h);
  - C2+A_rule_90+VT05 (k 2 h, H0 16 h);
  - C2+VT10 (C2's own arrival);
  - C2+A_rule_90+VT10ad (adaptive);
  - C2+A_rule_90+D_rule_90 (the s18b best, as a comparison).
  - Check rows: C2_rule, C2_safeguard, oracle.
- **Timeout:** the same rule as s19a, on heat days (C2 plan says used). It uses `occ_any` and `occ_15min` from `s08_s0_hourly`.
- **With the safeguard:** the plan's setback gets the s09 safeguard first, exactly as C2_safeguard. The timeout hours are added after that, as a new observation, so a morning safeguard trigger does not stop the evening timeout. A return during the timeout gets its own safeguard (re-heat from that hour, warm-up from detection).
  - Note: in s18b the predicted-departure evening was part of the plan, so a morning trigger cancelled it. The D_rule comparison row keeps that s18b behaviour (G2 needs it). **s18b's departure rows therefore understate their saving.**
  - **Fair comparison row (user, 2026-11-26, before any s19b run):** `C2+A_rule_90+D_rule_90_after_sg` is the same predicted-departure evening, but added after the plan's safeguard, with its own return safeguard, like the timeout. It runs only with the safeguard, because without it both orders give the same hours.
    - Synthetic check: arrival at 7 h (predicted 9 h), departure predicted 17 h, return at 21 h. The s18b order keeps only the morning setback [0–6 h]. The new order also keeps 18–20 h and re-heats at 21 h.
- **Adaptive VT10ad:** every Monday, a room's k goes up by 1 (max 4) if at least 5 fired days with known evenings in the last 28 days had more than 10 % returns. Only days under the room's current k count: the history is cleared after a change.
- **Cold-hour split:** plan miss / timeout (occupied in an hour after the timeout fired, including the re-heat after a return) / evening (s18 departure) / late.
- **Guards:**
  - G1: C2_rule, C2_safeguard and oracle reproduce s09 exactly;
  - G2: the D_rule comparison rows reproduce s18b exactly (gap and every cold-hour split).
  - If either fails, nothing is written.
- **Also reported:** how often the timeout fires on the test season and how often people return (compare s19a's 7.3 % / 3.9 %), and where and when the adaptive k was raised.
- **Unit checks (synthetic data only):**
  - `timeout_day` equals s19a's `replay` on 300 random days × 15 settings (0 mismatches);
  - the adaptive k rises 1 → 2 → 3 → 4 on Mondays for a room with frequent returns, and never for fixed VT10;
  - a day with an early arrival (safeguard at 7 h) still gets the evening timeout from 17 h, and a return at 21 h re-heats from 21 h.
- **s15:** s19b added (status "tuned 2024-25"); its copy of the s18b row is not listed twice.

**s19b result (run 2026-11-26, Terminal tab "s19b test + s15"; test season 2025-09 → 2026-03, central τ, with safeguard):**
- **G1 passed:** 765 rows, 0 differences from s09. **G2 passed:** 510 rows, 0 differences from s18b.

| planner | main 72 | confirmed 53 | unconfirmed 21 |
|---|---|---|---|
| C2_safeguard (reference) | 2.70 % / 773 h | 2.93 % / 633 h | 2.15 % / 140 h |
| C2+A_rule_90+D_rule_90_sg (s18b) | 2.87 % / 450 h | 2.99 % / 339 h | 2.57 % / 111 h |
| C2+A_rule_90+D_rule_90_after_sg (fair order) | 2.88 % / 464 h | 3.00 % / 352 h | 2.60 % / 112 h |
| **C2+A_rule_90+VT10_sg (main candidate)** | **2.92 % / 481 h** | 3.05 % / 370 h | 2.60 % / 111 h |
| C2+A_rule_90+VT05_sg | 2.85 % / 455 h | 2.98 % / 351 h | 2.51 % / 104 h |
| C2+A_rule_90+VT10ad_sg (adaptive) | 2.84 % / 455 h | 2.98 % / 345 h | 2.53 % / 110 h |
| C2+VT10_sg (C2 arrival + timeout) | **3.08 % / 874 h** | 3.23 % / 705 h | 2.72 % / 169 h |

- Main candidate per τ case: 3.35 / 2.92 / 2.25 % (optimistic / central / pessimistic). Cold hours: 157 plan miss, 319 late, 5 timeout.
- **Reading:**
  - **The main candidate beats the reference on both counts:** +0.22 pp saving and 38 % fewer cold hours (773 → 481).
  - **It is only slightly ahead of the predicted-departure rule:** +0.04 pp over the fair-order row, for 17 more cold hours. The two evening methods end up close.
  - **With C2's own arrival, the timeout gets almost the whole evening bound:** 3.08 % against s17's oracle departure 3.12 % (+0.38 of +0.42 pp), with fewer cold hours than that oracle row (874 vs 918).
  - The earlier rule arrival costs about 0.16 pp and saves about 390 cold hours, in every combination.
  - **Cold hours in timeout hours are about 0** (5 h): a person who comes back finds a room that has barely cooled after 1–2 h, and the safeguard re-heats it. The cost shows up as colder mornings instead: late hours are 319 vs 297 for the s18b row, because the overnight setback starts earlier.
  - **The fair order hardly matters:** D_rule moved from 2.87 to 2.88 %. The s18b understatement was real but small (+0.01 pp).
- **Drift between seasons:** people came back more often in 2025-26.
  - VT10 return rate on test-season heat days: confirmed 12.1 %, unconfirmed 11.4 %, against 7.3 % in 2024-25. It is 11–14 % in every test month, so this is a level shift, not one bad month.
  - VT05: 5.9 % against 3.9 %.
  - Fired on 66 % of heat days (heat days include planned heat days without any stay, so this is not the same base as s19a's used days); median fire hour 21 h.
- **Adaptive VT10ad:**
  - It brought the return rate back under target (6.1 %), but raised k 135 times in 61 rooms (confirmed final k: 5 rooms at 1, 9 at 2, 19 at 3, 18 at 4), and saved less (2.84 %).
  - **Cause:** with the minimum of 5 fired days, one return in 5 days is already 20 % > 10 %, so the rule reacts to noise. Most first raises came after 5–8 fired days.
  - The rule was fixed before the run and is not re-tuned here. A larger minimum, or a test of whether the rate is above target with confidence, would be a new pre-declared design.
- **Flagged rooms:** the timeout never fired (0 of 458 heat days): those rooms are never empty for an hour.
- Outputs: `s19/s19b_room_results.csv`, `s19b_summary_split.csv`, `s19b_timeout_days.csv`, `s19b_adaptive_k_changes.csv`; s15 updated (`out/s15_planner_comparison.csv`).

### Fix of the adaptive rule (user request 2026-11-26; POST-HOC; s19c and s19b v2 run 2026-11-26)
- **Why:** with at least 5 fired days, one return in 5 days (20 %) was enough to raise k. Most v1 raises came after 5–8 days.
- **New rule `wilson` (`VT10adw`):** raise k only if the one-sided 95 % Wilson lower bound of the return rate is above 10 %. Examples: 1/5 → 4.6 %, no raise; 4/10 → 19.4 %, raise; 2/20 → 3.4 %, no raise; 6/20 → 16.4 %, raise. Everything else is as v1.
- **Code moved** into `timeout_rule.py` (shared by s19b and s19c).
  - Synthetic check: the module equals the v1 s19b functions for the fixed and v1 rules on 40 random rooms × 150 days (0 mismatches).
  - Backups: `out/s19/v1_adaptive_share/` (s19b v1 script and outputs) and `out/s15_compare_planners_backup_2026-11-26.py`.
- **s19c (2024-25 only, no simulation):** replays the fixed, v1 and wilson rules with k 1 h / H0 17 h on used days, Oct 2024 – Mar 2025.
  - G1: the fixed rule must reproduce s19a's VT10 exactly.
  - Reports return rate, hours set back, raises and final k per rule and room group.
- **s19b:** one extra row `C2+A_rule_90+VT10adw` (and `_sg`), labelled **post-hoc** in s15.
  - G3: every v1 row and every v1 timeout day must be unchanged, otherwise nothing is written.

**s19c result (run 2026-11-26, 2024-25 only, Terminal tab "s19c adaptive check"):**
- **G1 passed:** the fixed rule reproduces s19a's VT10 exactly (fired 85.52 %, returns 7.26 %, 3.55 h).

| rule | confirmed 53: returns / hours set back / rooms raised | unconfirmed 21 | flagged 11 |
|---|---|---|---|
| fixed (k 1 h) | 7.3 % / 3.55 h / 0 | 20.6 % / 3.80 h / 0 | 33.0 % / 2.71 h / 0 |
| share (v1) | 4.8 % / 3.19 h / **35** | 13.8 % / 2.45 h / 19 | 18.4 % / 2.09 h / 10 |
| **wilson (fix)** | 6.6 % / 3.48 h / **9** | 15.2 % / 2.70 h / 15 | 20.6 % / 2.25 h / 9 |

- **v1 overreacts on 2024-25 too, not only in the test:** it raised k in 35 of 53 confirmed rooms, although those rooms were already under target as a group (7.3 %), and it cost 0.36 h per day.
  - Raises came after a median of 8 fired days, at returns as low as 10.5 %.
- **Wilson picks out the problem rooms:**
  - it raised k in only 9 of 53 confirmed rooms (17 %), at a cost of 0.07 h per day;
  - but in 15 of 21 unconfirmed rooms (71 %), where returns really are high;
  - raises came at a median return rate of 33 % (minimum 20.8 %) after a median of 11 days.
  - Final k in the confirmed rooms: 44 rooms at 1 h, 9 at 2 h.
- So the fix behaves as intended on data that was not used to find the problem.

**s19b v2 result (run 2026-11-26, Terminal tab "s19b v2 + s15"; the post-hoc row added, nothing else changed):**
- **Guards:**
  - G1 passed (s09, 765 rows, 0 differences);
  - G2 passed (s18b, 510 rows, 0 differences);
  - **G3 passed:** all 14 v1 planners (3,570 rows) and every v1 timeout day are unchanged.

| planner (central τ, with safeguard) | main 72 | confirmed 53 | unconfirmed 21 | returns after timeout (test) | rooms with k raised |
|---|---|---|---|---|---|
| C2+A_rule_90+VT10_sg (fixed k) | 2.92 % / 481 h | 3.05 % / 370 h | 2.60 % / 111 h | 11.9 % | 0 |
| C2+A_rule_90+VT10ad_sg (v1 adaptive) | 2.84 % / 455 h | 2.98 % / 345 h | 2.53 % / 110 h | 5.8 % | 61 (135 raises) |
| **C2+A_rule_90+VT10adw_sg (fix, post-hoc)** | **2.89 % / 462 h** | 3.02 % / 353 h | 2.58 % / 109 h | **8.4 %** | 42 (52 raises) |

- Per τ case (fix): 3.31 / 2.89 / 2.23 %.
- **Reading:**
  - **The fix keeps people coming back under the 10 % target** (8.4 %; confirmed 8.7 %, unconfirmed 7.6 %).
  - It costs only 0.03 pp compared with the fixed timeout, and gives 19 fewer cold hours.
  - The v1 rule cost 0.08 pp for a similar comfort gain.
- **Where k was raised:** in the test season returns really were higher (12 % with fixed k), so more rooms legitimately needed a longer wait than in 2024-25.
  - Final k in the confirmed rooms: 17 rooms at 1 h, 31 at 2 h, 3 at 3 h, none at 4 h.
  - v1 had pushed 18 confirmed rooms to 4 h.
- **Status:** post-hoc (the rule was changed after seeing the test). The fixed-k VT10 stays the pre-declared main candidate. The fix is the better choice for deployment, because it holds the return target when the season drifts.

## e01: simulated saving → kWh and energy payback (design `DESIGN-e01-energy.md`; script written and run 2026-11-26)
- **User decisions (2026-11-26):** convert with the building heat meters; the key three planners; payback counts only what the system adds (one Pi 5 gateway, no Hailo); energy only, no money.
- **Planners (saving % opt / central / pess, from `out/s15_planner_comparison.csv`, checked):** C2_safeguard 3.08 / 2.70 / 2.06; C2+A_rule_90+VT10_sg 3.35 / 2.92 / 2.25; C2+VT10_sg 3.54 / 3.08 / 2.40.
- **Method:**
  - daily building heat (`value_kwh`, heat) and daily degree-days HDD = max(0, 18 − KNMI daily mean, local date);
  - energy signature per building on Oct 2024 – Mar 2025 (train): daily kWh = a + b × HDD, least squares, R² reported, R² < 0.5 flagged (not dropped);
  - window 2025-10-01 → 2026-03-04 (155 days): two bases, **weather-dependent heat** = b × window HDD, at most the metered total (main), and **all metered heat** (upper);
  - kWh saved = saving % × base, per building × planner × τ case × base, plus the extra vs C2_safeguard and an "all buildings with heat data" total;
  - Cubicus (all-zero heat) → "no heat data", left out of the totals; negative hours kept and counted.
- **Payback (central τ, main base):** one Pi 5 per building at 2.0 and 3.6 W, all hours. Pi kWh over the window as a % of kWh saved, and payback days = Pi kWh per year ÷ kWh saved per window day. For the total saving and for the extra of the new methods over the current rule.
- **What-if, not a prediction:** there is no room→building map, so each building figure assumes its rooms behave like the 72 main rooms.

### e01 results (run 2026-11-26, Terminal tab "e01 energy kWh")
- **Data:** 8 buildings, 182 fit days and 155 window days each, window HDD 1,847. Metered heat in the window: 6,356 MWh over the 7 buildings with data. Cubicus has no heat data. Negative hours in the window: Ravelijn 1, Zilverling 6 (kept).
- **Energy signature (2024-25):** R² 0.73–0.88, except Zilverling at 0.41 (flagged).
- **Open point, the weather split did not work as intended.** In 6 of 7 buildings the intercept a is **negative** (Horst −4,243 kWh/day), so b × window HDD is larger than the metered heat. The cap then sets the "weather-dependent" base equal to all heat (100 %); only Zilverling gives 92.9 %.
  - **Meaning:** heat falls to almost nothing on mild days (the heating switches off), so a straight line through the origin region does not exist and the line cannot separate a base load. The data show **no measurable base load**, but the linear fit does not prove it either.
  - **Effect on the numbers:** the two bases differ by under 1 %. So the kWh figures below are effectively "saving % × all metered heat".
  - **Possible fix (not done, needs the user's OK):** a change-point signature (heat = a + b × max(0, T_balance − T)), or the summer daily heat as the base load.
- **kWh saved over the window, all 7 buildings with heat data** (what-if: their rooms behave like our 72 main rooms), MWh opt / central / pess, main base:
  - current rule C2_safeguard: 194.3 / 170.4 / 130.0;
  - new method C2+A_rule_90+VT10_sg: 211.4 / 184.2 / 142.0 (**+13.8 MWh** central vs the current rule);
  - energy-focused C2+VT10_sg: 223.4 / 194.3 / 151.4 (+23.9 MWh).
  - All-heat base: 1–2 MWh higher in each case.
- **Per building, central, new method:** Horst 80.7, Carré 45.1, Zilverling 17.6, Vrijhof 16.7, Ravelijn 11.7, Technohal 9.1, Citadel 3.4 MWh.
- **Energy payback, one Pi 5 per building (7.4 kWh at 2.0 W to 13.4 kWh at 3.6 W over the window; 17.5–31.5 kWh per year):**
  - against the total saving: the Pi uses 0.04–0.09 % of the saving (median); a year of Pi energy is paid back in **0.15–0.32 days** (median), at most 1.6 days (Citadel, 3.6 W);
  - against only the **extra** saving of the new method over the current rule: 0.6–1.1 % (median), payback 2.2–3.9 days (median), at most 19 days (Citadel, 3.6 W).
- **Conclusion:** the gateway's own energy is negligible next to the saving, even against only the improvement over the current rule. The size of the saving is a scale estimate (room-model %, applied to whole-building meters), not a prediction.

### e01 v2: change-point base-load split (user request 2026-11-26; written and run 2026-11-26)
- **Main base now:** daily kWh = base + b × max(0, Tb − T_out), Tb from 8–20 °C (0.5 °C steps), fit on Oct 2024 – Mar 2025; weather-dependent heat = window heat − base × 155 days. Negative base → 0 and flagged.
- **Check base:** mean daily heat Jun–Aug 2025 as base load, same subtraction. The all-heat upper base is unchanged; the v1 linear fit is still printed for the record.
- Synthetic test of the fit (no project data): true Tb 14 / base 500 / b 300 → recovered 14.5 / 435 / 291.
- v1 script and outputs: `out/e01/v1_linear_split/`.

### e01 v2 results (run 2026-11-26, Terminal tab "e01 v2 change-point")
- **Fit:** no negative base load and no balance temperature at the grid edge. Tb 10–15 °C, R² 0.79–0.88 (Zilverling 0.41, flagged as before).
- **Weather-dependent share of the window heat** (change-point / summer check): Carré 56 / 75 %, Citadel 88 / 98 %, Horst 72 / 92 %, Ravelijn 82 / 99 %, Technohal 76 / 92 %, Vrijhof 82 / 89 %, Zilverling 75 / 94 %. Total ≈ 4,473 of 6,356 MWh (70 %) with the change-point base.
  - The change-point base is **larger than the summer base in every building** (Carré 4,343 vs 2,458 kWh/day). The winter base also holds heat used on mild heating-season days above Tb, so it is the **conservative** split; the summer base is the generous one.
- **kWh saved over the window, 7 buildings, MWh opt / central / pess:**

| planner | change-point (main) | summer base (check) | all heat (upper) |
|---|---|---|---|
| current rule C2_safeguard | 137.8 / 120.8 / 92.2 | 173.1 / 151.8 / 115.8 | 195.8 / 171.6 / 130.9 |
| new method C2+A_rule_90+VT10_sg | 149.9 / **130.6** / 100.7 | 188.3 / 164.1 / 126.5 | 212.9 / 185.6 / 143.0 |
| energy-focused C2+VT10_sg | 158.4 / 137.8 / 107.4 | 199.0 / 173.1 / 134.9 | 225.0 / 195.8 / 152.5 |

- **Extra of the new method over the current rule, central, main base:** +9.8 MWh (Horst 4.4, Carré 1.9, Zilverling 1.1, Vrijhof 1.0, Ravelijn 0.7, Technohal 0.5, Citadel 0.2). Energy-focused: +17.0 MWh.
- **Per building, new method, central, main base:** Horst 57.8, Carré 25.5, Zilverling 14.2, Vrijhof 13.6, Ravelijn 9.6, Technohal 6.9, Citadel 3.0 MWh.
- **Energy payback (one Pi 5 per building):**
  - against the total saving: Pi energy 0.05–0.10 % of the saving (median); a year of Pi energy paid back in **0.20–0.36 days** (median), at most 1.6 days (Citadel, 3.6 W);
  - against only the extra over the current rule: 0.7–1.3 % (median), **2.6–4.8 days** (median), at most 22 days (Citadel, 3.6 W).
- **Change vs v1:** the main estimate drops by about 30 % (new method 184 → 131 MWh), because v1's split had collapsed to all heat. The conclusions do not change: the saving is large next to the Pi's energy, even against only the improvement over the current rule.

## s11: how robust are the savings? (design `DESIGN-s11-sensitivity.md`; script written and run 2026-11-26)
- **Part of this week's goal:** initial results showing the buildings can save energy, plus a system design.
- **User decisions (2026-11-26):** planners = current rule (C2) and new method (C2 + rule arrival A_rule_90 + timeout VT10); floor variants in all three τ cases; each safeguard variant applies to both the day plan and the timeout hours.
- **Floor variants:** 15 / 16 (main) / 17 °C, all-day safeguard, three τ cases. Only the plant's floor changes; the comfort threshold stays comfort − 0.5 °C.
- **Safeguard variants (fixed 2026-11-24):** off / all-day (main) / no-night (stays before 05:00 don't trigger) / hold (heat the stay hour + 2 h, then the setback resumes; a stay inside extends it). Central τ, 16 °C.
- **Code:** the s09 plant functions copied from s19b; the only change is `floor` as a parameter of `simulate` (checked by diff). Timeout from `timeout_rule.py` (VT10, fixed k).
- **GUARD G1:** the 16 °C rows must equal s19b exactly (all-day = C2_safeguard / C2+A_rule_90+VT10_sg; off = C2_rule / C2+A_rule_90+VT10), or nothing is written.
- **Output tables:** floors × τ; safeguard variants at central τ; the new method minus the current rule in every variant; flagged rooms apart.

### s11 results (run 2026-11-26, Terminal tab "s11 sensitivity"; G1 passed: 680 rows, 0 differences from s19b)
Main 72 unflagged rooms.

**1. Floor variants (all-day safeguard): saving % opt / central / pess, extra cold hours at central τ**

| floor | current rule | cold h | new method | cold h |
|---|---|---|---|---|
| 15 °C | 3.77 / 3.32 / 2.45 | 805 | 4.03 / 3.54 / 2.64 | 496 |
| **16 °C** | 3.08 / 2.70 / 2.06 | 773 | 3.35 / 2.92 / 2.25 | 481 |
| 17 °C | 2.37 / 2.06 / 1.60 | 666 | 2.64 / 2.28 / 1.80 | 433 |

- Each degree of floor moves the saving by about **0.6 pp** (central) for both planners. The cold hours change much less (15 °C adds 15–32 h; 17 °C removes 48–107 h).
- The new method's lead is the same at every floor and τ: **+0.20 to +0.27 pp** saving and **35–39 % fewer cold hours**.

**2. Safeguard variants (16 °C, central τ)**

| safeguard | current rule | new method | new − current |
|---|---|---|---|
| off | 3.10 % / 1,193 h | 3.45 % / 1,486 h | +0.35 pp / **+293 h (+25 %)** |
| **all-day** | 2.70 % / 773 h | 2.92 % / 481 h | +0.22 pp / −292 h (−38 %) |
| no-night | 2.71 % / 818 h | 2.93 % / 519 h | +0.22 pp / −299 h (−37 %) |
| hold (+2 h) | 2.76 % / 791 h | 2.98 % / 495 h | +0.23 pp / −296 h (−37 %) |

- **Without a safeguard the new method is worse on comfort:** 510 cold hours come after the timeout fired (people returning in the evening with nobody re-heating). The safeguard is a required part of the new method.
- With any safeguard the lead holds (≈ +0.22 pp, ≈ −37 % cold hours).
- **no-night** changes almost nothing (+0.01 pp) but adds 38–45 cold hours, so night stays are real enough to keep as triggers.
- **hold** saves +0.06 pp more than all-day for +14–18 cold hours: a small trade, not a clear win. All-day stays the main rule (fixed in advance).

**3. Flagged (always-occupied) rooms, 7:** 0 % saving with all-day and hold (the safeguard fires every day); 1.62 % with no safeguard at all (440 cold hours). As in s09c, they are reported apart.

**Reading:** the saving scales with the floor, as expected. Under every reasonable floor and safeguard, the new method saves more than the current rule with clearly fewer cold hours. The result for this week's goal is therefore not tied to the 16 °C choice or the exact safeguard.


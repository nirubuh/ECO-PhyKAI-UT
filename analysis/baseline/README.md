# Baseline replays (work plan in `study-guide/architecture-and-baseline-plan.md`)

All scripts here are **read-only** on `data/`. They write only to `analysis/baseline/out/`.

| Step | Script | Outputs | Run on |
|---|---|---|---|
| 1 | `b01_replay_counts.py` | `out/b01_summary.csv`, `out/b01_per_sensor.csv` | 2026-11-20 |
| 2 | `b02_algo_tuner.py` | `out/b02_profiles.parquet`, `out/b02_summary.csv`, `out/b02_per_sensor.csv`, `out/b02_quiet_check.csv` | 2026-11-20 |
| 2b | `b03_quiet_blockers.py` | `out/b03_A_gap.csv` … `out/b03_G_whatif.csv` | 2026-11-20 |
| 2c | `b04_reactive_quiet.py` | `out/b04_summary.csv`, `out/b04_per_sensor.csv` | 2026-11-30 |

## Step 1: replay counts (test months, Elsys + RN2483)

**Scope:** 79 sensors with test-period data (45 Elsys, 34 RN2483), 13,854 room-days, 4,431,219 messages (4,071,443 climate, 359,776 event). The other 11 sensors (5 Elsys, 6 RN2483) stopped reporting before 2025-09-01.

### `out/b01_summary.csv`: one row per family (`Elsys`, `RN2483`, `all`) × policy

| Column | Meaning |
|---|---|
| `family`, `policy`, `name` | Sensor family; policy code B0–B3 and its name |
| `sensors`, `room_days` | Sensors and (sensor, Amsterdam date) pairs with ≥ 1 message |
| `reads_per_room_day` | Node climate-sensor reads per room-day |
| `rule_checks_per_room_day` | Node send/no-send rule evaluations per room-day |
| `msgs_per_room_day` | Radio messages sent per room-day |
| `model_runs_per_room_day` | Gateway model runs per room-day (= messages received) |
| `msgs_vs_B0_%` | Messages as a % of B0 |
| `temp_MAE`, `temp_p99` | Receiver temperature error at climate messages, °C (mean, 99th percentile) |
| `rh_MAE` | Receiver humidity error, % RH |
| `occ_wrong_%` | % of time the receiver's occupancy differs from the node's (time-weighted, ≤ 3600 s per message) |
| `onset_delay_p50_s`, `onset_delay_p95_s` | Seconds from "node turns occupied" to the first sent message saying occupied |

### `out/b01_per_sensor.csv`: one row per sensor × policy

The columns are `sensor`, `family`, `policy`, `room_days`, `n_messages_in_data`, `node_reads`, `node_rule_checks`, `radio_msgs`, `gateway_model_runs`, `temp_MAE` and `occ_wrong_%`. They are totals per sensor; the error columns are per sensor.

### Results (all 79 sensors)

| Policy | Reads/room-day | Msgs/room-day | vs B0 | temp MAE | temp p99 | RH MAE | occ wrong | onset delay p50 / p95 |
|---|---|---|---|---|---|---|---|---|
| B0 status quo | 293.9 | 319.9 | 100 % | 0 | 0 | 0 | 0 % | 0 / 0 s |
| B1 fixed 15 min | 78.5 | 78.5 | 24.5 % | 0.037 | 0.40 | 0.12 | 4.24 % | 746 / 26,553 s |
| B2 rule P3h | 293.9 | 43.6 | **13.6 %** | 0.049 | 0.20 | 0.21 | 0 % | 0 / 0 s |
| B3 offload all | 293.9 | 319.9 | 100 % | 0 | 0 | 0 | 0 % | 0 / 0 s |

### Reading notes
- **B2's 0 % occupancy error is true by design**: every occupancy change is sent at once. Its cost is included in the 43.6 messages.
- **B2's temp p99 = 0.20 °C** is the deadband, as expected. Error never exceeds it, except where a heartbeat or occupancy message comes first.
- **B1 saves fewer messages than B2 and misses arrivals.** The median delay is about 12.5 min; the p95 is 6–9 h, because the node only reports at its slot and occupancy changes in between are lost.
- **B2 does not reduce sensor reads** (still 294 per room-day). That is lever L3 (adaptive sensing), in a later step.
- B0 and B3 have the same radio and gateway counts. B3 only removes the node rule checks, which cost almost nothing, so B3 mainly matters once node compute energy is known.
- The earlier recheck (r04) found about 11.7 % with a 15-min hold and raw data. This run uses the cleaned data and the agreed 5-min hold. The shorter hold flips occupancy more often, which adds a few messages.

---

## Step 2: B4-algo, a no-LLM statistical tuner (adaptive sensing, lever L3)

Script: `b02_algo_tuner.py`, run 2026-11-20. Profiles are fitted on the **train** months only and replayed on the **test** months (same 79 sensors, 13,854 room-days).

**Policy:**
- A room × weekday × hour cell is **quiet** if it was observed ≥ 8 times in the train months and had any occupancy in ≤ `p_max` of them.
- In a quiet cell, as long as nobody has been seen this hour:
  - the node reads its climate sensors only every `q_min` minutes;
  - the heartbeat is 3 h.
- Occupancy changes are always sent at once (P3h).
- B4-algo is the setting declared before the run: `p_max` = 5 %, `q_min` = 30.

### Outputs

**`out/b02_profiles.parquet`**: one row per sensor × local weekday × local hour, train only (17,980 rows, 108 sensors).

| Column | Meaning |
|---|---|
| `sensor` | Sensor ID |
| `local_weekday` | 1 = Monday … 7 = Sunday (Amsterdam) |
| `local_hour` | 0–23 (Amsterdam) |
| `n_obs` | Train hours in this cell with ≥ 6 known 5-min slots |
| `p_any_occ` | Share of those hours with at least one occupied slot |
| `mean_share` | Mean `occupied_share` of those hours |

**`out/b02_summary.csv`**: one row per family × config (`B2` recomputed as a check, `B4-algo`, `grid pX_qY`).

| Column | Meaning |
|---|---|
| `p_max`, `q_min` | Settings (empty for B2) |
| `sensors_with_quiet_cells` | Sensors with at least one quiet cell |
| `quiet_time_%` | Share of time the node was in quiet mode |
| `reads_per_room_day`, `reads_vs_B2_%` | Climate-sensor reads |
| `msgs_per_room_day`, `msgs_vs_B2_%` | Radio messages |
| `temp_MAE`, `temp_p99`, `temp_err_gt_0.5_%`, `rh_MAE` | Receiver error against the real reading at every climate message |
| `occ_wrong_%`, `onset_delay_p50_s`, `onset_delay_p95_s` | As in step 1 |

The other columns (`family`, `config`, `sensors`, `room_days`) are as in step 1.

**`out/b02_per_sensor.csv`**: one row per sensor × config. Columns: `room_days`, `has_quiet_cells`, `quiet_time_%`, `node_reads`, `node_rule_checks`, `radio_msgs`, `gateway_model_runs`, `temp_MAE`.

**`out/b02_quiet_check.csv`**: one row per config. Of the test sensor-hours labelled quiet:
- `actually_occupied_pct`: % that had any occupied slot;
- `mean_occupied_share_pct`: their mean occupied share.

### Results (all 79 sensors)

| Config | Quiet time | Reads/room-day | vs B2 | Msgs/room-day | vs B2 | vs B0 | temp MAE | temp p99 | err > 0.5 °C | occ wrong / delay |
|---|---|---|---|---|---|---|---|---|---|---|
| B2 (check) | 0 % | 293.9 | 100 % | 43.6 | 100 % | 13.6 % | 0.049 | 0.20 | 0 % | 0 / 0 |
| **B4-algo** (5 %, 30 min) | 27.9 % | **230.9** | **78.6 %** | **39.5** | **90.6 %** | 12.3 % | 0.061 | 0.30 | 0.16 % | 0 / 0 |
| p10, 60 min (most aggressive) | 32.3 % | 214.6 | 73.0 % | 38.4 | 88.0 % | 12.0 % | 0.070 | 0.40 | 0.50 % | 0 / 0 |

- By family, B4-algo saves 27 % of reads for Elsys (quiet 33 % of the time) and only 14 % for RN2483 (quiet 20 %).
- **Quiet labels held up on test:** only 2.3 % of quiet sensor-hours had any occupancy, and the safety override handled those.
- B2 reproduces step 1 exactly (43.6 msgs, 293.9 reads), which confirms the two replays are consistent.

### Reading notes
- **Quiet time (28 %) is far below the share of unoccupied hours (about 69 %).** The rule is strict: one occupied slot in more than 5 % of the train weeks blocks a cell. Short night or early-morning motion would block many cells. **Not yet checked which hours are blocked and why.**
- The upper bound if every unoccupied hour were quiet with 30-min reads: about 0.69 × 5/6 ≈ 57 % fewer reads. That's the room an LLM planner, or a better tuner, would have to work in.
- Occupancy quality is unchanged (0 % wrong, no delay). The temperature cost is small: p99 rises from 0.20 to 0.30 °C.

---

## Step 2b: why so few hours are quiet (diagnostic, train months)

Script: `b03_quiet_blockers.py`, run 2026-11-20. Read-only, no replay. The outputs are `out/b03_A_gap.csv` … `out/b03_G_whatif.csv`, one per section; each CSV holds the table printed by its section of the script.

### Findings

**A. The gap.** In the train months, 60.4 % of sensor-hours were empty (Elsys 70.8 %, RN2483 47.6 %), but only 22.5 % fell in quiet cells (Elsys 30.2 %, RN2483 13.0 %).

**B. Blocked cells are mostly not borderline.**
- Only 6.5 % (Elsys) and 2.3 % (RN2483) of hours sit just above the limit (5–10 %).
- Most blocked hours are in cells occupied 30–60 % or > 60 % of weeks. For RN2483, 49.6 % of hours are in cells occupied in more than 60 % of weeks.

**C. When.**
- Elsys nights (00–04) and weekend mornings are about 93 % empty and about 64–69 % quiet. The rest is lost to specific sensors (see F).
- **Weekday evenings (19–23) and early mornings (05–07) are 66–82 % empty but only 16–27 % quiet.** They're mostly empty, but not on the same days every week, so a fixed weekday-hour schedule can't use them.
- RN2483 nights are only about 68 % empty at any hour, so even nights are often blocked.

**D. Blocked cells are blocked by real occupancy, not blips.** In "mostly empty" blocked cells (occupied 5–30 % of weeks), the occupied hours were mostly long:
- Elsys: 50 % were a full hour (12 slots); only 14 % were one slot.
- RN2483: 31 % were a full hour; 35 % were 2 slots.

**E. Night occupancy is not isolated noise.** Of the occupied slots between 00:00 and 06:00, only 0–0.8 % had no other occupied slot within ±30 min.
- RN2483: 204,498 night motion slots, all part of longer runs.
- Elsys: 49,682 reported night presence slots.

**F. A group of sensors is "occupied" most nights** (night-occupied hours, train):
- RN2483 `…1FC68B`, `…1FDEF2`, `…1FFE27`: 100 %, and **0 % empty hours in total**. All three stopped reporting before the test months.
- 8 more RN2483 sensors with full train coverage: 50–88 %.
- Elsys `…041E32/33/34`: 42–53 %. `…04816x`: 7–30 %. These 04816x sensors have 0–13 % quiet cells.
- Sensors that joined in Feb 2025 mostly have 0–6 % night occupancy and about 22–33 % quiet cells, which is close to their nights + weekends.
- **Whether these are real 24/7 rooms or sensor behaviour (e.g. a PIR facing a heat source) can't be told from the data. Nothing has been assumed or changed.**

**G. Ignoring blips barely helps.** Counting an hour as occupied only with ≥ 2 or ≥ 3 occupied slots raises quiet time from 22.5 % to only 24.5 % or 28.2 % (train).

### Conclusions for the design
1. **Blips are not the problem.** A blip filter adds only 2–6 points.
2. **A weekday-hour schedule is the limit.** Many hours are empty on most days, but not predictably on the same weekday each week (weekday evenings, early mornings).
3. **A reactive rule would capture these:** go quiet after N minutes without occupancy, at any hour, and return at once on motion or presence. Occupancy stays correct because the PIR is always on. The only cost is temperature freshness. **Completed below (step 2c, `b04_reactive_quiet.py`).**
4. **A few sensors are "always occupied" at night.** No schedule or timeout helps them. They're a per-room question: a real 24/7 room, or sensor behaviour? That's the kind of per-room exception the LLM planner (R3) or a human could check. They're kept in the data unchanged.

---

## Step 2c: B4-reactive, reactive quiet mode on the node (no schedule, no training)

Script: `b04_reactive_quiet.py`, run 2026-11-30. Replayed on the exact same 79 test sensors (13,854 room-days, 4,431,219 messages). **Guard G1 passed:** recomputed `B2` matched `b02_per_sensor.csv` with 0 difference across all 79 sensors (`node_reads`, `radio_msgs`, `temp_MAE`).

**Policy:**
- No weekly schedule table and no training history: purely local inactivity timer on the node.
- Start in NORMAL mode at boot. Whenever the node has seen no occupancy for `≥ n_min` consecutive minutes at *any* hour, enter QUIET mode: read climate sensors every `q_min` minutes and stretch the heartbeat to 3 h.
- Occupancy stays interrupt-driven (PIR always on): any occupancy returns the node to NORMAL mode immediately and sends at once.
- Pre-declared main setting (`B4-reactive`, matching `B4-algo`'s read interval and heartbeat): `n_min = 30 min`, `q_min = 30 min`, heartbeat `3 h`.

### Results (all 79 sensors)

| Config | Quiet time | Reads/room-day | vs B2 | Msgs/room-day | vs B2 | vs B0 | temp MAE | temp p99 | err > 0.5 °C | occ wrong / delay |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B2 (check) | 0.0 % | 293.9 | 100.0 % | 43.6 | 100.0 % | 13.6 % | 0.049 | 0.20 | 0.00 % | 0 / 0 |
| B4-algo (`b02`, 5 %, 30 min) | 27.9 % | 230.9 | 78.6 % | 39.5 | 90.6 % | 12.3 % | 0.061 | 0.30 | 0.16 % | 0 / 0 |
| **B4-reactive** (`b04`, 30 min → 30 min) | **63.4 %** | **146.9** | **50.0 %** | **33.4** | **76.8 %** | **10.5 %** | **0.078** | **0.40** | **0.59 %** | **0 / 0** |
| react `n15_q30` (15 min → 30 min) | 66.4 % | 139.3 | 47.4 % | 33.1 | 76.0 % | 10.4 % | 0.079 | 0.40 | 0.65 % | 0 / 0 |
| react `n30_q60` (30 min → 60 min) | 63.4 % | 134.1 | 45.6 % | 32.3 | 74.1 % | 10.1 % | 0.096 | 0.70 | 1.47 % | 0 / 0 |

- **By family (`B4-reactive`):**
  - **Elsys:** quiet time **72.2 %** (was 33.0 %), climate reads cut by **61.6 %** (`273.3 → 104.8`/day), messages `33.0`/day (`74.5 %` of B2).
  - **RN2483:** quiet time **50.3 %** (was 20.3 %), climate reads cut by **35.5 %** (`324.5 → 209.3`/day), messages `34.1`/day (`80.2 %` of B2).
- **Reading notes:**
  - More than doubles the read reduction of `B4-algo` (−50.0 % vs. −21.4 %) and further cuts radio traffic (10.5 % vs. 12.3 % of B0) while keeping `0 %` occupancy error, `0 s` arrival delay, and `0.078 °C` temperature MAE (below the `0.10 °C` target).
  - Removes the need to push weekly quiet-mode schedules from the gateway to the node: works from day 1 on new rooms with a single local inactivity timer on the Thingy:53.
  - Stretching `q_min` to 60 min pushes temperature MAE right up to `0.096–0.099 °C` (`p99 = 0.70 °C`), confirming `q_min = 30 min` is the practical sweet spot.

# Simulation design (draft v0.2, 2026-11-23)

**Status:** first draft, built on everything measured up to s07b. Nothing in this document has been implemented yet. Points marked **[decide]** need the user's decision before any code is written.

---

## 1. Question

> On our own rooms and our own weather, how much heating could be avoided if each room were only kept warm when it is needed? And does a weekly LLM planner do better than a simple rule-based planner, by enough to pay for its own energy use?

The saving is measured on the **test heating season** (Oct 2025 → 4 Mar 2026). The controllers may only use what was known before each simulated week.

## 2. What we have (all from our own data)

| Ingredient | Source | Value used |
|---|---|---|
| Indoor temperature, hourly | `sensor_hourly.temp_last` | today's operation (S0) |
| Outdoor temperature | KNMI 290 (k01) | hourly `temp_out_c` |
| Occupancy, 5-min and hourly | `occupancy_5min/hourly` (c05) | truth for scoring; history for the planners |
| Rooms | `sensor_map.csv` (placeholder: 1 sensor = 1 room) | 85 rooms (Elsys + RN2483) |
| Today's operation model | s02 M3 | fills hours without a measurement |
| Comfort temperature | s04 `comfort_c` (decision b) | room median occupied temperature; tolerance 0.5 °C |
| Warm-up speed | s04 test rate (family median if none) | Elsys ≈ 0.60, RN2483 ≈ 0.42 °C/h; RN2483 flagged |
| Cooling time constant τ | s07 / s07b | three cases, section 5 |
| Arrival definition | s05 / s05b | 15-min stay = target; single slot = comfort-safe bound |
| Calendar | k02 (UT academic calendar) | **LLM planner only** (decision 2026-11-23) |
| Closure-occupancy context | s06b `s06b_llm_context.json` | LLM context, observation not rule, no look-ahead |
| Heating schedule observation | s07b | rises at 05–07, 18, 22 h in empty rooms; LLM context only |
| Building energy | c07 (`building_energy_hourly`) | **not in the room simulation**; only for the kWh what-if (e01, later) |

## 3. Scenarios

| | Weekly plan (which days / blocks to keep warm) | On the day (when to start heating) |
|---|---|---|
| **S0 today** | none: today's measured operation | today's operation |
| **S1-rule** (non-LLM reference) | C2 closure blocks + P3 rolling profile (s06): a day is "setback" if the room was unused on ≥ half of its last 8 same weekdays (min 3), or it is in a confirmed closure block | optimal start: learned arrival + needed warm-up lead |
| **S1-LLM** | weekly LLM planner (section 7) | same on-day controller as S1-rule |
| **Oracle** (upper bound) | perfect knowledge of the coming week's occupancy | perfect arrival time |

- S1-rule and S1-LLM share the **same on-day controller and plant model**, so any difference comes from the weekly plan alone.
- **Presence safeguard** (added 2026-11-24 after s09, part of the on-day controller): if a 15-min stay is seen in an hour the plan called empty, the setback ends for the rest of that local day. The warm-up starts at that hour, with no look-ahead.
  - It protects against any planner error (rule, LLM, calendar change).
  - In s09 it is the scenario `C2_safeguard` (S1-rule + safeguard): plan-miss hours fall by 82 % for −0.38 points of saving.
  - It is the reference for the LLM, so the comparison is **S1-LLM + safeguard vs C2_safeguard**.
  - Variants (off / no-night / hold) are sensitivity runs (section 9).
- The non-LLM reference uses the calendar only through the confirmed closure blocks (C2). The LLM gets the full calendar plus context. **[decide]** Should S1-rule also get C2? s06 showed C2 alone captures about 90 % of the oracle value, so including it makes the LLM comparison much harder (and fairer). Proposed: yes, and also report a "no calendar" rule (P3 only) as a second reference.

## 4. Plant model (per room, per hour)

Each scenario produces an hourly indoor temperature `T_S` for every room. The plant works in three modes.

1. **Comfort mode:** the room follows today's operation: `T_S1(h) = T_S0(h)`.
   - **[decide] D1:** `T_S0` = the **measured** temperature (faithful; model error cannot inflate the saving). The M3 model only fills hours without a measurement, and those hours are flagged. *This departs slightly from decision (e), which used M3 for all of S0.* M3-for-all will be run as a sensitivity.
2. **Setback mode:** the heating is off and the room cools freely towards outdoors:
   `T(h+1) = T(h) − (1 − e^(−1/τ)) · (T(h) − T_out(h))`.
   The heating holds a **floor of 16 °C** (decision a; 15 / 17 °C as sensitivity). People's body heat is ignored, which is conservative.
3. **Recovery mode:** the heating restarts so the room is back at comfort − 0.5 °C at the planned arrival.
   - Start time = planned arrival − (comfort − 0.5 − T) / warm-up speed, rounded up to whole hours.
   - During recovery, T rises at the room's warm-up speed. *As implemented in s09 v2 (2026-11-24):*
     - the warm-up aims at **`T_S0` at the planned arrival hour**, not at each hour's `T_S0`. v1 capped it at each hour's `T_S0`, which held it down while today's heating was still cool (the artifact found by s09b);
     - a room that is already at or above that target keeps following the setback rule (no heating yet);
     - if the room is not back at `T_S0` by the arrival, the warm-up continues into the comfort hours ("late"). It stops as soon as the room has caught up with `T_S0`, and from then on the room follows `T_S0`.

**Saving metric** (decision f):

    saving % = 1 − Σ(T_S1 − T_out) / Σ(T_S0 − T_out)   over test heating-season hours

- This is summed over rooms (each room weighted by its own gap), and also given per room and per family.
- Why the proxy is valid: in a 1R1C room the heat input over a full cycle equals the heat lost, and that loss is proportional to Σ(T − T_out). So re-heating after a setback is **already included**: the room was colder, so it lost less.
- The proxy gives a %, not kWh. The kWh conversion comes from the building data (e01, later).

**Setback trigger** (decision c): setback is applied only when the plan expects the room to be empty for **≥ 2 h**. In version 1 (s09) a window is every run of planned-empty hours: whole setback days, plus the hours before the planned arrival on heat days, joined across nights, weekends and closures. **Evenings of heat days stay as today**, because there is no departure prediction yet. This leaves evening savings out (conservative). A departure prediction is a later extension. Room-days without a plan stay as today.

## 5. τ: the three-case band (s07, s07b)

| Case | Setbacks < 24 h | Setbacks ≥ 24 h (weekends, closures) |
|---|---|---|
| Optimistic | room `tau_opt_h` (p25, ~139–158 h) | room `tau_opt_h` |
| Central | room `tau_cons_h` (median, ~211–214 h) | room `tau_cons_h` |
| Pessimistic | room `tau_cons_h` | family `tau_pess_h` (Elsys 925 h, RN2483 527 h) |

- Rooms with fewer than 3 free-cooling stretches use their family's values (`tau_source` = family, 11 rooms).
- **Why the truth is probably between central and pessimistic:**
  - short cool-downs also lose the day's warmth from people, equipment and sun, so they look too fast;
  - long ones still include the heating schedule (s07b), so they look too slow.
- Main results are given as the band. The central case is **not** called "the expected value".

## 6. Comfort: occupied on setback

A setback is a comfort risk when people are there while the room is too cold. These are always called **"occupied on setback"**, never "cold days".

| Metric | Definition |
|---|---|
| occupied-on-setback hours | hours with real occupancy (15-min rule; single slot as sensitivity) where `T_S1 < comfort − 0.5` |
| degree-hours below comfort | Σ max(0, comfort − 0.5 − T_S1) over occupied hours |
| affected room-days | days with ≥ 1 such hour |
| cause | `plan_miss` (day planned as setback, room was used) / `late_recovery` (planned warm, arrival earlier than planned) |
| S0 reference | the same metrics for today's operation, so only the **extra** discomfort is reported |

## 7. The weekly LLM planner (S1-LLM)

**Cadence:** every Monday 00:00 local, one plan per room for the next 7 days. Only data from before that Monday may be used. The calendar is fully known in advance (published), but occupancy is not.

**Input** (fixed JSON, C-portable, one call per room or a batch of rooms):
- `room`: id, family, `tau_cons_h`, warm-up speed, comfort.
- `history`: the last 8 weeks, per weekday: used yes / no / unknown, and 15-min arrival hour.
- `calendar`: the coming 7 days from k02: period, `university_closed`, closure block, event.
- `context`: s06b observations **for closures that ended before this week only**, and the s07b heating-schedule observation. Both are marked `kind = "observation"`, not rules.
- `instructions`: aim (avoid heating empty rooms), the comfort risk (occupied on setback), and that the planner must use its own evidence and must not assume a room used last year will be used this year.

**Output** (fixed JSON schema, validated):

    {"room_id": "...", "week_start": "YYYY-MM-DD",
     "days": [{"date": "YYYY-MM-DD", "plan": "heat" | "setback", "arrival_h": 0-23 | null,
               "confidence": "low" | "medium" | "high", "reason": "short text"}]}

- If the output is invalid, or a day is missing, the controller falls back to the S1-rule plan for that day. The fallback is counted and reported.
- **Model:** a small GGUF model under llama.cpp on the laptop now, the Pi later. **[decide]** Which model: candidates are to be listed with name, source and size before any download (needs your OK).
- **Energy:** measure the LLM's run time × power for one weekly run (laptop now, Pi later). It is reported separately from the pipeline energy, and compared with the saving in kWh (from e01): the payback principle.

## 8. Protocol

- **Rooms:** all 85 Elsys + RN2483 rooms. The 4 slow-reacting Elsys sensors (s07b) are included. Sensitivity: rerun without them.
- **Weeks:** every Monday-starting week whose days fall in the test heating season. About 22 weeks, including the 2025 Christmas closure and spring break 2026 (only up to 4 Mar).
- **Learning:** the planners' history may use train and test data, but only from before each simulated week (rolling).
- **History covers the full year (option A, 2026-11-24):** the look-back reads `s05d_room_day_history.csv` (all months, s05 definitions), so the first test weeks look back into August / September. Planning and scoring stay on the heating season. Main reference after the re-run: C2_safeguard 2.70 % (72 unflagged rooms, central τ).
- **Hours without a measured indoor temperature:** filled by M3 and flagged; results are also given for fully measured hours only.

## 9. Sensitivity runs

| Parameter | Main | Variants |
|---|---|---|
| τ | three-case band | (already a band) |
| setback temperature | 16 °C | 15, 17 °C |
| arrival definition | 15-min stay | single slot (comfort-safe) |
| minimum empty window | 2 h | 4 h |
| S0 source | measured + M3 fill | M3 for all |
| rooms | all 85 | without the 4 slow sensors; Elsys only; RN2483 only |
| reference planner | C2 + P3 | P3 only (no calendar) |
| presence safeguard (added 2026-11-24) | all-day: a 15-min stay in a planned-empty hour ends the setback for the rest of the day | off; no-night (no trigger before 05:00); hold (heat while occupied + 2 h). Central τ, 16 °C floor only; the main reference is fixed in advance, not picked from the results |

## 10. Results to report (decision h)

1. **Saving %** per scenario (S1-rule, S1-LLM, oracle), as a τ band, split into weekdays, weekends and closures.
2. **Comfort:** occupied-on-setback hours, degree-hours and room-days versus S0, with their causes.
3. **Sensitivity** table (section 9).
4. **Christmas line:** saving % over the 2025 closure on its own.
5. **Building Christmas what-if** (e01): today's heat during the closure, and what the room saving % would mean in MWh. A what-if only, because there is no sensor → building map.
6. **kWh range** (e01) per building, with **pipeline and LLM energy kept separate** (sensors, gateway, Pi, LLM run).
7. **Caveats:** the τ band, one sensor = one room, no building map, coarse heat data, heating schedule seen only indirectly, test season ends 4 Mar.

## 11. Implementation steps (each written, shown and run only with your OK)

| Step | Script | What it does |
|---|---|---|
| s08 | `s08_plant_and_s0.py` | builds S0 (measured + M3 fill); checks the plant by replaying s02 cool-downs. **Done 2026-11-23** |
| s09 | `s09_rule_planner.py` | planners P0_start_only, P3_no_calendar, C2_rule (S1-rule), oracle and C2_safeguard, from s06's day predictions; on-day controller; saving and comfort for the τ band (measured hours, D6). **Done 2026-11-24 (v2):** C2_rule 2.97 %, C2_safeguard 2.59 %, oracle 3.20 % (central); see README |
| s10a | `s10a_prompt_test.py` + `llm_planner.py` | constrained-JSON prompt tested on 2 rooms × 3 weeks × 3 models. **Written, not run** |
| s10 | `s10_llm_planner.py` | builds the input JSON per room-week, calls llama.cpp, validates the output, logs run time |
| s11 | `s11_results.py` | all items in section 10, plus sensitivity |
| e01 | `analysis/energy/e01_building_check.py` | building heat vs degree-days, weekend / closure set-back check, kWh conversion |

s10 needs an LLM on the laptop first: model name, source and size to be approved before downloading.

## 12. Known limits of this design

- Rooms are sensors. Rooms next to each other influence each other, which is ignored.
- The plant is 1R1C with a single τ per room. s07b shows real cooling is slower over days, which is why τ is reported as a band.
- No ventilation, solar or people gains in setback mode. They would make the room warmer, so less heating would be needed: conservative for saving, optimistic for comfort.
- Heat input is not measured per room. The saving is a proxy % until the kWh conversion.
- S0 includes today's heating schedule, including the restarts in empty rooms seen in s07b. That is exactly what S1 removes.

## 13. Decisions (accepted by the user 2026-11-23, all as proposed)

| # | Question | Decision |
|---|---|---|
| D1 | S0 = measured (M3 fills gaps) instead of M3 for all | **accepted:** measured + M3 fill (flagged); M3-for-all as sensitivity. Replaces decision (e) for S0 |
| D2 | Does S1-rule get the confirmed closure blocks (C2)? | **accepted:** yes, plus a P3-only (no calendar) reference |
| D3 | Pessimistic τ only for setbacks ≥ 24 h | **accepted:** τ chosen once per setback window from its planned length |
| D4 | LLM model choice | **accepted:** list candidates (name, source, size) first; see section 14 |
| D5 | Weekly plan granularity | **accepted:** day plan (heat / setback) + planned arrival hour |
| D6 | Which hours count for saving and comfort | **accepted (2026-11-23):** measured S0 hours only. M3-filled hours (mostly months-long sensor outages) only keep the plant continuous; results including them are a side note |

## 14. LLM candidates (D4, for the user's choice; nothing downloaded yet)

**Where the LLM can run:**
- **Thingy:53** (nRF5340: 1 MB flash, 512 KB RAM) **cannot run any LLM.** The smallest candidate is about 800 MB. Its role is sensing and event triggers. It receives the compiled weekly plan as a tiny table (7 days × mode + arrival hour, about 20 bytes over BLE) and can apply it locally.
- **Pi 5 (16 GB) + AI HAT+ 2 (Hailo-10H, 8 GB)** has two paths:
  - CPU via llama.cpp: runs the **same GGUF file** as the laptop, so results match exactly.
  - Hailo-10H via hailo-ollama / HailoRT: only Hailo's **precompiled** models, with a context of **2,048 tokens**. The Pi currently has hailo-h10-all **5.1.1** (with qwen2:1.5b pulled).
- **Laptop (dev):** llama.cpp with the GGUF.

**Selection rule:** a candidate must exist both as a GGUF (laptop and Pi CPU) and in Hailo's GenAI model zoo (Pi NPU). Then one model family runs on all three paths.

**Prompt budget:** the weekly planner prompt plus its answer must fit in **2,048 tokens** (the Hailo limit). One call per room-week (about 1,200 in + 400 out) is therefore the design.

| Candidate | GGUF file (source, size, license) | Hailo-10H | Notes |
|---|---|---|---|
| **Qwen2.5-1.5B-Instruct** | `qwen2.5-1.5b-instruct-q4_k_m.gguf` (Qwen official, 1.12 GB, Apache-2.0) | yes, > 5.1.1 (1.64 GB) | Works on all three paths **without** upgrading the Pi. Good JSON-following for its size. **Proposed primary** |
| **Qwen3-1.7B** | `Qwen3-1.7B-Q4_K_M.gguf` (unsloth, community quantisation, 1.11 GB, Apache-2.0); official Qwen repo only has Q8_0, 1.83 GB | yes, > 5.2.0 (1.79 GB) | Strongest of the small ones. "Thinking" mode must be switched off (it costs energy). Hailo path needs a Pi package upgrade later. **Proposed comparison** |
| Llama-3.2-1B-Instruct | `Llama-3.2-1B-Instruct-Q4_K_M.gguf` (bartowski, community, 808 MB, Llama 3.2 Community License) | yes, > 5.2.0 (1.79 GB) | Smallest and fastest (about 6–13 tok/s on a Pi 5 CPU, reported); weaker reasoning; more restrictive license |
| Qwen2-1.5B-Instruct | `qwen2-1_5b-instruct-q4_k_m.gguf` (Qwen official, 986 MB, Apache-2.0) | yes, > 5.1.1 (1.56 GB); **already on the Pi** | Oldest; useful as a fallback / floor |

**Left out:**
- DeepSeek-R1-Distill-Qwen-1.5B: long reasoning chains cost energy;
- Qwen2.5-Coder: built for code;
- Qwen3-4B-Instruct-2507: needs Hailo ≥ 5.4, 4.2 GB, slower;
- Llama-3.2-3B: not in the current Hailo table;
- Qwen2-1.5B-Function-Calling: 2.99 GB on Hailo; not needed with a fixed JSON schema.

**Caveat:** the GGUF (Q4_K_M) and the Hailo HEF (A8W4) are different quantisations, so laptop answers are close to, but not identical to, Pi-NPU answers. The Pi CPU path is identical. Plans will be re-checked on the Pi later.

**Sources (read 2026-11-23):**
- Hailo GenAI model zoo, `docs/MODELS.rst` (main branch, HEFs under v5.5.0);
- the Hugging Face file listings of the repos above;
- Pi 5 speed figures from community benchmarks (not verified by us).

### 14b. Extra options checked on the user's request (DeepSeek, Ternary Bonsai)

| Option | File (source, size, license) | Hailo-10H | Runtime | Assessment |
|---|---|---|---|---|
| DeepSeek-R1-Distill-Qwen-1.5B | Q4_K_M GGUF (community builds, e.g. second-state, 1.12 GB, MIT); Hailo HEF 2.37 GB | yes, > 5.1.1 | upstream llama.cpp; hailo-ollama | Always writes a long reasoning chain before answering. That uses several times more tokens, and so more energy, per plan, and can overflow Hailo's 2,048-token context. Its base is Qwen2.5-Math, so instruction / JSON following is weaker. **Optional "does reasoning help?" experiment only.** Larger DeepSeek models are far too big for the Pi |
| **Ternary-Bonsai-1.7B** (PrismML, 1.58-bit weights from Qwen3-1.7B) | `Ternary-Bonsai-1.7B-Q2_0_g64.gguf` (prism-ml, 490 MB, Apache-2.0) | **no** (Hailo runs only its own precompiled models) | **upstream llama.cpp** (g64 file) | About 2.3× smaller than Qwen3-1.7B Q4_K_M, so less memory traffic and probably less energy per token on the Pi CPU (no Pi figures published). Quality vs full Qwen3-1.7B (model card): avg 58.5 vs 66.6; IFEval 70.1 vs 70.3 (same instruction following); BFCLv3 51.0 vs 71.8 (weaker structured / tool output). **Proposed as the CPU-path energy candidate**: a direct ternary-vs-normal comparison with Qwen3-1.7B |
| Ternary-Bonsai-4B | `Ternary-Bonsai-4B-Q2_0.gguf` (prism-ml, 1.07 GB, Apache-2.0) | no | **PrismML's llama.cpp fork only** (upstream "coming soon") | Same size as Qwen2.5-1.5B Q4 but clearly stronger (avg 70.7). Needs a third-party fork, which means more risk and an exception to our "don't execute downloads" rule. **Later, once upstream supports it** |
| Inkling-2-Mini (Thinking Machines, released 2026-11-20; looped MoE, 26.4B total / 5.4B effective active, text + image) | smallest GGUFs (unsloth, Apache-2.0): UD-IQ1_S 7.76 GB, UD-IQ2_XXS 8.49 GB, UD-Q2_K_XL 9.14 GB; recommended UD-Q4_K_XL 17.6 GB | no | needs Unsloth's llama.cpp fork (b12631) for the main files, or the `Mainline_Support` files with a mainline build that supports looped layers (our b12359 predates the model) | Far stronger model. But Q4 (17–18 GB) does not fit the laptop (15.7 GB RAM, 6 GB VRAM) or the Pi (16 GB). 2-bit (~9 GB, ~91 % top-token agreement with 8-bit) might just fit, but would be roughly 10× slower and costlier per token than the 1.7B models. Reasoning cannot be fully switched off, and long reasoning loops are a known issue. **Not a deployment candidate. User decision 2026-11-23: ignored, not downloaded** |
| Ternary-Bonsai-2-2B | 0.43–0.55 GB + vision projector | no | fork, or upstream ≥ b11556 for Q2_0 | Vision-language model, thinking on by default. Not needed |

**Why the CPU path matters:** the plan v2 (2026-11-20) said that if Hailo's idle power is high, the LLM runs on the Pi CPU via llama.cpp. In that case the HAT can stay off, which helps the payback. Ternary models are made for exactly that path.

### 14c. Model set and selection (agreed 2026-11-23)

**All three suggested models will be downloaded and compared:**
- Qwen2.5-1.5B-Instruct (Q4_K_M, 1.12 GB);
- Qwen3-1.7B (Q4_K_M, 1.11 GB, thinking off);
- Ternary-Bonsai-1.7B (Q2_0_g64, 490 MB).

They go onto the laptop first; the Pi stays off for now. **The best one is chosen for deployment.** Every download still needs the user's OK, with exact file names and sizes, including llama.cpp itself.

**Selection, in this order** (run in s10 / s11 on the same rooms and weeks):
1. **Reliability:** share of valid JSON plans; the fallback rate must be low (target ≤ 5 % of room-days).
2. **Plan quality:** saving % and occupied-on-setback compared with S1-rule (C2 + P3). The LLM must beat the reference to be worth running at all. *Updated 2026-11-24 after s09:* both run with the presence safeguard, so the comparison is **LLM + safeguard vs C2_safeguard**, mainly on comfort at equal saving (C2 already reaches 93 % of the oracle's saving).
3. **Energy per weekly run:** run time × power. Measured on the laptop now as a ranking only; final numbers come from the Pi (CPU via llama.cpp, and Hailo where the model exists).
4. **Fit on the target path:**
   - Qwen2.5 runs on Hailo today;
   - Qwen3 runs on Hailo after a package upgrade;
   - Ternary-Bonsai runs on the CPU only, which allows the HAT to stay off.
5. **Payback:** the chosen model's yearly energy must be clearly below the energy it saves (kWh from e01).

If two models tie on 1–2, the one using less energy wins. If no LLM beats S1-rule after its own energy cost, that result is reported honestly: the rule-based planner is deployed, and the LLM keeps only the reporting role (R4).

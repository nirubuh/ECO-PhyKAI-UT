# System architecture and baseline plan: ≥30 % less energy than the status quo

*Version 2, 2026-11-20. Planning only: no code run, nothing installed. Numbers marked "estimate" come from datasheets or public reviews and must be replaced by our own measurements.*

**Decisions so far**
- **D1 (decided): the baseline has no LLM.** B0 = the status quo: always-on 5-min sensing and sending, and the gateway processes every reading.
- **The user's principle:** the LLM must help **reduce** energy compared with the status quo and must **never add** to it. The predictive models must be efficient too.

Constraints:
- **Hardware:** only the Thingy:53, the Pi 5 + AI HAT+ 2 (Hailo-10H) and the laptop. No PPK2.
- **Data:** the cleaned tables, using the test months (2025-09-01 → 2026-03-04).

---

## 1. The rule that follows from the decision: every component must pay for itself

Because B0 has no LLM, every AI part we add **starts with an energy debt**: its own cost. It may only stay in the system if it removes more energy than it costs:

```
Payback test for every AI component C (LLM, forecaster, on-node model):

     E_saved_by(C)   ≥   E_cost(C)                     per room-day, measured on the replay
     └─ energy the       └─ its own compute + any extra idle power it causes
        system no longer    (e.g. Hailo idle, if the HAT is only switched on for the LLM)
        spends because
        of C's decisions

If a component fails the test → simplify it, call it less often, move it (Hailo ↔ CPU), or remove it.
```

And for the whole system:

```
E_pipeline(B4)  ≤  0.70 × E_pipeline(B0)          (the 30 % target)
E_pipeline(B4)  ≤  E_pipeline(B4 without LLM)     (the LLM must not add energy)
```

**What counts in `E_pipeline`** (D2, recommended):
- node energy;
- plus gateway energy **above the Pi's own idle**;
- plus **Hailo idle**, if the HAT is powered only for the LLM. B0 doesn't need the Hailo, so its idle is a cost of our design, not a shared floor.
- The Pi's own idle (~2–3.6 W, estimate) is the same in every design, so it's reported separately.

---

## 2. Where the 30 % comes from (without the LLM doing the saving alone)

Without an LLM in B0, the saving has to come from **sensing, radio and inference**. These are the levers, in expected order of size (to be confirmed by measurement):

| Lever | B0 (status quo) | Our system | Where it saves |
|---|---|---|---|
| **L1 BLE link mode** | connection kept open all day (estimate: µA-level continuous draw on node and gateway) | **no standing connection**: the node advertises / connects only when it has something to send | node, all day long |
| **L2 Event-triggered sending** | 306 msgs per room-day | rule P3h: ~37 msgs per room-day (−88 %, replay on the test months) | node radio + gateway receive |
| **L3 Adaptive sensing** | sensor read every 5 min, 24/7 | longer interval when the room is empty and stable (nights, weekends: 69 % of hours are unoccupied) | node sensor current (BME688 and light sensor wake-ups) |
| **L4 Event-triggered inference** | model run on every reading | model run only when a message arrives or a decision is due | gateway CPU |
| **L5 Efficient models** | — | the smallest model that meets the accuracy target (§4) | gateway CPU, node |
| **L6 Dual prediction** (later) | — | node and gateway share a tiny RC model; the node sends only when reality differs from the prediction | radio, beyond P3h |

**Why L1 may matter more than L2:** a single BLE packet costs only microjoules (estimate). A connection kept open has a radio event every connection interval, all day, whether or not there is data. Nordic's Online Power Profiler will tell us how big that is for our settings. If it's large, **the biggest node saving is not keeping the link open**, and fewer packets come second.

**Honest risk:** if the Thingy's energy is dominated by its sleep current and always-on sensors, levers L1–L3 save a smaller share, and 30 % on the node alone may be hard. The first energy table (work step 5) answers this. The contingency is in §7.

---

## 3. The LLM: how it can save energy instead of costing it

An LLM call costs roughly **40–80 J** (estimate). A sensor reading or a radio packet costs millijoules or microjoules. So **the LLM must never sit in the per-reading loop.** It earns its energy only by making decisions that remove **many** small costs, and by being called **rarely**.

### 3.1 The LLM's roles, ranked by energy payback

| Role | What it does | How often | Why it can pay back |
|---|---|---|---|
| **R1 Sensing-policy planner** (main role) | Reads a compact weekly profile per room (occupancy pattern by hour and weekday, thermal stability, message rates, holidays) and writes a **per-room sensing policy**: sampling interval per time band, deadbands, heartbeat. For example: "Room X: empty Sat–Sun and 20:00–07:00 → sample every 30 min, heartbeat 3 h" | **once a week**, all rooms in one or a few batched calls | One call (~60 J) controls a week of sensing for ~90 rooms (≈ 0.1 J per room-day). Every avoided wake-up repeats thousands of times |
| **R2 Rule compiler** | Turns R1's reasoning into **plain rules / lookup tables** that run on the node and the CPU at near-zero cost. At runtime there is no LLM in the loop | with R1 | The LLM's cost is paid once; the savings repeat every 5 minutes |
| **R3 Exception handler** | Only when the rules can't decide: a sensor gone silent, readings that contradict the policy, a sudden schedule change | rare (target: a few per week for the building) | Fixes a wrong policy early, before it wastes energy or misses occupancy |
| **R4 Building-energy advisor** | A weekly, human-readable report: lights on in empty rooms, rooms warm while empty, suggested setback hours | once a week, one call | Saves **building** energy (kWh), which is far larger than pipeline energy. It doesn't count towards the pipeline 30 % (no HVAC data); reported separately as proxy KPIs |

**What the LLM does not do:** answer per reading, per room per hour, or anything a rule can answer.

### 3.2 Making each call cheap

| Measure | Effect |
|---|---|
| **Batching**: all rooms (or a group) in one prompt | 1 call instead of ~90 |
| **Short structured output**: JSON policy fields only, ~30–80 tokens | 2–4× less than free text |
| **Smallest model that does the job**: Llama-3.2-1B (fastest on the Hailo, 9.8 tok/s) or Qwen2-1.5B; a bigger model only if the small one fails the quality check | fewer joules per token |
| **Decision cache**: if a room's weekly profile hasn't changed meaningfully, reuse last week's policy without calling the LLM | many weeks need **no** call |
| **Event budget**: a hard cap on LLM energy per day (e.g. ≤ 1 % of the measured savings); the gateway refuses calls beyond it and falls back to rules | the LLM can never eat the savings |

### 3.3 Hailo or CPU? The Hailo's idle power is the trap

- With only a few LLM calls a **week**, the per-call energy hardly matters.
- **What matters is any power the Hailo draws while waiting.** One unverified source says ~1.2 W idle, which is ≈ 104 kJ/day. That is more than all the pipeline savings of ~90 rooms combined (estimate: kilojoules per day).
- **So the choice is:**
  - **(a)** keep the HAT in its lowest-power state and wake it only for a call, if its idle draw turns out to be small; or
  - **(b)** run the rare LLM call **on the Pi's CPU** (llama.cpp) and leave the Hailo unused or unpowered.
- **This is the first thing to measure on the Pi** (work step 3). If (a) fails, choose (b). The design works either way, because the LLM only runs weekly.

### 3.4 Proving the LLM is worth it (not just that it works)

A simple statistical tuner could also set per-room sampling intervals, for example "sample slowly in hours that were empty in ≥90 % of past weeks". So the replay compares:

| Variant | Policy comes from | Shows |
|---|---|---|
| B2 | fixed rule P3h for all rooms | the bar without any tuning |
| B4-algo | per-room policy from a simple statistical tuner | what tuning alone saves |
| **B4-LLM** | per-room policy from the LLM (R1 + R2) | whether the LLM beats the simple tuner, **after paying for its own calls** |

**If B4-LLM is not better than B4-algo once its cost is included, the LLM moves out of the control path** and keeps only R4 (the weekly report). That's an honest result, not a failure.

---

## 4. Efficient predictive models

The same payback rule applies. A model is chosen by **energy per prediction × predictions per day** against **what its predictions save**, not by accuracy alone.

### 4.1 Model ladder: start at the bottom, move up only if needed

| Level | Model | Where | Cost per prediction (estimate) | Use |
|---|---|---|---|---|
| 0 | **Persistence** (next = last) | node / CPU | ~0 | the receiver's default; already used by P3h |
| 1 | **RC thermal model** (1R1C: a few parameters fitted per room) | **node** and CPU | microseconds, a few multiplications | temperature prediction; dual prediction (L6); physics prior |
| 2 | **Occupancy profile** (probability by hour × weekday, per room) | CPU (lookup table) | ~0 | adaptive sensing (L3); input to R1 |
| 3 | Linear / ridge regression or a small gradient-boosted tree (LightGBM, a few dozen trees) | CPU | sub-millisecond | only if levels 1–2 miss the accuracy target |
| 4 | Small neural net (GRU/TCN, int8) | CPU, or Thingy if tiny | milliseconds | only if level 3 fails |
| ref | TTM / Chronos-Bolt | laptop, **offline only** | — | accuracy reference; never deployed unless it pays back |

### 4.2 Efficiency rules for every model

1. **Run on events, not on a timer**: when a message arrives, or when a decision is due (e.g. "will this room be empty for the next hour?" at the start of a sensing interval).
2. **Smallest model that meets the target**:
   - temperature error ≤ the deadband (0.2 °C) over the prediction horizon;
   - occupancy: no missed arrivals.
3. **Fit offline, run cheap**: training happens on the laptop (one-off, reported but amortised). Only the fitted parameters or tables go to the node or Pi.
4. **Report energy per prediction and predictions per day** for each model, measured on the Pi and estimated for the Thingy.
5. **Use one shared RC model on node and gateway** where possible (dual prediction), so a single tiny model serves both sending and forecasting.

---

## 5. The architecture (revised)

```
 ┌────────────────────────── NODE (per room) ─────────────────────────────┐
 │ Thingy:53 (lab node) / campus sensors replayed from data (~90 rooms)   │
 │  • sense on the room's POLICY timer (e.g. 5 min busy hours, 30 min     │
 │    empty nights)                                    [L3, set by R1/R2] │
 │  • occupancy: motion + 5-min hold, or presence                         │
 │  • SEND only if: deadband exceeded / occupancy changed / heartbeat     │
 │    [L2]; later: only if the RC prediction is wrong [L6]                │
 │  • no standing BLE connection; advertise/connect on demand        [L1] │
 │  • policy table received rarely (weekly) from the gateway              │
 └──────────────────────────────┬─────────────────────────────────────────┘
                                │ BLE, only when there is news
 ┌──────────────────────────────▼──────── GATEWAY: Pi 5 CPU ──────────────┐
 │  A receive + store; hold last value / RC prediction per room           │
 │  B FAST LOOP (rules + level 0–2 models), only on received messages [L4]│
 │  C weekly: build compact room profiles → (decision cache) →            │
 │    LLM call only if a profile changed                                  │
 │  D guardrails + energy budget for the LLM; rules as fallback           │
 │  E energy logger (PMIC) + event counters                               │
 └──────────────────────────────┬─────────────────────────────────────────┘
                                │ weekly, batched (+ rare exceptions)
 ┌──────────────────────────────▼──────── LLM (Hailo, or CPU if cheaper) ─┐
 │  R1 policy planner → R2 rules/tables   R3 exceptions   R4 weekly report │
 │  input: compact JSON profiles (< 2048 tokens); output: short JSON       │
 └─────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Baselines (revised; all on the same test months)

| ID | Name | Sensing | Sending | Gateway models | LLM | Purpose |
|---|---|---|---|---|---|---|
| **B0** | **Status quo** | every 5 min | every reading, standing connection | on every reading | **none** | the 30 % reference |
| B1 | Fixed 15 min | every 15 min | every reading | every message | none | naive downsampling (hurts occupancy) |
| **B2** | Rule P3h | every 5 min | P3h, no standing connection | on messages | none | the non-AI bar |
| B3 | Offload all | every 5 min | every reading | the gateway decides | none | shows what node-side filtering adds |
| B4-algo | Tuned by algorithm | per-room policy (statistical tuner) | P3h | levels 0–2 | none | tuning without an LLM |
| **B4-LLM** | **Our system** | per-room policy (LLM R1 + R2) | P3h (later + dual prediction) | levels 0–2 | weekly + exceptions | the candidate |
| B4-LLM-CPU | Same, LLM on the CPU | as B4-LLM | | | llama.cpp, Hailo unused | Hailo vs CPU (§3.3) |

**Quality must not fall** (the same checks for all):
- temperature error at the receiver below 0.1 °C on average;
- occupancy agrees with `data/derived/occupancy_5min` (directly observed answers);
- **no delay when someone arrives**;
- adaptive sensing must not miss an arrival: occupancy events are always sent at once, whatever the sensing timer.

**Results reported per variant:**
- `E_pipeline` per room-day, and its saving vs B0;
- the LLM's own cost and its net saving vs B4-algo;
- energy per prediction for each model;
- the building-energy proxies (R4).

---

## 7. Measurement without extra hardware (unchanged method, new priorities)

| Priority | What | How |
|---|---|---|
| **1** | **Hailo idle power** (decides §3.3) | Pi 5 `vcgencmd pmic_read_adc`: Pi idle with HAT idle vs. HAT unused. First check whether the HAT's draw appears in the measured rails |
| 2 | Energy per LLM call (Hailo and CPU), per model prediction (levels 0–3) | PMIC at ~1 Hz, ∫ (P − P_idle) dt |
| 3 | Node: standing BLE connection vs. advertise-on-demand; sensor read costs | Nordic Online Power Profiler + nRF5340 / BME688 / BH1749 datasheets; firmware event counters |
| 4 | Whole fleet on the gateway | **hardware-in-the-loop replay**: test-month messages of ~90 rooms fed through the real gateway on the Pi under each baseline |
| optional | Node reality check | battery-voltage drop over several days: B0 firmware vs. P3h firmware |

---

## 8. Work plan (each step: explain → you approve → run)

| # | Step | Output |
|---|---|---|
| 1 | **Replay counts** on the cleaned test data for B0, B1, B2, B3: sensor reads, messages, model runs per room-day + quality checks | `analysis/baseline/` |
| 2 | **Occupancy profiles + statistical tuner** (B4-algo) on the train months, replayed on the test months | counts + quality for B4-algo |
| 3 | **Pi energy probe**: Hailo idle, LLM call (Hailo / CPU), model predictions | unit costs, gateway |
| 4 | **Thingy energy model**: BLE modes, sensor reads | unit costs, node (estimates) |
| 5 | **First energy table**: B0 → B4-algo; is ≥30 % reachable without any LLM? | the 30 % answer (estimate) |
| 6 | **LLM policy planner** (R1 + R2): prompt, JSON schema, batched weekly call; replay as B4-LLM | net saving of the LLM vs B4-algo |
| 7 | **RC model** per room (level 1); dual prediction replay (L6) | messages beyond P3h, energy per prediction |
| 8 | Hardware-in-the-loop replay on the Pi for B0, B2, B4-algo, B4-LLM | measured gateway energy |

**Go / no-go points**

| After | Question | If no |
|---|---|---|
| 3 | Is Hailo idle ≤ a few % of the expected savings? | Run the LLM on the CPU; the Hailo stays unused (or is used only for vision) |
| 5 | Does B4-algo reach ≥30 % vs B0 without any LLM? | Focus on the node levers (L1, L3); report the honest number |
| 6 | Does B4-LLM beat B4-algo **after** its own cost? | The LLM keeps only the weekly report (R4) |
| 7 | Does the RC model beat persistence enough to pay for itself? | Keep persistence (P3h) |

---

## 9. Decisions (D2–D6 accepted as recommended on 2026-11-20)

| # | Decision | Agreed |
|---|---|---|
| D2 | What counts in the 30 % | Node + gateway above Pi idle **+ Hailo idle if it's on only for the LLM**; Pi idle reported separately |
| D3 | Rooms in the replay | All Elsys + RN2483 sensors active in the test months; desk sensors as extra presence input |
| D4 | Hardware-in-the-loop replay on the Pi | Yes |
| D5 | Order of work | Step 1 (data-only replay counts), then step 3 (Hailo idle) as early as possible, because it decides Hailo vs CPU |
| D6 (new) | LLM call frequency | Weekly planning + exceptions, with a daily energy budget |

## Sources
- [Raspberry Pi AI HAT+ 2 announcement](https://www.raspberrypi.com/news/introducing-the-raspberry-pi-ai-hat-plus-2-generative-ai-on-raspberry-pi/)
- [Jeff Geerling: AI HAT+ 2 review (Hailo ~3 W, CPU 10 W limit)](https://jeffgeerling.com/blog/2026/raspberry-pi-ai-hat-2)
- [Hailo-8/10H 2.5 W figure (heise)](https://heise.de/-11136612)
- [AI HAT+ 2 idle 1.2 W (faceofit, unverified)](https://www.faceofit.com/?p=18197)
- [Hailo forum: measuring Hailo-10H power](https://community.hailo.ai/t/hailo-10h-measure-power-draw/18619/4)
- [Arm learning path: Pi 5 energy per token via the PMIC](https://learn.arm.com/learning-paths/cross-platform/rpi5-energy-per-token/read-the-pmic/)
- [Pi 5 PMIC power script (jfikar)](https://github.com/jfikar/RPi5-power)
- [Pi power consumption compared (raspberry.tips)](https://raspberry.tips/en/faq/raspberry-pi-power-consumption-update-2026-all-models-compared)
- Hailo model table (tokens/s): [hailo_model_zoo_genai](https://github.com/hailo-ai/hailo_model_zoo_genai)

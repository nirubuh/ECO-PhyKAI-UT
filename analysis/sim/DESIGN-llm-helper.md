# Design: Module F — Optional Weekly CPU-Only LLM Building Advisor (`f01`), 2026-11-30

## 1. Why (fitting the v3 system design & payback rule)
- In `s10` / `s15`, running 1.5–1.7 B LLMs per room per week inside the heating control loop lost to deterministic rules on both energy (`1.26–2.03 %` vs. `2.92–3.06 %`) and comfort (`1,178–1,566` vs. `481–494` cold hours), while consuming ~6–8 h of CPU per season (1,817 calls).
- Meanwhile, **deterministic rules still have blind spots that only physical CFM action can fix**:
  1. **Stuck-on / always-occupied sensors** (7 flagged rooms in test saving `0.00 %` + 18 dark late-stay rooms) where neither `VT10` nor `b04` can save energy until a human inspects the sensor;
  2. **Overheated empty rooms** (`> 22.5 °C` while unoccupied — e.g. stuck radiator valve or manual override);
  3. **Lights left on in empty rooms at night** (up to 45 % of empty night hours in `data-insights-and-baseline.md` I6);
  4. **Sensor outages / low batteries** (causing silent hours where the fail-safe controller stops setting back).
- **Module F's role:** Run **ONE single batched LLM call per building per week** on the Pi 5 CPU (`llama.cpp`, Hailo HAT stays unpowered) to turn Module E's deterministic weekly anomaly table into a short, prioritized, plain-English action report for Campus & Facility Management (CFM).

## 2. Hard Design Guardrails
1. **Strictly optional & advisory:** `controller_changes_applied` is locked to `false` in the JSON schema. If Module F is turned off, times out, or fails validation, the heating and sensing controllers run identically.
2. **Deterministic counting, LLM summarizing:** Module E computes every number in Python/SQL and filters down to at most **8 top anomalous rooms** (≤ 2 per category). The LLM never counts raw sensor streams.
3. **Zero hallucination checks (post-call guardrail):**
   - Output is constrained via `llama-completion.exe -jf` (`analysis/sim/llm/helper_schema.json`).
   - Every `room_id` returned by the LLM must exist in the input anomaly table (exact string match).
   - Every `category` returned for a room must match one of the deterministic flags actually raised for that room.
   - Total tokens (`prompt_tok + gen_tok`) must stay strictly `< 2,048` (Hailo/Pi budget).
4. **Energy budget & payback:**
   - 1 call/week × ~15–45 s on Pi 5 CPU (~4 W active above idle) ≈ **0.02–0.05 Wh/week** (**~0.5–1.2 Wh** over a 23-week winter) — less than **0.000001 %** of the ~131–137 MWh heating savings.
   - Fixing even **one** stuck sensor or **one** room with lights left on overnight pays back decades of weekly LLM calls.

## 3. Prototype (`analysis/sim/f01_weekly_llm_helper.py`) & Results (`2026-01-12` .. `2026-01-18`)
- Reads real campus winter data (`data/clean/sensor_hourly.parquet`, `data/derived/occupancy_hourly.parquet`, `analysis/sim/out/s18/s18a_check_light_rooms.csv`) for week `2026-01-12`.
- Tests all three local models (`Qwen2.5-1.5B`, `Qwen3-1.7B`, `Ternary-Bonsai-1.7B`) via `llama-completion.exe` (CPU, `temp=0`, `seed=42`, `--reasoning-budget 0`, `-jf helper_schema.json`).
- **Key lesson from `v1 → v2 → v3`:** Never let a 1.5–1.7 B model copy numbers or categories from a multi-room table (`v2` caught `Qwen3-1.7B` copying a neighboring room's overheating hours onto the wrong `room_id`, while `Qwen2.5` and `Bonsai` truncated trying to echo evidence strings). In `v3`, **Python owns `week_start`, `category`, and `evidence_deterministic`**, `room_id` is locked via schema `enum`, and the LLM outputs only `fleet_summary` + short `action_for_cfm`.
- **`v3` benchmark (all 3 models passed valid JSON, `< 2,048` tokens, 0 hallucinated/duplicate rooms):**
  - **`Qwen3-1.7B` (recommended):** `21.8 s` laptop CPU, `851 + 245 = 1,096` tokens, est. Pi 5 CPU energy **`0.07 Wh/week` (`1.67 Wh` / 23-week winter)**, all fleet counts and all 4 CFM checks accurate.
  - `Ternary-Bonsai-1.7B`: `24.5 s`, `1,208` tokens, `1.88 Wh` / winter (all 5 actions matched categories; `fleet_summary` misstated "1 outage" vs. 0).
  - `Qwen2.5-1.5B`: `32.5 s`, `1,375` tokens, `2.49 Wh` / winter (action #4 gave a battery/LoRa check for an overheating room).
- Outputs (`analysis/sim/out/f01/`): `f01_digest_2026-01-12[_v2|_v3].json`, `f01_reports_2026-01-12[_v2|_v3].json`, `f01_comparison_2026-01-12[_v2|_v3].csv`.

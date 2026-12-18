"""s10a single-call check (2026-11-24): does the llama-completion fix in llm_planner.py give a valid JSON plan?

Why: the first s10a run failed on every call because llama-cli (b12359) pushed the chat token <|im_start|> through
the JSON-schema grammar. llm_planner.py now uses llama-completion.exe. Before re-running all 18 calls, this makes
ONE call: Qwen2.5-1.5B, the first room-week of the stopped run (room A81758FFFE04857C, week 2025-12-15). It reuses
the exact prompt saved in analysis/sim/out/s10a_answers.jsonl (line 1), so nothing is rebuilt.
Writes nothing; prints the raw answer, the parsed plan, the speeds and the last lines of llama.cpp's log.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import llm_planner as lp  # noqa: E402

first = json.loads(open("analysis/sim/out/s10a_answers.jsonl", encoding="utf-8").readline())
model = lp.ROOT / r"models\qwen2.5-1.5b-instruct\qwen2.5-1.5b-instruct-q4_k_m.gguf"
print(f"runner: {lp.CLI.name}\nmodel: {first['model']}  room {first['room_id']}  week {first['week_start']}")

lp.write_schema()
res = lp.run_llm(model, first["prompt"])        # run_llm returns a dict since s10a run 2
out, err, wall, ptps, gtps = res["stdout"], res["stderr"], res["wall_s"], res["prompt_tps"], res["gen_tps"]
plan = lp.parse_plan(out)

print("\n=== raw answer (stdout) ===")
print(out.strip()[-1500:] or "(empty)")
print("\n=== last 12 lines of llama.cpp log (stderr) ===")
print("\n".join(err.strip().splitlines()[-12:]) or "(empty)")
print(f"\nvalid = {plan is not None}   wall = {wall:.1f} s   prompt = {ptps} tok/s   generation = {gtps} tok/s")
if plan:
    for d in plan["days"]:
        print(f"  {d['day']}: {d['plan']:8s} arrival {d['arrival_h']}")

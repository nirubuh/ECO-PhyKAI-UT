"""Step s10: the full weekly LLM planner run (all rooms x all test weeks), one model at a time, resumable.

Design: analysis/sim/DESIGN-simulation.md (sections 7, 14c); prompt and schema: llm_planner.py (s10a run 2 version:
weekday summary P1, computed confidence P2, context P3, closed-day evidence P5 b, closed days as 'C' P7);
inputs: llm_inputs.py (same logic as s10a run 2, verified by --check).

Scope
    rooms   the 79 rooms with s06 day plans in the test season; the 72 unflagged rooms run first, then the 7 rooms
            flagged as always-'occupied' (room_flags.csv, reported apart, never a planner input)
    weeks   the 23 Mondays 2025-09-29 .. 2026-03-02 (days outside 2025-10-01 .. 2026-03-04 are planned but not used)
    calls   79 x 23 = 1,817 room-weeks per model (about 14 s each on the laptop CPU: about 7 h per model)
Rules
    no look-ahead: each prompt uses only data from before its Monday (llm_inputs.Inputs.room_week)
    invalid answer or call error/timeout -> that week falls back to the C2_rule plan (counted and reported)
    resumable: every call is appended to out/s10/answers_<model>.jsonl at once; a re-start skips room-weeks done
Usage (from C:\\InternshipUT)
    python analysis\\sim\\s10_llm_planner.py --check                       rebuild the 6 s10a prompts, compare, stop
    python analysis\\sim\\s10_llm_planner.py --model Qwen2.5-1.5B --limit 10   smoke test: the first 10 room-weeks
    python analysis\\sim\\s10_llm_planner.py --model Qwen2.5-1.5B              full run (resumes if interrupted)
    python analysis\\sim\\s10_llm_planner.py --summary                     plans + scores from whatever is logged
Outputs (new, in analysis/sim/out/s10/)
    answers_<model>.jsonl     one line per call: prompt-free record (room, week, valid, days, raw tail, wall s,
                              tokens, speeds, error); the prompt is rebuilt from the data, so it is not stored twice
    plans_<model>.csv         one row per room-day: plan used (llm or fallback_c2), arrival, confidence
    s10_day_predictions.csv   s06 room-days + LLM_<key>_used / LLM_<key>_arr per model (input for the simulation)
    s10_summary.csv           per model x group (main / flagged): call stats and day scores, with C2_rule alongside
Not in this step: the hourly simulation of the LLM plans (saving % and comfort) -> next step, with s09's plant
"""
import argparse
import difflib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import llm_planner as lp  # noqa: E402
from llm_inputs import Inputs  # noqa: E402

pd.set_option("display.width", 220)
OUT = Path("analysis/sim/out")
DIR = OUT / "s10"
MODELS = {  # name -> (key for column names, gguf path)
    "Qwen2.5-1.5B": ("qwen25", lp.ROOT / r"models\qwen2.5-1.5b-instruct\qwen2.5-1.5b-instruct-q4_k_m.gguf"),
    "Qwen3-1.7B": ("qwen3", lp.ROOT / r"models\qwen3-1.7b\Qwen3-1.7B-Q4_K_M.gguf"),
    "Ternary-Bonsai-1.7B": ("bonsai", lp.ROOT / r"models\ternary-bonsai-1.7b\Ternary-Bonsai-1.7B-Q2_0_g64.gguf"),
}
WEEKS = [str(w.date()) for w in pd.date_range("2025-09-29", "2026-03-02", freq="W-MON")]
SEASON = (pd.Timestamp("2025-10-01"), pd.Timestamp("2026-03-04"))
TOKEN_BUDGET = 2048

ap = argparse.ArgumentParser()
ap.add_argument("--model", choices=list(MODELS))
ap.add_argument("--limit", type=int, default=None, help="only the first N room-weeks not yet done")
ap.add_argument("--check", action="store_true", help="compare rebuilt s10a prompts with the logged ones, then stop")
ap.add_argument("--summary", action="store_true", help="build plans and scores from the logs, no LLM calls")
args = ap.parse_args()

inp_builder = Inputs()
flags = pd.read_csv(OUT / "room_flags.csv")
FLAGGED = set(flags.loc[flags.flag_always_occupied, "room_id"])
test = inp_builder.s06[inp_builder.s06.local_date.between(*SEASON)]
ROOMS = sorted(set(test.room_id), key=lambda r: (r in FLAGGED, r))      # unflagged first


# ---------------------------------------------------------------- --check: same prompts as s10a run 2
if args.check:
    logged = [json.loads(line) for line in open(OUT / "s10a_answers.jsonl", encoding="utf-8")]
    # Option A (accepted by the user, 2026-11-24): the full-year history adds past closed days (spring 2025
    # holidays) to the closed-day evidence line. That ONE line may differ; every other line must be identical and
    # the line count must be the same. Any other difference stops.
    ALLOWED_PREFIX = "This room on past UNIVERSITY CLOSED days:"
    seen, bad, accepted = set(), 0, 0
    for rec in logged:
        key = (rec["room_id"], rec["week_start"])
        if key in seen:
            continue
        seen.add(key)
        new = lp.build_prompt(inp_builder.room_week(*key)[0])
        old_l, new_l = rec["prompt"].splitlines(), new.splitlines()
        changed = [(o, n) for o, n in zip(old_l, new_l) if o != n]
        ok_change = (len(old_l) == len(new_l) and len(changed) > 0
                     and all(o.startswith(ALLOWED_PREFIX) and n.startswith(ALLOWED_PREFIX) for o, n in changed))
        status = "identical" if new == rec["prompt"] else ("ACCEPTED change (closed-day evidence line only)"
                                                           if ok_change else "DIFFERENT")
        bad += status == "DIFFERENT"
        accepted += ok_change
        print(f"{key[0]} {key[1]}: prompt vs s10a = {status}")
        if new != rec["prompt"]:    # show exactly which lines changed
            for line in difflib.unified_diff(old_l, new_l, "s10a", "now", n=0, lineterm=""):
                print("    " + line)
    if bad:
        raise SystemExit(f"STOP: {bad} rebuilt prompt(s) differ from s10a run 2 outside the closed-day evidence line")
    print(f"CHECK passed: all other lines identical to s10a run 2; {accepted} prompt(s) with the accepted "
          "option A change in the closed-day evidence line")
    sys.exit(0)


def answers_path(model):
    return DIR / f"answers_{MODELS[model][0]}.jsonl"


def load_log(model):
    p = answers_path(model)
    return [json.loads(line) for line in open(p, encoding="utf-8")] if p.exists() else []


# ---------------------------------------------------------------- run one model
if args.model and not args.summary:
    DIR.mkdir(parents=True, exist_ok=True)
    key, gguf = MODELS[args.model]
    lp.write_schema()
    done = {(r["room_id"], r["week_start"]) for r in load_log(args.model)}
    todo = [(r, w) for r in ROOMS for w in WEEKS if (r, w) not in done]
    if args.limit is not None:
        todo = todo[:args.limit]
    print(f"model {args.model}: {len(ROOMS)} rooms ({len(FLAGGED & set(ROOMS))} flagged, run last) x {len(WEEKS)} weeks"
          f" = {len(ROOMS) * len(WEEKS)} room-weeks; done {len(done)}; this run {len(todo)} "
          f"(about {len(todo) * 13 / 3600:.1f} h at 13 s per call)", flush=True)
    t_start = time.perf_counter()
    with open(answers_path(args.model), "a", encoding="utf-8") as log:
        for n, (room_id, ws) in enumerate(todo, 1):
            inp, _ = inp_builder.room_week(room_id, ws)
            prompt = lp.build_prompt(inp)
            rec = {"model": args.model, "room_id": room_id, "week_start": ws, "flagged": room_id in FLAGGED}
            try:
                res = lp.run_llm(gguf, prompt)
                plan = lp.parse_plan(res["stdout"])
                rec.update({"valid": plan is not None, "raw": res["stdout"][-1500:], "wall_s": round(res["wall_s"], 2),
                            "prompt_tok": res["prompt_tok"], "gen_tok": res["gen_tok"],
                            "prompt_tps": res["prompt_tps"], "gen_tps": res["gen_tps"], "error": None})
            except subprocess.TimeoutExpired as e:
                plan = None
                rec.update({"valid": False, "raw": "", "wall_s": None, "prompt_tok": None, "gen_tok": None,
                            "prompt_tps": None, "gen_tps": None, "error": f"timeout after {e.timeout} s"})
            if plan:
                rec["days"] = [{"day": d["day"], "plan": d["plan"], "arrival_h": d["arrival_h"],
                                "closed": inp["calendar"][i]["closed"],
                                "confidence": lp.day_confidence(d["plan"], inp["history"][d["day"]],
                                                                inp["calendar"][i]["closed"])}
                               for i, d in enumerate(plan["days"])]
            log.write(json.dumps(rec) + "\n")
            log.flush()
            el = time.perf_counter() - t_start
            print(f"[{n}/{len(todo)}] {room_id} {ws}: valid={rec['valid']} wall={rec['wall_s']}s "
                  f"tokens={rec['prompt_tok']}+{rec['gen_tok']}{'  ERROR ' + rec['error'] if rec['error'] else ''}"
                  f"  | elapsed {el / 60:.1f} min, left about {el / n * (len(todo) - n) / 60:.0f} min", flush=True)
    print(f"\nrun done: {len(todo)} calls in {(time.perf_counter() - t_start) / 3600:.2f} h -> {answers_path(args.model)}")


# ---------------------------------------------------------------- plans + scores (after a run, or with --summary)
if not (args.summary or args.model):
    raise SystemExit("nothing to do: use --check, --model NAME [--limit N] or --summary")
DIR.mkdir(parents=True, exist_ok=True)
s06 = inp_builder.s06
pred = s06[["room_id", "local_date", "known", "used", "arrival", "C2_closure_blocks_used", "C2_closure_blocks_arr"]].copy()
stats, scores = [], []
for model, (key, _) in MODELS.items():
    recs = load_log(model)
    if not recs:
        continue
    rows = []
    for rec in recs:
        ws = pd.Timestamp(rec["week_start"])
        llm_days = rec.get("days") if rec["valid"] else None
        c2 = None if llm_days else inp_builder.c2_plan(rec["room_id"], rec["week_start"])["days"]
        for i in range(7):
            d = llm_days[i] if llm_days else c2[i]
            rows.append({"room_id": rec["room_id"], "local_date": ws + pd.Timedelta(days=i), "week_start": ws,
                         "flagged": rec["flagged"], "source": "llm" if llm_days else "fallback_c2",
                         "plan": d["plan"], "arrival_h": d["arrival_h"], "confidence": d.get("confidence")})
    plans = pd.DataFrame(rows)
    plans.to_csv(DIR / f"plans_{key}.csv", index=False)
    plans[f"LLM_{key}_used"] = plans.plan.map({"heat": True, "setback": False})
    plans[f"LLM_{key}_arr"] = plans.arrival_h.astype(float)
    pred = pred.merge(plans[["room_id", "local_date", f"LLM_{key}_used", f"LLM_{key}_arr"]],
                      on=["room_id", "local_date"], how="left")

    calls = pd.DataFrame(recs)
    calls["tokens"] = calls.prompt_tok + calls.gen_tok
    in_season = plans[plans.local_date.between(*SEASON)]
    for grp, flagged in [("main", False), ("flagged", True)]:
        c = calls[calls.flagged == flagged]
        if c.empty:
            continue
        stats.append({"model": model, "group": grp, "calls": len(c), "valid_pct": 100 * c.valid.mean(),
                      "errors": int(c.error.notna().sum()),
                      "fallback_day_pct": 100 * (in_season[in_season.flagged == flagged].source == "fallback_c2").mean(),
                      "wall_s_mean": c.wall_s.mean(), "wall_h_total": c.wall_s.sum() / 3600,
                      "prompt_tok_mean": c.prompt_tok.mean(), "gen_tok_mean": c.gen_tok.mean(),
                      "tokens_max": c.tokens.max(), "over_budget_calls": int((c.tokens > TOKEN_BUDGET).sum())})

    # day scores on known season days, LLM (with fallback) and C2_rule on exactly the same room-days
    k = pred[pred.known.astype(bool) & pred[f"LLM_{key}_used"].notna()].copy()
    k["flagged"] = k.room_id.isin(FLAGGED)
    k["truth"] = k.used.astype(bool)
    for planner, ucol, acol in [(model, f"LLM_{key}_used", f"LLM_{key}_arr"),
                                ("C2_rule (same days)", "C2_closure_blocks_used", "C2_closure_blocks_arr")]:
        heat = k[ucol].astype(bool)
        arr_err = np.where(heat & k.truth & k[acol].notna() & k.arrival.notna(),
                           (np.floor(k[acol]) - np.floor(k.arrival)).abs(), np.nan)
        df = pd.DataFrame({"flagged": k.flagged, "correct": heat == k.truth, "occ_on_setback": ~heat & k.truth,
                           "heated_unused": heat & ~k.truth, "arr_err_h": arr_err})
        for grp, flagged in [("main", False), ("flagged", True)]:
            g = df[df.flagged == flagged]
            if g.empty:
                continue
            scores.append({"model": model, "planner": planner, "group": grp, "known_days": len(g),
                           "correct_pct": 100 * g.correct.mean(), "occupied_on_setback_days": int(g.occ_on_setback.sum()),
                           "heated_unused_days": int(g.heated_unused.sum()), "arrival_mae_h": np.nanmean(g.arr_err_h)})

if not stats:
    raise SystemExit("no answers logged yet")
pred.to_csv(DIR / "s10_day_predictions.csv", index=False)
S = pd.DataFrame(stats).round(2)
C = pd.DataFrame(scores).round(2)
pd.concat([S.assign(table="calls"), C.assign(table="day_scores")]).to_csv(DIR / "s10_summary.csv", index=False)
print("\n=== s10 calls (main = 72 unflagged rooms, flagged = 7 always-'occupied' rooms, reported apart) ===")
print(S.to_string(index=False))
print("\n=== day plans vs actual use (known test-season days; C2_rule scored on the same room-days) ===")
print(C.to_string(index=False))
print(f"\nwritten: {DIR / 's10_day_predictions.csv'}, {DIR / 's10_summary.csv'}, {DIR}/plans_<model>.csv")

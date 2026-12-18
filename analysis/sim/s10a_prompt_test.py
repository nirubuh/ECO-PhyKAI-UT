"""Step s10a: test the fixed planner prompt (llm_planner.py) on a few REAL room-weeks with all three models.
This is a format and sanity test before the full simulation, not the model comparison (that is s10/s11).

Run 2 (2026-11-24) adds, after run 1 (see analysis/sim/README.md, s10a):
    P1  a summary line per weekday in the prompt (counts + usual arrival = median of the last 4 used weeks)
    P2  confidence computed from the history (llm_planner.day_confidence), no longer asked from the model
    P3  context line without the misleading 'median 23 h' (2024-25 figure inflated by always-'occupied' sensors);
        it now gives the share of room-days with a stay and how concentrated they were (top-5 rooms)
    P4  rooms must have >= 5 known days in EACH test week (run 1's 'busy' room had none)
    P5  (b) the room's own use on past UNIVERSITY CLOSED days, before the week only (observation, not a rule)
    P7  closed days inside the 8-week history are shown as 'C' and left out of the counts and the confidence
        (run 1 counted the Christmas weeks as 'not used', making lecture-week rooms look half empty)
    +   the C2_rule plan for the same room-weeks as a reference line; prompt / answer token counts
    --dry-run   prints the prompts of the first room's 3 weeks and stops: no LLM call, no file written

Room-weeks (chosen by rule, not by hand)
----------------------------------------
    rooms   among Elsys + RN2483 rooms with >= 80 % known days in the test heating season AND >= 5 known days in
            each test week: (1) the room whose share of used days is closest to 50 % (hardest to plan),
            (2) the room with the highest share of used days (mostly heat)
    weeks   Mon 2025-12-15 (last lecture week before Christmas), Mon 2025-12-22 (Christmas closure),
            Mon 2026-01-12 (lecture week after the closure)
Input per room-week (only data from BEFORE that Monday: no look-ahead)
    history   the same weekday in each of the 8 previous weeks: used (a stay of >= 15 min after 05:00), not used,
              or unknown, plus the hour of the first stay (s05: first_arrival_15min, unused_day_15min)
    calendar  the 7 coming days from k02 (period, university_closed, public holiday / closure-day note)
    closed-day evidence   this room's known days with university_closed before the week: used / known
    context   s06b observations of closures that ENDED before the week (here: Christmas 2024-25), room + fleet
Scoring (for information only; 2 rooms x 3 weeks is far too small to rank models)
    valid JSON, plan vs actual use per day, occupied on setback, heated but unused, arrival error (h)
Outputs (overwritten): analysis/sim/out/s10a_prompt_test.csv (one row per model x room-week x day, incl. C2_rule),
                       analysis/sim/out/s10a_answers.jsonl (prompt, raw answer, timing, tokens per call)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import llm_planner as lp  # noqa: E402

DRY_RUN = "--dry-run" in sys.argv
OUT = Path("analysis/sim/out")
MODELS = {
    "Qwen2.5-1.5B": lp.ROOT / r"models\qwen2.5-1.5b-instruct\qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "Qwen3-1.7B": lp.ROOT / r"models\qwen3-1.7b\Qwen3-1.7B-Q4_K_M.gguf",
    "Ternary-Bonsai-1.7B": lp.ROOT / r"models\ternary-bonsai-1.7b\Ternary-Bonsai-1.7B-Q2_0_g64.gguf",
}
WEEKS = ["2025-12-15", "2025-12-22", "2026-01-12"]
MIN_KNOWN_PER_WEEK = 5

d = pd.read_csv(OUT / "s05_room_days.csv", parse_dates=["local_date"],
                usecols=["sensor", "family", "local_date", "known_slots_after_5", "unused_day_15min",
                         "first_arrival_15min"])
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(smap, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5 > 0
d["used"] = np.where(d.known, ~d.unused_day_15min.astype(bool), np.nan)
cal = pd.read_csv("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv", parse_dates=["date"])
closed_dates = set(cal.loc[cal.university_closed, "date"])
ctx = json.load(open(OUT / "s06b_llm_context.json", encoding="utf-8"))
s06 = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"],
                  usecols=["room_id", "local_date", "C2_closure_blocks_used", "C2_closure_blocks_arr"])

# ---- pick rooms by rule (P4: known days in every test week too)
season = d[d.local_date.between("2025-10-01", "2026-03-04")]
share = season.groupby("room_id").agg(known=("known", "mean"), used=("used", "mean"))
share = share[share.known >= 0.8]
for ws in WEEKS:
    wk = d[d.local_date.between(pd.Timestamp(ws), pd.Timestamp(ws) + pd.Timedelta(days=6))]
    ok = wk.groupby("room_id").known.sum()
    share = share[share.index.isin(ok[ok >= MIN_KNOWN_PER_WEEK].index)]
r_mixed = (share.used - 0.5).abs().idxmin()
r_busy = share.used.drop(r_mixed).idxmax()
ROOMS = [r_mixed, r_busy]
print(f"candidate rooms (>= 80 % known in season, >= {MIN_KNOWN_PER_WEEK} known days in each week): {len(share)}")
print("rooms (share of used days in the season):", {r: round(float(share.loc[r, "used"]), 2) for r in ROOMS})


def room_context(room_id, week_start):
    out, ws = [], pd.Timestamp(week_start)
    ended = {"xmas_2024_25 (train)": pd.Timestamp("2025-01-05"), "xmas_2025_26 (test)": pd.Timestamp("2026-01-04")}
    for f in ctx["fleet"]:
        if ended[f["closure"]] < ws:
            name = f["closure"][5:12].replace("_", "-")
            out.append(f"Christmas closure {name} (all rooms): {round(100 * f['occupied_share'])} % of room-days had "
                       f"a stay; {round(100 * f['top5_rooms_share_of_occupied_days'])} % of those were in just 5 rooms")
    for r in ctx["rooms"]:
        if r["room_id"] != room_id:
            continue
        for c in r["closures"]:
            if ended[c["closure"]] < ws:
                out.append(f"This room in Christmas closure {c['closure'][5:12].replace('_', '-')}: used on "
                           f"{c['occupied_days']} of {c['known_days']} known days")
    return out


def closed_evidence(rd, ws):
    """P5 (b): this room's known days that were UNIVERSITY CLOSED, before the week (no look-ahead)."""
    past = rd[(rd.index < ws) & rd.index.isin(closed_dates) & rd.known]
    wd = past[past.index.day_of_week < 5]
    return {"known": len(past), "used": int(past.used.sum()), "wd_known": len(wd), "wd_used": int(wd.used.sum())}


def room_week(room_id, week_start):
    ws = pd.Timestamp(week_start)
    rd = d[d.room_id == room_id].set_index("local_date")
    hist = {}
    for i, wd in enumerate(lp.WEEKDAYS):
        cells = []
        for k in range(8, 0, -1):
            day = ws + pd.Timedelta(days=i - 7 * k)
            closed = day in closed_dates                  # P7: shown as 'C', not counted
            if day in rd.index and rd.loc[day, "known"]:
                used = bool(rd.loc[day, "used"])
                arr = rd.loc[day, "first_arrival_15min"]
                cells.append((used, int(np.floor(arr)) if used and pd.notna(arr) else None, closed))
            else:
                cells.append((None, None, closed))
        hist[wd] = cells
    days = cal[cal.date.between(ws, ws + pd.Timedelta(days=6))].sort_values("date")
    calendar = [{"day": lp.WEEKDAYS[i], "date": str(r.date.date()), "period": r.period.replace("_", " "),
                 "closed": bool(r.university_closed),
                 "note": "public holiday" if r.is_public_holiday else ("closure day" if r.is_closure_day else "")}
                for i, r in enumerate(days.itertuples())]
    truth = []
    for i in range(7):
        day = ws + pd.Timedelta(days=i)
        if day in rd.index and rd.loc[day, "known"]:
            used = bool(rd.loc[day, "used"])
            arr = rd.loc[day, "first_arrival_15min"]
            truth.append((used, float(arr) if used and pd.notna(arr) else None))
        else:
            truth.append((None, None))
    return {"room_id": room_id, "week_start": week_start, "history": hist, "calendar": calendar,
            "closed_evidence": closed_evidence(rd, ws), "context": room_context(room_id, week_start)}, truth


def c2_plan(room_id, week_start):
    """Reference: the C2_rule plan (s06) for the same 7 days, as a dict like an LLM answer."""
    ws = pd.Timestamp(week_start)
    p = s06[(s06.room_id == room_id) & s06.local_date.between(ws, ws + pd.Timedelta(days=6))].set_index("local_date")
    days = []
    for i, wd in enumerate(lp.WEEKDAYS):
        day = ws + pd.Timedelta(days=i)
        if day not in p.index or pd.isna(p.loc[day, "C2_closure_blocks_used"]):
            days.append({"day": wd, "plan": None, "arrival_h": None})
            continue
        heat = bool(p.loc[day, "C2_closure_blocks_used"])
        arr = p.loc[day, "C2_closure_blocks_arr"]
        days.append({"day": wd, "plan": "heat" if heat else "setback",
                     "arrival_h": int(np.floor(arr)) if heat and pd.notna(arr) else None})
    return {"days": days}


if DRY_RUN:
    for ws in WEEKS:
        inp, _ = room_week(ROOMS[0], ws)
        print(f"\n==================== DRY RUN: prompt for room {ROOMS[0]}, week {ws} ====================")
        print("[system]\n" + lp.SYSTEM + "\n\n[user]\n" + lp.build_prompt(inp))
    print("\ndry run: no LLM call, no file written")
    sys.exit(0)

lp.write_schema()
rows, log = [], open(OUT / "s10a_answers.jsonl", "w", encoding="utf-8")


def add_rows(model, room_id, ws, inp, truth, plan, wall, ptok, gtok):
    for i, (used, arr) in enumerate(truth):
        p = plan["days"][i] if plan else {}
        conf = (lp.day_confidence(p["plan"], inp["history"][lp.WEEKDAYS[i]], inp["calendar"][i]["closed"])
                if p.get("plan") else None)
        rows.append({"model": model, "room_id": room_id, "week_start": ws, "day": lp.WEEKDAYS[i],
                     "valid": plan is not None, "plan": p.get("plan"), "arrival_h": p.get("arrival_h"),
                     "confidence": conf, "actual_used": used, "actual_arrival_h": arr, "wall_s": wall,
                     "prompt_tok": ptok, "gen_tok": gtok})


for room_id in ROOMS:                       # reference line first: the C2 rule, no LLM
    for ws in WEEKS:
        inp, truth = room_week(room_id, ws)
        add_rows("C2_rule (ref)", room_id, ws, inp, truth, c2_plan(room_id, ws), np.nan, np.nan, np.nan)
for model, path in MODELS.items():
    for room_id in ROOMS:
        for ws in WEEKS:
            inp, truth = room_week(room_id, ws)
            prompt = lp.build_prompt(inp)
            res = lp.run_llm(path, prompt)
            plan = lp.parse_plan(res["stdout"])
            log.write(json.dumps({"model": model, "room_id": room_id, "week_start": ws, "prompt": prompt,
                                  "system": lp.SYSTEM, "raw": res["stdout"][-2000:], "valid": plan is not None,
                                  "wall_s": round(res["wall_s"], 2), "prompt_tok": res["prompt_tok"],
                                  "gen_tok": res["gen_tok"], "prompt_tps": res["prompt_tps"],
                                  "gen_tps": res["gen_tps"]}) + "\n")
            print(f"{model:20s} {room_id} {ws}: valid={plan is not None} wall={res['wall_s']:.1f}s "
                  f"tokens={res['prompt_tok']}+{res['gen_tok']} prompt_tps={res['prompt_tps']} "
                  f"gen_tps={res['gen_tps']}", flush=True)
            add_rows(model, room_id, ws, inp, truth, plan, res["wall_s"], res["prompt_tok"], res["gen_tok"])
log.close()
r = pd.DataFrame(rows)
r.to_csv(OUT / "s10a_prompt_test.csv", index=False)

k = r[r.valid & r.actual_used.notna() & r.plan.notna()].copy()
k["used"] = k.actual_used.astype(bool)
k["correct"] = (k.plan == "heat") == k.used
k["occupied_on_setback"] = (k.plan == "setback") & k.used
k["heated_unused"] = (k.plan == "heat") & ~k.used
k["arr_err_h"] = np.where((k.plan == "heat") & k.used & k.arrival_h.notna(),
                          (k.arrival_h - np.floor(k.actual_arrival_h)).abs(), np.nan)
summ = k.groupby("model", sort=False).agg(days=("correct", "size"), correct=("correct", "mean"),
                                          occupied_on_setback=("occupied_on_setback", "sum"),
                                          heated_unused=("heated_unused", "sum"), arrival_mae_h=("arr_err_h", "mean"))
calls = r.groupby(["model", "room_id", "week_start"], sort=False).first().reset_index()
summ = summ.join(calls.groupby("model", sort=False).agg(valid_calls=("valid", "mean"), wall_s_per_call=("wall_s", "mean"),
                                                        prompt_tok=("prompt_tok", "mean"), gen_tok=("gen_tok", "mean")))
print("\n=== s10a run 2 summary (6 room-weeks per model; for format checking, too small to rank) ===")
print(summ.round(2).to_string())
print("\ncomputed confidence of the planned days (all room-weeks):")
print(pd.crosstab(r.model, r.confidence).to_string())
print("\nplans vs actual (H = heat, s = setback, - = no plan; actual: Y used, N not used, ? unknown):")
for (model, room_id, ws), g in r.groupby(["model", "room_id", "week_start"], sort=False):
    pl = "".join("H" if x == "heat" else ("s" if x == "setback" else "-") for x in g.plan)
    ac = "".join("?" if u is None or (isinstance(u, float) and np.isnan(u)) else ("Y" if u else "N")
                 for u in g.actual_used)
    print(f"{model:20s} {room_id} {ws}  plan {pl}  actual {ac}")
print(f"\nwritten: {OUT / 's10a_prompt_test.csv'}, {OUT / 's10a_answers.jsonl'}")

"""Weekly LLM planner: prompt builder, output schema, llama.cpp call and output check.
Design: analysis/sim/DESIGN-simulation.md, section 7 (fixed JSON in, fixed JSON out, C-portable).

Fix after the smoke test (2026-11-23): all three small models copied a free-text template ("heat|setback")
instead of choosing. Now:
  1. The answer is CONSTRAINED by a JSON schema (llama.cpp -jf): exactly 7 days, each either
     "heat" + an arrival hour 5-22 or "setback" + null (tightened 2026-11-24). It cannot copy a template or add text.
  2. The prompt shows the evidence as a short table (per weekday: used / not used / unknown and the arrival hour
     in each of the last 8 weeks), the coming week's calendar, and context marked as observations.
  3. The instructions say what to decide and what the risk is, without an answer template to copy.
Budget: prompt + answer must stay < 2,048 tokens (Hailo-10H limit), checked with the token counts llama.cpp prints.
"""
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(r"C:\InternshipUT")
# llama-completion (classic runner), not llama-cli: in b12359 the new chat-style llama-cli feeds the chat-template
# token <|im_start|> through the JSON-schema grammar and stops with "Failed to initialize samplers: Unexpected empty
# grammar stack" (s10a first run, 2026-11-24). llama-completion applies the grammar to the generated answer only.
CLI = ROOT / r"tools\llama.cpp\b12359\llama-completion.exe"
SCHEMA_FILE = ROOT / r"analysis\sim\llm\plan_schema.json"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

def _day_shape(day, plan, arrival):
    # 'confidence' is no longer asked from the model (P2, 2026-11-24): it is computed from the history afterwards
    # by day_confidence(); the models' own labels were not calibrated (s10a run 1). Saves ~10 % answer tokens.
    return {"type": "object",
            "properties": {
                "day": {"const": day},
                "plan": {"const": plan},
                "arrival_h": arrival},
            "required": ["day", "plan", "arrival_h"],
            "additionalProperties": False}


def _day_item(day):
    # tightened 2026-11-24 (s10a single-call check gave "heat" with arrival null): a heat day MUST have an
    # arrival hour 5-22, a setback day MUST have null. Two allowed shapes per day, so no half-filled day.
    return {"anyOf": [_day_shape(day, "heat", {"type": "integer", "minimum": 5, "maximum": 22}),
                      _day_shape(day, "setback", {"type": "null"})]}


# exactly 7 days in Mon..Sun order: each position has its own fixed day name (prefixItems + const)
PLAN_SCHEMA = {
    "type": "object",
    "properties": {"days": {"type": "array", "prefixItems": [_day_item(d) for d in WEEKDAYS],
                            "minItems": 7, "maxItems": 7}},
    "required": ["days"],
    "additionalProperties": False,
}

SYSTEM = (
    "You plan the heating of one university room for the coming week. Goal: do not heat the room on days "
    "when nobody will use it, but keep it warm on days when people come. A day planned as 'setback' while "
    "people do come is a comfort problem; a day planned as 'heat' while nobody comes wastes energy. "
    "Base each day on the evidence: the room's own use on the same weekday in recent weeks matters most; "
    "the summary lines count that history for you. The university calendar tells you about closures and "
    "exam or holiday periods, and the room's own use on past closed days is given as evidence. Past "
    "closures are observations, not rules. For 'heat' days give arrival_h = the usual arrival hour from "
    "the summary; for 'setback' days arrival_h = null. Answer only with the JSON."
)


def _open(c):
    """P7 (2026-11-24): a history cell is (used, arrival_h[, closed]). Closed days (university closed) are not
    evidence about normal use: they are shown as 'C' and left out of every count."""
    return not (len(c) > 2 and c[2])


def history_table(hist):
    """hist: {weekday: [(used, arrival_h, closed) ... 8 weeks, oldest first]}, used in {1, 0, None}."""
    lines = ["weekday | last 8 weeks, oldest first (Y = used, arrival hour; N = not used; ? = unknown; "
             "C = university closed)"]
    for wd in WEEKDAYS:
        cells = []
        for c in hist.get(wd, []):
            used, arr = c[0], c[1]
            cells.append("C" if not _open(c) else
                         ("?" if used is None else ("N" if not used else f"Y{int(arr) if arr is not None else ''}")))
        lines.append(f"{wd} | {' '.join(cells) if cells else 'no data'}")
    return "\n".join(lines)


def _median_low(xs):
    """Median that is always one of the values (lower middle for an even count); C-portable, no numpy."""
    s = sorted(xs)
    return s[(len(s) - 1) // 2]


def weekday_summary(hist):
    """P1 (2026-11-24): per weekday, counts the small models could not do reliably from the table.
    usual arrival = median of the arrival hours of the LAST 4 used weeks (recent weeks count, e.g. a move 17 h -> 8 h)."""
    lines = []
    for wd in WEEKDAYS:
        cells = hist.get(wd, [])
        known = [c for c in cells if c[0] is not None and _open(c)]
        n_closed = sum(1 for c in cells if not _open(c))
        if not known:
            lines.append(f"{wd}: no known open weeks" + (f" ({n_closed} closed)" if n_closed else ""))
            continue
        used = [c for c in known if c[0]]
        line = f"{wd}: used {len(used)} of {len(known)} known open weeks" + (f" ({n_closed} closed)" if n_closed else "")
        arr = [int(c[1]) for c in used if c[1] is not None][-4:]
        if arr:
            line += f"; usual arrival {_median_low(arr)} h (last {len(arr)} used weeks: {' '.join(map(str, arr))})"
        lines.append(line)
    return "\n".join(lines)


def closed_evidence_line(ev):
    """P5 (b): the room's OWN use on past UNIVERSITY CLOSED days (before this week only): an observation.
    ev: dict known, used, wd_known, wd_used (wd = Mon-Fri closed days) or None."""
    if not ev or ev["known"] == 0:
        return "This room on past UNIVERSITY CLOSED days: no evidence (no known past closed days)"
    return (f"This room on past UNIVERSITY CLOSED days: used on {ev['used']} of {ev['known']} known days "
            f"(Mon-Fri closed days: used on {ev['wd_used']} of {ev['wd_known']})")


def build_prompt(room):
    """room: dict with room_id, week_start, history (see history_table), calendar (list of 7 dicts:
    day, date, period, closed, note), closed_evidence (see closed_evidence_line; only shown when the week has
    a closed day), context (list of short observation strings)."""
    cal = "\n".join(f"{c['day']} {c['date']}: {c['period']}" + (", UNIVERSITY CLOSED" if c["closed"] else "")
                    + (f" ({c['note']})" if c.get("note") else "") for c in room["calendar"])
    if any(c["closed"] for c in room["calendar"]):
        cal += "\n" + closed_evidence_line(room.get("closed_evidence"))
    ctx = "\n".join(f"- {c}" for c in room.get("context", [])) or "- none"
    return (f"Room {room['room_id']}, week starting Monday {room['week_start']}.\n\n"
            f"History of use:\n{history_table(room['history'])}\n\n"
            f"Summary per weekday:\n{weekday_summary(room['history'])}\n\n"
            f"Calendar for the coming week:\n{cal}\n\n"
            f"Observations (context only, not rules):\n{ctx}\n\n"
            "Plan each of the 7 days (Mon..Sun) as heat or setback.")


def day_confidence(plan, cells, closed):
    """P2: confidence computed from the history, not asked from the model (C-portable rule).
    cells = that weekday's 8 history cells (used, arrival); plan = 'heat' | 'setback'; closed = calendar says closed.
      low     fewer than 4 known weeks, or < 60 % of known weeks agree with the plan, or the calendar disagrees
              with the history (a closed day on a weekday the room used in >= half of its known weeks)
      high    >= 85 % of known weeks agree (e.g. 7 of 8)
      medium  otherwise (60-85 %)"""
    known = [c for c in cells if c[0] is not None and _open(c)]      # P7: closed days are not counted
    if len(known) < 4:
        return "low"
    used_share = sum(1 for c in known if c[0]) / len(known)
    agree = used_share if plan == "heat" else 1.0 - used_share
    if agree < 0.6 or (closed and used_share >= 0.5):
        return "low"
    return "high" if agree >= 0.85 else "medium"


def write_schema():
    SCHEMA_FILE.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_FILE.write_text(json.dumps(PLAN_SCHEMA, indent=1), encoding="utf-8")
    return SCHEMA_FILE


def run_llm(model_path, prompt, n_predict=400, timeout=600):
    """One single-turn call. Returns a dict: stdout, stderr, wall_s, prompt_tok, prompt_tps, gen_tok, gen_tps."""
    # llama-completion flags: --reasoning-budget 0 = thinking ends at once (replaces llama-cli's -rea off);
    # --no-display-prompt = only the answer is printed (replaces --simple-io)
    args = [str(CLI), "-m", str(model_path), "-sys", SYSTEM, "-p", prompt, "-st", "-n", str(n_predict),
            "-c", "2048", "--temp", "0", "-s", "42", "--reasoning-budget", "0", "--no-display-prompt",
            "--no-warmup", "-jf", str(SCHEMA_FILE)]
    t0 = time.perf_counter()
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, timeout=timeout)
    wall = time.perf_counter() - t0
    log = r.stdout + r.stderr
    # llama-completion timing lines: "prompt eval time = ... ms / N tokens ( ... , X tokens per second)" and
    # "eval time = ... ( ... , Y tokens per second)" (the second without the word 'prompt' in front)
    mp = re.search(r"prompt eval time\s*=.*?/\s*(\d+) tokens.*?([\d.]+) tokens per second", log)
    mg = re.search(r"(?<!prompt )\beval time\s*=.*?/\s*(\d+) runs.*?([\d.]+) tokens per second", log)
    # also the token counts (prompt tokens, generated tokens) for the 2,048-token Hailo budget
    return {"stdout": r.stdout, "stderr": r.stderr, "wall_s": wall,
            "prompt_tok": int(mp.group(1)) if mp else None, "prompt_tps": float(mp.group(2)) if mp else None,
            "gen_tok": int(mg.group(1)) if mg else None, "gen_tps": float(mg.group(2)) if mg else None}


def parse_plan(stdout):
    """Take the last {...} block that parses as JSON and has 7 days in Mon..Sun order. None if invalid."""
    for cand in reversed(re.findall(r"\{.*\}", stdout, flags=re.S)):
        try:
            obj = json.loads(cand[cand.find('{"days"'):] if '{"days"' in cand else cand)
        except json.JSONDecodeError:
            continue
        days = obj.get("days") if isinstance(obj, dict) else None
        if isinstance(days, list) and [d.get("day") for d in days] == WEEKDAYS:
            return obj
    return None

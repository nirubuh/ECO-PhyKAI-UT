"""Module F prototype (2026-11-30): Optional Weekly CPU-Only LLM Building Advisor & Anomaly Triage.
Design: analysis/sim/DESIGN-llm-helper.md.

What it does
------------
1. Deterministic Module E extractor: reads ONE real winter week (default: 2026-01-12 .. 2026-01-18) from
   data/clean/sensor_hourly.parquet + data/derived/occupancy_hourly.parquet (+ room_flags.csv, s18a_check_light_rooms.csv)
   and flags rooms with actionable issues:
     - stuck_sensor       night occupancy (00-04) >= 50 % (with dark-hour lux to hint sensor fault vs 24/7 use)
     - overheating_empty  >= 10 empty hours with temp_mean > 22.5 C
     - lights_on_empty    >= 6 dark empty hours (21-04) above family lux threshold (Elsys >= 50, RN2483 >= 20)
     - sensor_outage      >= 6 hours with 0 messages or Elsys battery < 3000 mV
   Keeps at most 8 top anomalous rooms (<= 2 per category, deduplicated) so the prompt stays compact (< 800 tokens).
2. Calls each local CPU LLM ONCE per building-week via tools/llama.cpp/b12359/llama-completion.exe with strict
   JSON-schema constrained decoding (-jf analysis/sim/llm/helper_schema.json).
3. Runs deterministic post-checks: valid JSON, zero hallucinated room_ids, category agreement with Module E flags,
   token budget (< 2,048), wall time, and estimated Pi 5 CPU energy per call & per 23-week season.

Usage:
    .venv\\Scripts\\python.exe analysis\\sim\\f01_weekly_llm_helper.py [--week 2026-01-12] [--dry-run]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(r"C:\InternshipUT")
CLI = ROOT / r"tools\llama.cpp\b12359\llama-completion.exe"
SCHEMA_FILE = ROOT / r"analysis\sim\llm\helper_schema.json"
OUT_DIR = ROOT / r"analysis\sim\out\f01"
OUT_DIR.mkdir(parents=True, exist_ok=True)

MODELS = {
    "qwen25": ROOT / r"models\qwen2.5-1.5b-instruct\qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "qwen3":  ROOT / r"models\qwen3-1.7b\Qwen3-1.7B-Q4_K_M.gguf",
    "bonsai": ROOT / r"models\ternary-bonsai-1.7b\Ternary-Bonsai-1.7B-Q2_0_g64.gguf",
}

CATEGORIES = ["stuck_sensor", "overheating_empty", "lights_on_empty", "sensor_outage"]

HELPER_SCHEMA = {
    "type": "object",
    "properties": {
        "fleet_summary": {"type": "string"},
        "priority_actions": {
            "type": "array",
            "minItems": 3,
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "rank": {"type": "integer", "minimum": 1, "maximum": 5},
                    "room_id": {"type": "string"},
                    "action_for_cfm": {"type": "string"},
                },
                "required": ["rank", "room_id", "action_for_cfm"],
                "additionalProperties": False,
            },
        },
        "controller_changes_applied": {"const": False},
    },
    "required": ["fleet_summary", "priority_actions", "controller_changes_applied"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = (
    "You are an optional weekly building-energy advisor for Campus & Facility Management (CFM) at a university. "
    "The heating and sensing controllers run deterministically; you NEVER change setpoints (controller_changes_applied "
    "is always false). Python attaches the exact category and sensor numbers to each room_id afterwards, so you ONLY "
    "write a concise plain-English fleet_summary and a short, realistic on-site check (action_for_cfm) for each chosen room. "
    "STRICT RULES: "
    "(1) fleet_summary: 1-2 short plain-English sentences summarizing the week's issues for CFM. "
    "(2) Pick 3 to 5 DISTINCT room_ids from the table (no duplicates), ranked by energy impact: "
    "stuck_sensor first, then overheating_empty, lights_on_empty, sensor_outage. "
    "(3) Keep each action_for_cfm to ONE short practical sentence (<= 20 words). Data alone cannot prove a fault: "
    "stuck_sensor (dark) -> check PIR placement/heat source vs. 24/7 use; "
    "stuck_sensor (lit) -> verify if 24/7 room/lab; "
    "overheating_empty -> check radiator valve (TRV), thermostat override, or BMS schedule; "
    "lights_on_empty -> verify manual switch, safety lighting, or occupancy timer; "
    "sensor_outage -> check battery and LoRaWAN link. "
    "Answer ONLY with compact JSON."
)


def build_weekly_digest(week_start: str):
    """Module E deterministic weekly anomaly extractor (strictly read-only on data/)."""
    w0 = pd.Timestamp(week_start)
    w1 = w0 + pd.Timedelta(days=6)
    s0, s1 = w0.strftime("%Y-%m-%d"), w1.strftime("%Y-%m-%d")

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    df = con.execute(f"""
        SELECT h.sensor AS room_id, h.family, h.local_date, h.local_hour,
               h.n_msgs, h.temp_mean, h.light_mean, h.batt_mv_last,
               o.any_occupied, o.occupied_share, o.n_slots_known
        FROM '{ROOT / "data/clean/sensor_hourly.parquet"}' h
        LEFT JOIN '{ROOT / "data/derived/occupancy_hourly.parquet"}' o
          USING (sensor, hour_utc)
        WHERE h.family IN ('Elsys', 'RN2483')
          AND h.local_date BETWEEN DATE '{s0}' AND DATE '{s1}'
    """).df()
    con.close()

    if df.empty:
        raise SystemExit(f"STOP: no hourly data found for week {s0} .. {s1}")

    # Historical context (train light check)
    light_hist = pd.read_csv(ROOT / "analysis/sim/out/s18/s18a_check_light_rooms.csv")[["room_id", "verdict"]]
    df = df.merge(light_hist, on="room_id", how="left")

    df["is_night"] = df.local_hour.isin([0, 1, 2, 3, 4])
    df["is_dark_h"] = df.local_hour.isin([21, 22, 23, 0, 1, 2, 3, 4])
    df["known_occ"] = df.n_slots_known.fillna(0) >= 6
    df["is_empty"] = df.known_occ & (~df.any_occupied.fillna(True))
    df["overheat_empty"] = df.is_empty & (df.temp_mean > 22.5)
    lux_thr = df.family.map({"Elsys": 50.0, "RN2483": 20.0})
    df["lights_empty_night"] = df.is_empty & df.is_dark_h & (df.light_mean >= lux_thr)
    df["missing_h"] = df.n_msgs.fillna(0) == 0
    df["low_batt"] = (df.family == "Elsys") & (df.batt_mv_last < 3000)

    # Per-room weekly rollup
    rows = []
    for rid, g in df.groupby("room_id", sort=False):
        fam = g.family.iloc[0]
        verdict = g.verdict.iloc[0] if pd.notna(g.verdict.iloc[0]) else "unknown"
        night_k = g[g.is_night & g.known_occ]
        night_occ_pct = 100.0 * night_k.any_occupied.mean() if len(night_k) else 0.0
        night_lux = float(night_k.light_mean.median()) if len(night_k) and night_k.light_mean.notna().any() else -1.0
        empty_g = g[g.is_empty]
        oh_h = int(g.overheat_empty.sum())
        oh_max_t = float(g.loc[g.overheat_empty, "temp_mean"].max()) if oh_h else 0.0
        lit_h = int(g.lights_empty_night.sum())
        lit_med = float(g.loc[g.lights_empty_night, "light_mean"].median()) if lit_h else 0.0
        miss_h = int(g.missing_h.sum())
        min_batt = float(g.batt_mv_last.min()) if fam == "Elsys" and g.batt_mv_last.notna().any() else 9999.0
        rows.append({
            "room_id": rid, "family": fam, "hist_light_verdict": verdict,
            "hours_in_week": len(g), "empty_hours": len(empty_g),
            "night_occ_pct": round(night_occ_pct, 1), "night_lux_med": round(night_lux, 1),
            "overheat_empty_h": oh_h, "overheat_max_c": round(oh_max_t, 1),
            "lights_empty_night_h": lit_h, "lights_empty_lux_med": round(lit_med, 1),
            "missing_h": miss_h, "min_batt_mv": round(min_batt, 0) if min_batt < 9999 else None,
        })
    R = pd.DataFrame(rows)

    # Select top <= 2 rooms per anomaly category (deduplicated, deterministic ranking)
    candidates = []
    seen = set()

    def pick(sub, cat, score_col, note_fn, limit=2):
        sub = sub.sort_values(score_col, ascending=False)
        added = 0
        for _, row in sub.iterrows():
            if row.room_id in seen:
                continue
            seen.add(row.room_id)
            candidates.append({
                "room_id": row.room_id,
                "family": row.family,
                "category": cat,
                "metrics": note_fn(row),
            })
            added += 1
            if added >= limit:
                break

    pick(
        R[R.night_occ_pct >= 50.0],
        "stuck_sensor",
        "night_occ_pct",
        lambda r: f"night_occ={r.night_occ_pct}% (00-04h), night_lux_median={r.night_lux_med}, hist_light={r.hist_light_verdict}; blocks heating setbacks (0% saving)",
        limit=2,
    )
    pick(
        R[R.overheat_empty_h >= 10],
        "overheating_empty",
        "overheat_empty_h",
        lambda r: f"{r.overheat_empty_h} empty hours >22.5 C (max {r.overheat_max_c} C) out of {r.empty_hours} empty hours",
        limit=2,
    )
    pick(
        R[R.lights_empty_night_h >= 6],
        "lights_on_empty",
        "lights_empty_night_h",
        lambda r: f"{r.lights_empty_night_h} dark empty hours (21-04h) lit (median {r.lights_empty_lux_med} lux)",
        limit=2,
    )
    pick(
        R[(R.missing_h >= 6) | (R.min_batt_mv.fillna(9999) < 3000)],
        "sensor_outage",
        "missing_h",
        lambda r: f"missing_hours={r.missing_h}/168" + (f", min_battery={int(r.min_batt_mv)} mV" if pd.notna(r.min_batt_mv) and r.min_batt_mv < 3000 else ""),
        limit=2,
    )

    fleet = {
        "week_start": s0,
        "week_end": s1,
        "active_rooms": int(len(R)),
        "rooms_stuck_sensor": int((R.night_occ_pct >= 50.0).sum()),
        "rooms_overheating_empty": int((R.overheat_empty_h >= 10).sum()),
        "rooms_lights_on_empty": int((R.lights_empty_night_h >= 6).sum()),
        "rooms_outage_or_low_batt": int(((R.missing_h >= 6) | (R.min_batt_mv.fillna(9999) < 3000)).sum()),
        "total_overheat_empty_h": int(R.overheat_empty_h.sum()),
        "total_lights_empty_night_h": int(R.lights_empty_night_h.sum()),
    }
    return fleet, candidates


def format_prompt(fleet, candidates):
    lines = [
        f"Building Weekly Monitoring Digest: {fleet['week_start']} to {fleet['week_end']}",
        f"Fleet overview ({fleet['active_rooms']} active rooms, deterministic controller active):",
        f"- Stuck-presence / always-occupied rooms (night_occ >=50%): {fleet['rooms_stuck_sensor']} rooms",
        f"- Overheated empty rooms (>22.5 C for >=10 empty h): {fleet['rooms_overheating_empty']} rooms ({fleet['total_overheat_empty_h']} empty h total)",
        f"- Lights left on in empty rooms at night (>=6 dark empty h): {fleet['rooms_lights_on_empty']} rooms ({fleet['total_lights_empty_night_h']} dark empty h total)",
        f"- Sensor outages (>=6 missing h) or low battery (<3.0 V): {fleet['rooms_outage_or_low_batt']} rooms",
        "",
        "Top flagged rooms (pick the 3 to 5 highest-impact actions for CFM):",
    ]
    for c in candidates:
        lines.append(f"- room_id={c['room_id']} ({c['family']}) | category={c['category']} | {c['metrics']}")
    lines.append("")
    lines.append(f"Write the weekly CFM advisory JSON for week_start='{fleet['week_start']}'.")
    return "\n".join(lines)


def run_llm_call(model_path: Path, prompt: str, allowed_rooms: list, n_predict: int = 700, timeout: int = 180):
    schema = json.loads(json.dumps(HELPER_SCHEMA))
    if allowed_rooms:
        schema["properties"]["priority_actions"]["items"]["properties"]["room_id"] = {"type": "string", "enum": allowed_rooms}
    SCHEMA_FILE.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_FILE.write_text(json.dumps(schema, indent=1), encoding="utf-8")
    args = [
        str(CLI), "-m", str(model_path), "-sys", SYSTEM_PROMPT, "-p", prompt,
        "-st", "-n", str(n_predict), "-c", "2048", "--temp", "0", "-s", "42",
        "--reasoning-budget", "0", "--no-display-prompt", "--no-warmup",
        "-jf", str(SCHEMA_FILE),
    ]
    t0 = time.perf_counter()
    r = subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, timeout=timeout,
    )
    wall = time.perf_counter() - t0
    log = r.stdout + r.stderr
    mp = re.search(r"prompt eval time\s*=.*?/\s*(\d+) tokens.*?([\d.]+) tokens per second", log)
    mg = re.search(r"(?<!prompt )\beval time\s*=.*?/\s*(\d+) runs.*?([\d.]+) tokens per second", log)
    return {
        "returncode": r.returncode,
        "stdout": r.stdout.strip(),
        "stderr_tail": r.stderr[-500:].strip() if r.returncode != 0 else "",
        "wall_s": round(wall, 2),
        "prompt_tok": int(mp.group(1)) if mp else None,
        "prompt_tps": round(float(mp.group(2)), 1) if mp else None,
        "gen_tok": int(mg.group(1)) if mg else None,
        "gen_tps": round(float(mg.group(2)), 1) if mg else None,
    }


def verify_report(stdout: str, candidates: list, week_start: str):
    """Deterministic guardrail + exact fact attachment (Python owns week_start, category, evidence)."""
    cand_map = {c["room_id"]: c for c in candidates}
    obj = None
    for m in reversed(re.findall(r"\{.*\}", stdout, flags=re.S)):
        try:
            obj = json.loads(m)
            break
        except json.JSONDecodeError:
            continue
    if not isinstance(obj, dict):
        return None, {
            "valid_json": False, "controller_safe": False, "n_actions": 0,
            "hallucinated_rooms": -1, "duplicate_rooms": -1, "all_checks_passed": False,
        }
    actions = obj.get("priority_actions", [])
    halluc = sum(1 for a in actions if a.get("room_id") not in cand_map)
    rids = [a.get("room_id") for a in actions]
    dups = len(rids) - len(set(rids))
    ctrl_ok = obj.get("controller_changes_applied") is False
    # Deterministically enrich each action with exact Module E category + metrics (zero number-swapping possible)
    enriched = []
    for a in actions:
        rid = a.get("room_id")
        c = cand_map.get(rid)
        enriched.append({
            "rank": a.get("rank"),
            "room_id": rid,
            "family": c["family"] if c else None,
            "category": c["category"] if c else None,
            "evidence_deterministic": c["metrics"] if c else None,
            "action_for_cfm": a.get("action_for_cfm", "").strip(),
        })
    final_report = {
        "week_start": week_start,
        "fleet_summary": obj.get("fleet_summary", "").strip(),
        "priority_actions": enriched,
        "controller_changes_applied": obj.get("controller_changes_applied"),
    }
    return final_report, {
        "valid_json": True,
        "controller_safe": ctrl_ok,
        "n_actions": len(actions),
        "hallucinated_rooms": halluc,
        "duplicate_rooms": dups,
        "all_checks_passed": bool(ctrl_ok and 3 <= len(actions) <= 5 and halluc == 0 and dups == 0),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", default="2026-01-12", help="Monday YYYY-MM-DD of the test week")
    ap.add_argument("--model", default="qwen3", choices=list(MODELS.keys()) + ["all"],
                    help="Model to run (v4 default: qwen3; pass 'all' to benchmark all 3)")
    ap.add_argument("--tag", default="v3", help="Output filename tag so earlier runs stay preserved")
    ap.add_argument("--dry-run", action="store_true", help="Print digest + prompt only, no LLM calls")
    args = ap.parse_args()

    fleet, candidates = build_weekly_digest(args.week)
    prompt = format_prompt(fleet, candidates)
    suffix = f"_{args.tag}" if args.tag else ""

    digest_path = OUT_DIR / f"f01_digest_{args.week}{suffix}.json"
    digest_path.write_text(json.dumps({"fleet": fleet, "candidates": candidates, "prompt": prompt}, indent=2), encoding="utf-8")

    print("=== MODULE E DETERMINISTIC PROMPT ===")
    print(prompt)
    print(f"\n[Prompt length: {len(prompt)} chars, {len(candidates)} candidate rooms]")

    if args.dry_run:
        return

    allowed_rooms = [c["room_id"] for c in candidates]
    selected = MODELS if args.model == "all" else {args.model: MODELS[args.model]}
    reports, summary_rows = {}, []
    for key, mpath in selected.items():
        print(f"\n--- Running {key} ({mpath.name}) ---", flush=True)
        res = run_llm_call(mpath, prompt, allowed_rooms)
        parsed, chk = verify_report(res["stdout"], candidates, args.week)
        tot_tok = (res["prompt_tok"] or 0) + (res["gen_tok"] or 0)
        # Conservative Pi 5 CPU estimate: ~3x slower than laptop CPU, ~4 W active above idle
        pi_est_s = res["wall_s"] * 3.0
        pi_wh_call = 4.0 * pi_est_s / 3600.0
        pi_wh_season = pi_wh_call * 23.0  # 23 winter weeks
        reports[key] = {"timing": res, "checks": chk, "report": parsed}
        summary_rows.append({
            "model": key,
            "wall_s_laptop": res["wall_s"],
            "prompt_tok": res["prompt_tok"],
            "gen_tok": res["gen_tok"],
            "total_tok": tot_tok,
            "under_2048": tot_tok < 2048,
            "valid_json": chk["valid_json"],
            "n_actions": chk["n_actions"],
            "hallucinated_rooms": chk["hallucinated_rooms"],
            "duplicate_rooms": chk["duplicate_rooms"],
            "all_checks_passed": chk["all_checks_passed"],
            "est_pi5_wh_per_week": round(pi_wh_call, 4),
            "est_pi5_wh_23wk_season": round(pi_wh_season, 3),
        })
        print(f"  wall={res['wall_s']}s | tok={res['prompt_tok']}+{res['gen_tok']}={tot_tok} | checks={chk}")
        if parsed:
            print(f"  Summary: {parsed['fleet_summary']}")
            for a in parsed["priority_actions"]:
                print(f"    #{a['rank']} [{a['category']}] {a['room_id']}: {a['evidence_deterministic']} -> {a['action_for_cfm']}")

    rep_path = OUT_DIR / f"f01_reports_{args.week}{suffix}.json"
    rep_path.write_text(json.dumps(reports, indent=2), encoding="utf-8")
    S = pd.DataFrame(summary_rows)
    csv_path = OUT_DIR / f"f01_comparison_{args.week}{suffix}.csv"
    S.to_csv(csv_path, index=False)

    print("\n=== MODULE F MODEL COMPARISON ===")
    print(S.to_string(index=False))
    print(f"\nSaved: {digest_path.name}, {rep_path.name}, {csv_path.name} in {OUT_DIR}")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # avoids occasional Windows pyarrow/duckdb teardown hang after all files are flushed

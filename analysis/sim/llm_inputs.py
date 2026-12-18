"""Builds the weekly LLM planner input for one room-week from our own data (shared by s10; same logic as s10a run 2).

The functions are copied unchanged from s10a_prompt_test.py (run 2, 2026-11-24) into a class, so s10 can build
inputs for every room-week without re-running s10a. s10 --check rebuilds the 6 s10a room-weeks and stops unless the
prompts are byte-identical to the ones logged in analysis/sim/out/s10a_answers.jsonl.

Per room-week (only data from BEFORE that Monday: no look-ahead)
    history          same weekday in each of the 8 previous weeks: (used, arrival hour, closed) from 15-min stays,
                     read from the full-year s05d history since option A (2026-11-24; before: s05, Oct-Mar only)
    calendar         the 7 coming days from k02 (period, university_closed, holiday / closure-day note)
    closed_evidence  this room's known UNIVERSITY CLOSED days before the week: used / known (P5 b)
    context          s06b closure observations that ENDED before the week (fleet + room), without the 23-h figure (P3)
Also: truth (actual use per day, for scoring) and the C2_rule plan of the same days (reference and fallback).
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import llm_planner as lp

OUT = Path("analysis/sim/out")
CAL = "data/external/ut_calendar/ut_academic_calendar_2024_2026.csv"
CLOSURE_END = {"xmas_2024_25 (train)": pd.Timestamp("2025-01-05"), "xmas_2025_26 (test)": pd.Timestamp("2026-01-04")}


class Inputs:
    def __init__(self):
        # option A (2026-11-24): full-year history (s05d = s05's definitions without the Oct-Mar filter), so the
        # 8-week look-back of the early test weeks shows September / August instead of '?'
        d = pd.read_csv(OUT / "s05d_room_day_history.csv", parse_dates=["local_date"],
                        usecols=["sensor", "family", "local_date", "known_slots_after_5", "unused_day_15min",
                                 "first_arrival_15min"])
        smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
        d = d.merge(smap, on="sensor", how="left")
        d["room_id"] = d.room_id.fillna(d.sensor)
        d["known"] = d.known_slots_after_5 > 0
        d["used"] = np.where(d.known, ~d.unused_day_15min.astype(bool), np.nan)
        self.d = d
        self.by_room = {r: g.set_index("local_date") for r, g in d.groupby("room_id")}
        self.cal = pd.read_csv(CAL, parse_dates=["date"])
        self.closed_dates = set(self.cal.loc[self.cal.university_closed, "date"])
        self.ctx = json.load(open(OUT / "s06b_llm_context.json", encoding="utf-8"))
        self.s06 = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"],
                               usecols=["room_id", "local_date", "known", "used", "arrival",
                                        "C2_closure_blocks_used", "C2_closure_blocks_arr"])

    def room_context(self, room_id, ws):
        out = []
        for f in self.ctx["fleet"]:
            if CLOSURE_END[f["closure"]] < ws:
                name = f["closure"][5:12].replace("_", "-")
                out.append(f"Christmas closure {name} (all rooms): {round(100 * f['occupied_share'])} % of room-days "
                           f"had a stay; {round(100 * f['top5_rooms_share_of_occupied_days'])} % of those were in "
                           "just 5 rooms")
        for r in self.ctx["rooms"]:
            if r["room_id"] != room_id:
                continue
            for c in r["closures"]:
                if CLOSURE_END[c["closure"]] < ws:
                    out.append(f"This room in Christmas closure {c['closure'][5:12].replace('_', '-')}: used on "
                               f"{c['occupied_days']} of {c['known_days']} known days")
        return out

    def closed_evidence(self, rd, ws):
        past = rd[(rd.index < ws) & rd.index.isin(self.closed_dates) & rd.known]
        wd = past[past.index.day_of_week < 5]
        return {"known": len(past), "used": int(past.used.sum()), "wd_known": len(wd), "wd_used": int(wd.used.sum())}

    def room_week(self, room_id, week_start):
        """Returns (input dict for lp.build_prompt, truth = [(used, arrival)] x 7 from s05)."""
        ws = pd.Timestamp(week_start)
        rd = self.by_room.get(room_id, self.d.iloc[:0].set_index("local_date"))
        hist = {}
        for i, wd in enumerate(lp.WEEKDAYS):
            cells = []
            for k in range(8, 0, -1):
                day = ws + pd.Timedelta(days=i - 7 * k)
                closed = day in self.closed_dates
                if day in rd.index and rd.loc[day, "known"]:
                    used = bool(rd.loc[day, "used"])
                    arr = rd.loc[day, "first_arrival_15min"]
                    cells.append((used, int(np.floor(arr)) if used and pd.notna(arr) else None, closed))
                else:
                    cells.append((None, None, closed))
            hist[wd] = cells
        days = self.cal[self.cal.date.between(ws, ws + pd.Timedelta(days=6))].sort_values("date")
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
        return {"room_id": room_id, "week_start": str(ws.date()), "history": hist, "calendar": calendar,
                "closed_evidence": self.closed_evidence(rd, ws),
                "context": self.room_context(room_id, ws)}, truth

    def c2_plan(self, room_id, week_start):
        """The C2_rule plan (s06) for the 7 days, shaped like an LLM answer (plan None where s06 has no row)."""
        ws = pd.Timestamp(week_start)
        p = self.s06[(self.s06.room_id == room_id) & self.s06.local_date.between(ws, ws + pd.Timedelta(days=6))]
        p = p.set_index("local_date")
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

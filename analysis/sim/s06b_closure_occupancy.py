"""Simulation step s06b (read-only check, "B2"): who is in the rooms during the Christmas closures, and is it the
SAME rooms both years?

Why
---
s06: during the 2025-26 Christmas closure 20 % of room-days were still occupied (a 15-min stay), which shows up
as "occupied on setback" for every calendar predictor. This script DESCRIBES that occupancy: how much, in how
many rooms, how long per day, weekday or weekend, and whether it looks alike in both closures.

CONTEXT, NOT RULES (user instructions, 2026-11-23): two Christmases are too little data for rules. The findings
are made AVAILABLE to the LLM planner as descriptive context (s06b_llm_context.json: what was observed, with
its sample size and caveats), which it may weigh against the current evidence. They are never a set rule:
it is NOT assumed that a room used during last year's closure must be heated during the next one, and no
decision is hard-coded from them. Predictions stay based on empirical evidence (s06).
Nothing in data/ is written.

Closures (confirmed UT calendar, step k02, + directly adjacent weekends, same rule as s06)
------------------------------------------------------------------------------------------
    2024-25: closure block around Christmas 2024 (train)     2025-26: closure block around Christmas 2025 (test)
    Only the Christmas blocks (period 'christmas_closure' + adjacent weekend days) are used here.

Per room x closure (room = data/derived/sensor_map.csv room_id; placeholder one sensor = one room)
--------------------------------------------------------------------------------------------------
    known_days           closure days with known occupancy after 05:00 (s05 known_slots_after_5 > 0)
    occupied_days        days with a 15-min stay (s05 first_arrival_15min)   [main definition, as in s06]
    occupied_days_1slot  days with any occupied 5-min slot after 05:00 (s05 first_arrival)  [sensitivity]
    occupied_share       occupied_days / known_days
    occ_hours_median     on occupied days: median occupied hours per day (occupancy_hourly: occupied 5-min
                         slots x 5 min, max over the room's sensors)
    weekday_occ_days, weekend_occ_days
    lecture_used_share   the same room's share of used days in LECTURE weeks of the same heating season
                         (is a closure-occupied room simply a busy room?)

Checks
------
    concentration   share of all occupied closure room-days that fall in the top 5 / top 10 rooms
    similarity      descriptive only: rooms with >= 2 occupied days in 2024-25 vs 2025-26 (cross table) and the
                    rank correlation of occupied days between the two closures. With n = 2 closures this is
                    an observation, not evidence for a rule

Inputs (read only)
------------------
    analysis/sim/out/s05_room_days.csv, data/derived/sensor_map.csv, data/derived/occupancy_hourly.parquet,
    data/external/ut_calendar/ut_academic_calendar_2024_2026.csv

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s06b_room_closures.csv    one row per room x closure
    s06b_llm_context.json     descriptive context for the LLM planner (fixed schema, see build_llm_context):
                              per closure: fleet facts (rooms, room-days, occupied share, concentration, hours);
                              per room: what was observed in each past closure. Every block carries
                              kind = "observation", n_closures and a caveat; there is no rule / decision field
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
SIM_MIN_DAYS = 2                  # "occupied room" threshold for the descriptive cross table
CLOSURE_NAME = {"2024-2025": "xmas_2024_25 (train)", "2025-2026": "xmas_2025_26 (test)"}

# ---------------------------------------------------------------- Christmas closure blocks (confirmed + adjacent weekends)
cal = pd.read_csv(CAL, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
xmas = (cal.period == "christmas_closure").to_numpy(copy=True)
wk = cal.is_weekend.to_numpy()
changed = True
while changed:
    changed = False
    for i in range(len(cal)):
        if wk[i] and not xmas[i] and ((i > 0 and xmas[i - 1]) or (i + 1 < len(cal) and xmas[i + 1])):
            xmas[i] = True
            changed = True
cal["xmas_block"] = xmas
blocks = cal[cal.xmas_block][["date", "academic_year", "is_weekend"]].rename(columns={"date": "local_date"})
blocks["closure"] = blocks.academic_year.map(CLOSURE_NAME)
for c, g in blocks.groupby("closure"):
    print(f"{c}: {g.local_date.min().date()} .. {g.local_date.max().date()} ({len(g)} days)")

# ---------------------------------------------------------------- room-days
d = pd.read_csv(OUT / "s05_room_days.csv", usecols=["sensor", "family", "split", "local_date", "day_type",
                                                   "first_arrival", "first_arrival_15min", "known_slots_after_5"],
                parse_dates=["local_date"])
m = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(m, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
hrs = con.execute("""
    SELECT sensor, local_date, sum(n_slots_occupied) * 5 / 60.0 AS occ_hours
    FROM 'data/derived/occupancy_hourly.parquet'
    WHERE family IN ('Elsys', 'RN2483') AND month(hour_local) IN (10, 11, 12, 1, 2, 3)
    GROUP BY sensor, local_date
""").df()
hrs["local_date"] = pd.to_datetime(hrs.local_date)
d = d.merge(hrs, on=["sensor", "local_date"], how="left")

r = d.groupby(["room_id", "local_date"]).agg(
    family=("family", "first"), split=("split", "first"), day_type=("day_type", "first"),
    known=("known", "any"), stay=("first_arrival_15min", lambda s: s.notna().any()),
    one_slot=("first_arrival", lambda s: s.notna().any()), occ_hours=("occ_hours", "max")).reset_index()
r = r[r.known]
r = r.merge(cal[["date", "period"]].rename(columns={"date": "local_date"}), on="local_date", how="left")

# lecture-week used share per room x heating season (context: is it simply a busy room?)
r["season"] = np.where(r.local_date.dt.month >= 10, r.local_date.dt.year.astype(str) + "-" +
                       (r.local_date.dt.year + 1).astype(str), (r.local_date.dt.year - 1).astype(str) + "-" +
                       r.local_date.dt.year.astype(str))
lect = r[r.period == "lecture"].groupby(["room_id", "season"]).stay.mean().rename("lecture_used_share").reset_index()

# ---------------------------------------------------------------- per room x closure
c = r.merge(blocks[["local_date", "academic_year", "closure"]], on="local_date", how="inner")
rc = c.groupby(["room_id", "family", "closure", "academic_year"]).apply(lambda g: pd.Series({
    "known_days": len(g),
    "occupied_days": int(g.stay.sum()),
    "occupied_days_1slot": int(g.one_slot.sum()),
    "occupied_share": round(g.stay.mean(), 3),
    "weekday_occ_days": int((g.stay & (g.day_type == "weekday")).sum()),
    "weekend_occ_days": int((g.stay & (g.day_type == "weekend")).sum()),
    "occ_hours_median": g.loc[g.stay, "occ_hours"].median(),
}), include_groups=False).reset_index()
rc = rc.merge(lect.rename(columns={"season": "academic_year"}), on=["room_id", "academic_year"], how="left")
rc.to_csv(OUT / "s06b_room_closures.csv", index=False)

# ---------------------------------------------------------------- print: overview and concentration
print("\n=== per closure x family: room-days, occupied (15 min / any slot), hours on occupied days ===")
ov = rc.groupby(["closure", "family"]).agg(
    rooms=("room_id", "nunique"), room_days=("known_days", "sum"), occupied_days=("occupied_days", "sum"),
    occupied_days_1slot=("occupied_days_1slot", "sum"),
    rooms_with_any_occ=("occupied_days", lambda s: int((s > 0).sum())),
    occ_hours_median_of_rooms=("occ_hours_median", "median")).reset_index()
ov["occupied_share"] = (ov.occupied_days / ov.room_days).round(3)
print(ov.to_string(index=False))

print("\n=== concentration: share of occupied closure room-days in the busiest rooms ===")
for cl, g in rc.groupby("closure"):
    s = g.sort_values("occupied_days", ascending=False).occupied_days
    tot = s.sum()
    print(f"{cl}: total {tot} occupied room-days in {int((s > 0).sum())} of {len(s)} rooms; "
          f"top 5 rooms {100 * s.head(5).sum() / tot:.0f} %, top 10 rooms {100 * s.head(10).sum() / tot:.0f} %; "
          f"rooms with >= 5 occupied days: {int((s >= 5).sum())}")

print("\n=== distribution of occupied hours per occupied closure day (all rooms) ===")
oh = c[c.stay]
print(oh.groupby("closure").occ_hours.describe(percentiles=[.25, .5, .75, .9]).round(2).to_string())

# ---------------------------------------------------------------- similarity of the two closures (descriptive only)
w = rc.pivot_table(index=["room_id", "family"], columns="academic_year",
                   values=["occupied_days", "known_days"], aggfunc="first")
w.columns = [f"{a}_{b}" for a, b in w.columns]
w = w.reset_index().dropna(subset=["known_days_2024-2025", "known_days_2025-2026"])
print(f"\nrooms known in both closures: {len(w)}")
print("correlation of occupied days 2024-25 vs 2025-26 (Spearman):",
      # Spearman = Pearson correlation of the ranks (computed directly, scipy is not installed)
      round(w["occupied_days_2024-2025"].rank().corr(w["occupied_days_2025-2026"].rank()), 2))

k = SIM_MIN_DAYS
ct = pd.crosstab(np.where(w["occupied_days_2024-2025"] >= k, f">={k} days 2024-25", f"<{k} days 2024-25"),
                 np.where(w["occupied_days_2025-2026"] >= k, f">={k} days 2025-26", f"<{k} days 2025-26"))
print(f"\n=== similarity of the two closures (rooms, threshold {k} occupied days) - descriptive, n = 2 closures ===")
print(ct.to_string())

print("\n=== busiest closure rooms (2025-26), with their 2024-25 closure and lecture-week use ===")
top = rc[rc.academic_year == "2025-2026"].sort_values("occupied_days", ascending=False).head(12)
prev = rc[rc.academic_year == "2024-2025"].set_index("room_id").occupied_days.rename("occupied_days_2024_25")
top = top.merge(prev, on="room_id", how="left")
print(top[["room_id", "family", "known_days", "occupied_days", "occupied_days_2024_25", "weekday_occ_days",
           "weekend_occ_days", "occ_hours_median", "lecture_used_share"]].to_string(index=False))

# ---------------------------------------------------------------- LLM context (observations, never rules)
CAVEAT = ("Observed in only 2 Christmas closures (2024-25, 2025-26). Descriptive context, not a rule: occupancy "
          "in a past closure does not mean the room must be heated in the next one. Weigh against current evidence. "
          "Room = one sensor (placeholder map). Occupied = a stay of >= 15 min after 05:00.")


def num(x, nd=2):
    return None if pd.isna(x) else round(float(x), nd)


def build_llm_context():
    fleet = []
    for cl, g in rc.groupby("closure"):
        s = g.sort_values("occupied_days", ascending=False).occupied_days
        tot = int(s.sum())
        fleet.append({
            "closure": cl, "kind": "observation", "rooms": int(len(g)), "room_days": int(g.known_days.sum()),
            "occupied_room_days": tot, "occupied_share": num(tot / g.known_days.sum(), 3),
            "rooms_with_any_occupied_day": int((s > 0).sum()),
            "top5_rooms_share_of_occupied_days": num(s.head(5).sum() / tot, 3) if tot else None,
            "median_occupied_hours_per_occupied_day": num(c[c.stay & (c.closure == cl)].occ_hours.median()),
        })
    rooms = []
    for (room, fam), g in rc.groupby(["room_id", "family"]):
        rooms.append({"room_id": room, "family": fam, "kind": "observation", "n_closures": int(len(g)),
                      "closures": [{"closure": row.closure, "known_days": int(row.known_days),
                                    "occupied_days": int(row.occupied_days),
                                    "weekday_occupied_days": int(row.weekday_occ_days),
                                    "weekend_occupied_days": int(row.weekend_occ_days),
                                    "median_occupied_hours": num(row.occ_hours_median),
                                    "lecture_week_used_share_same_season": num(row.lecture_used_share, 3)}
                                   for row in g.sort_values("closure").itertuples()]})
    return {"source": "analysis/sim/s06b_closure_occupancy.py", "schema_version": 1, "kind": "observation",
            "n_closures": int(rc.closure.nunique()), "caveat": CAVEAT,
            "use_note": ("In a simulation, show the planner only closures that ended BEFORE the simulated week "
                         "(e.g. for Christmas 2025-26 only the 2024-25 block) - no look-ahead."),
            "fleet": fleet, "rooms": rooms}


with open(OUT / "s06b_llm_context.json", "w", encoding="utf-8") as fh:
    json.dump(build_llm_context(), fh, indent=1, ensure_ascii=False)
print(f"\nwritten: s06b_room_closures.csv, s06b_llm_context.json in {OUT}  (context for the LLM, not rules)")

"""Check for s18 (2026-11-25, read-only, user request): are the late-evening stays real people? Light cross-check.
TRAIN period, heating months only (2024-10-01 .. 2025-03-31), late evening 21:00-23:59 local (dark outside, so
daylight cannot light an empty room).

s18a_check_late_stays.py found that 24 % of used main-room days end at or after 22 h with long last stays. People
sitting in a room at that hour switch the light on; a sensor that keeps reporting presence in an empty room does not
make it light.
Per 5-min slot (Elsys + RN2483, sensor -> room as s08):
    stay    the slot is part of a 15-min stay (>= 3 consecutive occupied slots; unknown slot or gap breaks a run;
            runs per sensor over the whole train period, so the run rule equals s08 / s18a)
    empty   occupancy known and not occupied
    (occupied slots outside a 15-min stay and unknown slots are left out)
    light   sensor_5min.light (lux, average of the slot); slots without light are left out
Per room (rule fixed before the result):
    dark level   = 90th percentile of light in the room's EMPTY late-evening slots
    lit slot     = light > max(10 lux, dark level)
    lit_share    = share of the room's late STAY slots that are lit
    verdict      lit (lit_share >= 50 %: people with the light on) / dark (<= 20 %: presence without light,
                 doubtful) / mixed; rooms with < 50 late stay slots or < 50 empty slots: too_few
Also: how the late stay slots were judged occupied (occupancy_5min.occ_source, state_age_min), per verdict.
Reads: data/derived/occupancy_5min.parquet, data/clean/sensor_5min.parquet, data/derived/sensor_map.csv,
       out/room_flags.csv. Writes: out/s18/s18a_check_light_rooms.csv
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "s18"
MIN_SLOTS = 50

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.register("smap", pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"]))

S = con.execute("""
    WITH o AS (
        SELECT o.sensor, COALESCE(m.room_id, o.sensor) AS room_id, o.slot_utc, o.slot_local, o.occupied,
               o.occ_source, o.state_age_min, COALESCE(o.occupied, FALSE) AS on_
        FROM 'data/derived/occupancy_5min.parquet' o
        LEFT JOIN smap m ON m.sensor = o.sensor
        WHERE o.family IN ('Elsys', 'RN2483')
          AND o.slot_utc >= TIMESTAMPTZ '2024-07-31 00:00:00+00' AND o.slot_utc < TIMESTAMPTZ '2025-09-02 00:00:00+00'
    ), r AS (
        SELECT *, CASE WHEN lag(on_) OVER w IS NULL OR lag(on_) OVER w <> on_
                         OR epoch(slot_utc - lag(slot_utc) OVER w) <> 300 THEN 1 ELSE 0 END AS new_run
        FROM o WINDOW w AS (PARTITION BY sensor ORDER BY slot_utc)
    ), g AS (
        SELECT *, sum(new_run) OVER (PARTITION BY sensor ORDER BY slot_utc ROWS UNBOUNDED PRECEDING) AS run_id FROM r
    ), l AS (
        SELECT *, count(*) OVER (PARTITION BY sensor, run_id) AS run_len FROM g
    )
    SELECT l.room_id, l.sensor, l.slot_local, l.occ_source, l.state_age_min, s.light,
           CASE WHEN l.on_ AND l.run_len >= 3 THEN 'stay'
                WHEN l.occupied = FALSE THEN 'empty' END AS kind
    FROM l
    JOIN 'data/clean/sensor_5min.parquet' s ON s.sensor = l.sensor AND s.slot_utc = l.slot_utc
    WHERE l.slot_local >= TIMESTAMP '2024-10-01' AND l.slot_local < TIMESTAMP '2025-04-01'
      AND hour(l.slot_local) >= 21 AND s.light IS NOT NULL
""").df()
S = S[S.kind.notna()]
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
S = S.merge(flags, on="room_id", how="left")
S["group"] = S.flag_always_occupied.astype("boolean").fillna(False).map({True: "flagged", False: "main"})
print(f"late-evening slots (21-24 h, Oct 2024 - Mar 2025, with light): stay {int((S.kind == 'stay').sum()):,}, "
      f"empty {int((S.kind == 'empty').sum()):,}, rooms {S.room_id.nunique()}")

rows = []
for (room, grp), g in S.groupby(["room_id", "group"]):
    st, em = g[g.kind == "stay"], g[g.kind == "empty"]
    dark = em.light.quantile(0.9) if len(em) else np.nan
    thr = max(10.0, dark) if np.isfinite(dark) else np.nan
    lit_share = (st.light > thr).mean() if len(st) and np.isfinite(thr) else np.nan
    if len(st) < MIN_SLOTS or len(em) < MIN_SLOTS:
        verdict = "too_few"
    elif lit_share >= 0.5:
        verdict = "lit"
    elif lit_share <= 0.2:
        verdict = "dark"
    else:
        verdict = "mixed"
    rows.append({"room_id": room, "group": grp, "stay_slots": len(st), "empty_slots": len(em),
                 "light_stay_median": st.light.median(), "light_empty_median": em.light.median(),
                 "dark_level_p90": dark, "lit_share_pct": 100 * lit_share, "verdict": verdict})
R = pd.DataFrame(rows)
R.round(1).to_csv(DIR / "s18a_check_light_rooms.csv", index=False)

print("\n=== rooms by verdict (late-evening stay slots that are lit) ===")
print(R.groupby(["group", "verdict"]).agg(rooms=("room_id", "size"), stay_slots=("stay_slots", "sum"),
                                         lit_share_median_pct=("lit_share_pct", "median"),
                                         light_stay_median_lux=("light_stay_median", "median"),
                                         light_empty_median_lux=("light_empty_median", "median"))
      .round(1).to_string())

print("\n=== share of ALL late stay slots by room verdict (main rooms) ===")
m = S[(S.kind == "stay") & (S.group == "main")].merge(R[["room_id", "verdict"]], on="room_id")
print((100 * m.verdict.value_counts(normalize=True)).round(1).to_string())

print("\n=== how the late stay slots were judged occupied (main rooms), per verdict ===")
src = (100 * m.groupby("verdict").occ_source.value_counts(normalize=True)).round(1).unstack(fill_value=0)
print(src.to_string())
print("\nstate age (min) of late stay slots, quantiles 50 / 90, per verdict (carried-state sources only):")
print(m.dropna(subset=["state_age_min"]).groupby("verdict").state_age_min.quantile([.5, .9]).unstack().round(0)
      .to_string())

print("\n=== main rooms, darkest late stays first ===")
print(R[(R.group == "main") & (R.verdict != "too_few")].sort_values("lit_share_pct").head(12).round(1)
      .to_string(index=False))
print(f"\nwritten: {DIR / 's18a_check_light_rooms.csv'}")

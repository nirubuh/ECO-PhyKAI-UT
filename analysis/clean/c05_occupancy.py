"""Step 5: occupancy, the FIRST interpretation layer. Builds:
    data/derived/occupancy_5min.parquet   one row per sensor x 5-min slot (all 108 sensors)
    data/derived/occupancy_hourly.parquet one row per sensor x UTC hour (summary of the 5-min table)

It lives in data/derived/ (not data/clean/) because it interprets the data. The clean layer stays faithful.

Inputs : data/clean/messages.parquet, data/clean/sensors.parquet

Rules agreed with the user (2026-11-19/20):
  'presence' rule  - sensors that report presence: 43 Elsys + 18 desk (ASCII)
      slot with a presence report : occupied = highest code in the slot >= 1 (codes 1 and 2 = someone)
      slot without a report       : the LAST reported state is carried forward (desk decision; applied
                                    to Elsys the same way for consistency), with its age in minutes
      before the first report     : unknown (NULL)
  'motion_hold_5min' rule - motion-only sensors: 40 RN2483 + 7 Elsys without presence
      occupied = TRUE   if motion > 0 in this slot or the previous slot (5-minute hold, calibrated
                        in analysis/recheck/r07_hold_calibration.py)
               = FALSE  if this slot or the previous slot has a motion reading, and none shows motion
               = NULL   if neither slot has any motion reading (nothing observed -> unknown)

Schema, occupancy_5min.parquet:
  sensor VARCHAR, family VARCHAR, slot_utc TIMESTAMPTZ, slot_local TIMESTAMP, split VARCHAR,
  occ_rule VARCHAR ('presence' | 'motion_hold_5min'),
  occupied BOOLEAN (NULL = unknown),
  occ_source VARCHAR   WHERE the answer comes from, so any kind can be filtered out later:
                         presence rule: 'reported' (report in this slot) | 'carried' (last state carried) | 'unknown'
                         motion rule  : 'motion_this_slot' | 'motion_hold' (motion only in the previous slot)
                                        | 'no_motion' (readings, no motion) | 'unknown'
  state_age_min DOUBLE   presence rule: minutes from the last presence report to the END of this slot
                         (0 < age <= 5 if the report is inside this slot);
                         motion rule: minutes from the last motion reading to the end of this slot
  presence_reported BIGINT  highest presence code reported IN this slot (NULL if none)
  motion_in_slot BOOLEAN    motion > 0 reported IN this slot (NULL if no motion reading)
  n_msgs BIGINT             messages in this slot

Schema, occupancy_hourly.parquet:
  sensor, family, hour_utc, hour_local, local_date, local_hour, local_weekday, split, occ_rule,
  n_slots BIGINT (12, or fewer at a sensor's first/last hour), n_slots_known BIGINT,
  n_slots_occupied BIGINT, occupied_share DOUBLE (= occupied / known; NULL if none known),
  any_occupied BOOLEAN,
  n_slots_inferred BIGINT          slots whose answer was carried forward or came from the hold
  n_slots_occupied_inferred BIGINT of those, how many are 'occupied' (subtract to drop inferred slots later)
  max_state_age_min DOUBLE

Run from the project root:  .venv/Scripts/python.exe analysis/clean/c05_occupancy.py
"""
from pathlib import Path

import duckdb

MSG = "data/clean/messages.parquet"
SENSORS = "data/clean/sensors.parquet"
OUT_DIR = Path("data/derived")
OUT_5MIN = OUT_DIR / "occupancy_5min.parquet"
OUT_HOUR = OUT_DIR / "occupancy_hourly.parquet"
SPLIT_DATE = "2025-09-01 00:00:00+02"
HOLD_SLOTS = 1                                  # 5-minute hold = this slot + 1 previous slot

OUT_DIR.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---- Stage A: which rule each sensor gets ----------------------------------------------------------
con.execute(f"""
CREATE TABLE rule AS
SELECT sensor, family, first_ts_utc, last_ts_utc, cfg_pir_latest,
       CASE WHEN n_presence > 0 THEN 'presence' ELSE 'motion_hold_5min' END AS occ_rule
FROM '{SENSORS}'
""")

# ---- Stage B: 5-minute grid for ALL sensors (desk sensors included) --------------------------------
con.execute("""
CREATE TABLE grid AS
SELECT sensor, family, occ_rule,
       unnest(generate_series(time_bucket(INTERVAL 5 MINUTE, first_ts_utc),
                              time_bucket(INTERVAL 5 MINUTE, last_ts_utc),
                              INTERVAL 5 MINUTE)) AS slot_utc
FROM rule
""")

# ---- Stage C: what was reported in each slot -------------------------------------------------------
con.execute(f"""
CREATE TABLE agg AS
SELECT sensor, time_bucket(INTERVAL 5 MINUTE, ts_utc) AS slot_utc,
  count(*)                                                   AS n_msgs,
  max(presence)                                              AS presence_reported,
  arg_max(presence, ts_utc) FILTER (presence IS NOT NULL)    AS presence_last,     -- state at the end of the slot
  max(ts_utc) FILTER (presence IS NOT NULL)                  AS presence_last_ts,
  bool_or(motion > 0)                                        AS motion_in_slot,    -- NULL if no motion reading
  max(ts_utc) FILTER (motion IS NOT NULL)                    AS motion_last_ts
FROM '{MSG}'
GROUP BY ALL
""")

# ---- Stage D: apply the rules ----------------------------------------------------------------------
con.execute(f"""
CREATE TABLE occ AS
WITH j AS (
  SELECT g.sensor, g.family, g.occ_rule, g.slot_utc,
         coalesce(a.n_msgs, 0) AS n_msgs, a.presence_reported, a.presence_last, a.presence_last_ts,
         a.motion_in_slot, a.motion_last_ts
  FROM grid g LEFT JOIN agg a USING (sensor, slot_utc)
),
w AS (
  SELECT *,
    -- presence rule: state and time of the latest report up to and including this slot
    last_value(presence_last IGNORE NULLS)    OVER s_upto AS carried_presence,
    last_value(presence_last_ts IGNORE NULLS) OVER s_upto AS carried_presence_ts,
    -- motion rule: anything seen in this slot or the previous HOLD_SLOTS slots
    bool_or(motion_in_slot)  OVER s_hold AS motion_window,          -- NULL if no reading in the window
    last_value(motion_last_ts IGNORE NULLS)   OVER s_upto AS carried_motion_ts
  FROM j
  WINDOW s_upto AS (PARTITION BY sensor ORDER BY slot_utc ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW),
         s_hold AS (PARTITION BY sensor ORDER BY slot_utc ROWS BETWEEN {HOLD_SLOTS} PRECEDING AND CURRENT ROW)
)
SELECT sensor, family, slot_utc,
  timezone('Europe/Amsterdam', slot_utc) AS slot_local,
  CASE WHEN slot_utc < TIMESTAMPTZ '{SPLIT_DATE}' THEN 'train' ELSE 'test' END AS split,
  occ_rule,
  CASE WHEN occ_rule = 'presence' THEN
         CASE WHEN presence_reported IS NOT NULL THEN presence_reported >= 1   -- report in this slot
              ELSE carried_presence >= 1 END                                   -- carried (NULL before 1st report)
       ELSE motion_window END                                                  -- TRUE / FALSE / NULL
    AS occupied,
  CASE WHEN occ_rule = 'presence' THEN
         CASE WHEN presence_reported IS NOT NULL THEN 'reported'
              WHEN carried_presence IS NOT NULL  THEN 'carried'
              ELSE 'unknown' END
       ELSE
         CASE WHEN motion_in_slot             THEN 'motion_this_slot'
              WHEN motion_window              THEN 'motion_hold'
              WHEN motion_window = FALSE      THEN 'no_motion'
              ELSE 'unknown' END
  END AS occ_source,
  CASE WHEN occ_rule = 'presence'
       THEN epoch(slot_utc + INTERVAL 5 MINUTE - carried_presence_ts) / 60.0
       ELSE epoch(slot_utc + INTERVAL 5 MINUTE - carried_motion_ts) / 60.0 END AS state_age_min,
  presence_reported, motion_in_slot, n_msgs
FROM w
""")

con.execute(f"COPY (SELECT * FROM occ ORDER BY sensor, slot_utc) TO '{OUT_5MIN.as_posix()}' (FORMAT parquet, COMPRESSION zstd)")

# ---- Stage E: hourly summary -----------------------------------------------------------------------
con.execute(f"""
COPY (
  SELECT sensor, any_value(family) AS family, date_trunc('hour', slot_utc) AS hour_utc,
    timezone('Europe/Amsterdam', date_trunc('hour', slot_utc))          AS hour_local,
    timezone('Europe/Amsterdam', date_trunc('hour', slot_utc))::DATE    AS local_date,
    hour(timezone('Europe/Amsterdam', date_trunc('hour', slot_utc)))    AS local_hour,
    isodow(timezone('Europe/Amsterdam', date_trunc('hour', slot_utc)))  AS local_weekday,
    any_value(split) AS split, any_value(occ_rule) AS occ_rule,
    count(*)                                AS n_slots,
    count(occupied)                         AS n_slots_known,
    count(*) FILTER (occupied)              AS n_slots_occupied,
    count(*) FILTER (occupied) / nullif(count(occupied), 0) AS occupied_share,
    bool_or(occupied)                       AS any_occupied,
    count(*) FILTER (occ_source IN ('carried', 'motion_hold'))              AS n_slots_inferred,
    count(*) FILTER (occupied AND occ_source IN ('carried', 'motion_hold')) AS n_slots_occupied_inferred,
    max(state_age_min)                      AS max_state_age_min
  FROM occ GROUP BY sensor, date_trunc('hour', slot_utc)
  ORDER BY sensor, hour_utc
) TO '{OUT_HOUR.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

# ---- Stage F: checks printed for the user ---------------------------------------------------------
def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))

O, H = OUT_5MIN.as_posix(), OUT_HOUR.as_posix()
show("1. Which rule each family got (sensors), and the PIR setting of the 7 motion-only Elsys sensors", """
SELECT family, occ_rule, count(*) sensors, list(DISTINCT cfg_pir_latest) pir_settings_seen
FROM rule GROUP BY ALL ORDER BY 1, 2""")

show("2. Rows and messages: 5-min table must hold every message once", f"""
SELECT (SELECT count(*) FROM '{MSG}') msgs_in_step1, (SELECT sum(n_msgs) FROM '{O}') msgs_in_occupancy,
       (SELECT count(*) FROM agg a ANTI JOIN grid g USING (sensor, slot_utc)) slots_outside_grid,
       (SELECT count(*) FROM '{O}') rows_5min, (SELECT count(*) FROM '{H}') rows_hourly""")

show("3. Occupied / empty / unknown share of slots, per family, rule and split", f"""
SELECT family, occ_rule, split, count(*) slots,
  round(avg((occupied)::INT), 3)            AS share_occupied,
  round(avg((NOT occupied)::INT), 3)        AS share_empty,
  round(avg((occupied IS NULL)::INT), 4)    AS share_unknown
FROM '{O}' GROUP BY ALL ORDER BY 1, 2, 3""")

show("3b. Where the answers come from (share of slots per source)", f"""
SELECT occ_rule, occ_source, count(*) slots, round(count(*) / sum(count(*)) OVER (PARTITION BY occ_rule), 4) share,
       round(avg(occupied::INT), 3) share_occupied
FROM '{O}' GROUP BY occ_rule, occ_source ORDER BY 1, 2""")

show("4. How old is the state? (presence rule, slots without their own report)", f"""
SELECT family, count(*) carried_slots, round(median(state_age_min),1) median_age_min,
  round(quantile_cont(state_age_min,.90),1) p90_age_min, round(quantile_cont(state_age_min,.99)/60,1) p99_age_h,
  round(max(state_age_min)/60/24,1) max_age_days
FROM '{O}' WHERE occ_rule = 'presence' AND presence_reported IS NULL AND occupied IS NOT NULL
GROUP BY 1 ORDER BY 1""")

show("5. Example: a desk sensor on Mon 2024-08-05, 09:30-11:00 (carry-forward visible)", f"""
SELECT sensor, slot_local, n_msgs, presence_reported, occupied, round(state_age_min,1) state_age_min
FROM '{O}' WHERE sensor = (SELECT min(sensor) FROM rule WHERE family = 'ASCII')
  AND slot_local BETWEEN TIMESTAMP '2024-08-05 09:30' AND TIMESTAMP '2024-08-05 11:00' ORDER BY slot_utc""")

show("6. Example: an RN2483 sensor on its first morning (5-minute hold visible)", f"""
SELECT sensor, slot_local, n_msgs, motion_in_slot, occupied, round(state_age_min,1) state_age_min
FROM '{O}' WHERE sensor = (SELECT min(sensor) FROM rule WHERE family = 'RN2483')
ORDER BY slot_utc LIMIT 12""")

print(f"\nwritten: {OUT_5MIN} ({OUT_5MIN.stat().st_size/1e6:.0f} MB), {OUT_HOUR} ({OUT_HOUR.stat().st_size/1e6:.0f} MB)")

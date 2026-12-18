"""Step 5 calibration (read-only): which motion hold time best reproduces the Elsys device's own presence?

Decisions already agreed (2026-11-19):
  - Elsys with presence  -> occupied = presence >= 1 (the device's own decision)
  - Desk sensors         -> carry the last presence state forward, plus an 'age' column; code 2 = occupied
  - Motion-only sensors  -> motion + a hold time H. THIS script picks H.

Idea: the 43 Elsys sensors with presence report BOTH raw motion AND their own occupancy answer.
We pretend we only have their motion, apply a hold of H minutes, and compare with their answer.
The H that agrees best is used for the 47 motion-only sensors (RN2483 + 7 Elsys without presence).

Data: data/clean/sensor_5min.parquet, TRAIN split only, Elsys sensors that report presence.
Writes nothing.

Definitions per 5-minute slot:
  reference (answer key) : presence_max >= 1. Only slots WITH a message are scored, so no state is assumed
                           for empty slots.
  motion seen            : motion > 0 in the slot (an empty slot counts as 'no motion seen').
  candidate with hold H  : motion seen in this slot or in any of the previous H/5 slots.
                           H = 0 means 'motion in this slot only' (no hold).
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)

GRID = "data/clean/sensor_5min.parquet"
SENSORS = "data/clean/sensors.parquet"
HOLDS_MIN = [0, 5, 10, 15, 20, 30, 45, 60]

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---- Stage A: one column per hold time ------------------------------------------------------------
# bool_or(...) OVER (... ROWS BETWEEN k PRECEDING AND CURRENT ROW) = "was there motion in the last k+1 slots?"
# The grid has a row for every 5-minute slot (also empty ones), so k rows back = k * 5 minutes back.
hold_cols = ",\n  ".join(
    f"bool_or(mot) OVER (PARTITION BY sensor ORDER BY slot_utc ROWS BETWEEN {h // 5} PRECEDING AND CURRENT ROW) AS h{h}"
    for h in HOLDS_MIN)
con.execute(f"""
CREATE TABLE s AS
WITH base AS (
  SELECT sensor, slot_utc, pir_setting, n_msgs, presence_max,
         coalesce(motion > 0, FALSE) AS mot
  FROM '{GRID}'
  WHERE split = 'train' AND family = 'Elsys'
    AND sensor IN (SELECT sensor FROM '{SENSORS}' WHERE family = 'Elsys' AND n_presence > 0)
)
SELECT *, presence_max >= 1 AS ref,
  {hold_cols}
FROM base
""")
# keep only slots where the answer key is known
con.execute("CREATE TABLE scored AS SELECT * FROM s WHERE n_msgs > 0 AND presence_max IS NOT NULL")


def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))


show("0. What is being scored", """
SELECT count(DISTINCT sensor) sensors, count(*) scored_slots,
  round(avg(ref::INT), 3)                          AS share_occupied_by_device,
  round(avg((presence_max = 2)::INT), 3)           AS share_slots_presence_2,
  round(avg((ref AND NOT h60)::INT) / avg(ref::INT), 3) AS share_occupied_without_motion_in_60min
FROM scored""")

# ---- Stage B: agreement per hold time ---------------------------------------------------------------
def metrics_sql(where="TRUE", group=""):
    parts = []
    for h in HOLDS_MIN:
        c = f"h{h}"
        parts.append(f"""
SELECT {group + ', ' if group else ''}{h} AS hold_min,
  round(avg(({c} = ref)::INT), 4)                                  AS agreement,
  round(sum(({c} AND ref)::INT) / nullif(sum(ref::INT), 0), 4)     AS caught_of_occupied,      -- recall
  round(sum(({c} AND ref)::INT) / nullif(sum({c}::INT), 0), 4)     AS correct_when_says_occ,   -- precision
  round(avg((ref AND NOT {c})::INT), 4)                            AS false_empty_share,
  round(avg((NOT ref AND {c})::INT), 4)                            AS false_occupied_share
FROM scored WHERE {where} {'GROUP BY ' + group if group else ''}""")
    return " UNION ALL ".join(parts) + f" ORDER BY {group + ', ' if group else ''}hold_min"


show("1. All Elsys-with-presence sensors: agreement of 'motion + hold' with the device's presence",
     metrics_sql())

show("2. Same, split by the sensor's PIR setting (1 = older sensors, 5 = Feb 2025 batch)",
     metrics_sql(where="pir_setting IS NOT NULL", group="pir_setting"))

show("3. How much of each presence code does 'motion + hold' catch?", " UNION ALL ".join(
    f"""SELECT {h} AS hold_min,
  round(sum((h{h} AND presence_max = 1)::INT) / sum((presence_max = 1)::INT), 4) AS caught_presence_1,
  round(sum((h{h} AND presence_max = 2)::INT) / sum((presence_max = 2)::INT), 4) AS caught_presence_2
FROM scored""" for h in HOLDS_MIN) + " ORDER BY hold_min")

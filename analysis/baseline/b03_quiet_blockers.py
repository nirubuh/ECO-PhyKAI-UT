"""Work-plan step 2b (read-only diagnostic): why do so few hours qualify as QUIET?

Background
----------
Step 2 (B4-algo) put rooms in quiet mode only ~28 % of the test time, although ~69 % of hours are
unoccupied. A weekday-hour cell is quiet only if it was occupied in <= 5 % of the train weeks
(one occupied 5-min slot makes the whole hour "occupied"). This script looks at the TRAIN months
(the data the profiles were fitted on) to see what blocks cells. It changes and replays nothing.

Questions (one section each)
----------------------------
    A  How big is the gap?          share of empty hours vs share of hours in quiet cells, per family
    B  How close are blocked cells? cells bucketed by p_any_occ (share of weeks with any occupancy)
    C  When?                        empty-hour share vs quiet-cell share by local hour, weekday vs weekend
    D  How much occupancy blocks?   in "mostly empty" blocked cells (5 % < p_any_occ <= 30 %), how many
                                    occupied 5-min slots do their occupied hours have (1 = a blip)?
    E  What are night blips?        occupied 5-min slots between 00:00 and 05:59 local: occupancy rule,
                                    source (reported / carried / motion_this_slot / motion_hold), and how
                                    many are ISOLATED (no other occupied slot within +-30 min)
    F  Which sensors?               per sensor: empty-hour share, quiet-cell share, night-occupied share
    G  What-if (train only, no replay): quiet share if an hour counted as occupied only with >= 2 or
                                    >= 3 occupied slots (i.e. ignoring single-slot blips)

Inputs (read only)
------------------
    data/derived/occupancy_hourly.parquet, data/derived/occupancy_5min.parquet,
    analysis/baseline/out/b02_profiles.parquet

Outputs (new CSVs in analysis/baseline/out/, one per section): b03_A_gap.csv ... b03_G_whatif.csv
"""
from pathlib import Path

import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

P_MAX, MIN_OBS = 0.05, 8          # the B4-algo quiet rule from step 2
OUT = Path("analysis/baseline/out")
HOURLY = "'data/derived/occupancy_hourly.parquet'"
SLOTS = "'data/derived/occupancy_5min.parquet'"
PROF = f"'{(OUT / 'b02_profiles.parquet').as_posix()}'"

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# train hours used by the profiles (same filter as b02), restricted to the replayed families
con.execute(f"""
    CREATE TEMP VIEW h AS
    SELECT sensor, family, occ_rule, local_weekday, local_hour, any_occupied, n_slots_occupied
    FROM {HOURLY}
    WHERE split = 'train' AND n_slots_known >= 6 AND family IN ('Elsys', 'RN2483')
""")
con.execute(f"""
    CREATE TEMP VIEW cell AS
    SELECT p.*, (p.n_obs >= {MIN_OBS} AND p.p_any_occ <= {P_MAX}) AS quiet,
           CASE WHEN p.sensor LIKE 'A81758FFFE%' THEN 'Elsys' ELSE 'RN2483' END AS family
    FROM {PROF} p
    WHERE p.sensor LIKE 'A81758FFFE%' OR p.sensor LIKE '0004A30B00%'
""")


def show(title, sql, name):
    df = con.execute(sql).df()
    df.to_csv(OUT / f"b03_{name}.csv", index=False)
    print(f"\n=== {title} ===")
    print(df.to_string(index=False))
    return df


# A ------------------------------------------------------------------------------------------
show("A. Gap: empty hours vs hours that fall in quiet cells (train)", """
    SELECT h.family,
           count(*)                                                   AS sensor_hours,
           round(100 * avg(CASE WHEN NOT h.any_occupied THEN 1 ELSE 0 END), 1) AS empty_hours_pct,
           round(100 * avg(CASE WHEN c.quiet THEN 1 ELSE 0 END), 1)   AS in_quiet_cell_pct
    FROM h JOIN cell c USING (sensor, local_weekday, local_hour)
    GROUP BY ROLLUP (h.family) ORDER BY h.family NULLS LAST
""", "A_gap")

# B ------------------------------------------------------------------------------------------
show("B. Cells by share of weeks with any occupancy (weighted by observed hours; cells with n_obs >= 8)", f"""
    SELECT family,
           CASE WHEN p_any_occ = 0     THEN '1: 0 %'
                WHEN p_any_occ <= 0.02 THEN '2: (0, 2 %]'
                WHEN p_any_occ <= 0.05 THEN '3: (2, 5 %]  quiet'
                WHEN p_any_occ <= 0.10 THEN '4: (5, 10 %]'
                WHEN p_any_occ <= 0.30 THEN '5: (10, 30 %]'
                WHEN p_any_occ <= 0.60 THEN '6: (30, 60 %]'
                ELSE                        '7: > 60 %' END             AS p_any_occ_bucket,
           count(*)                                                     AS cells,
           round(100 * sum(n_obs) / sum(sum(n_obs)) OVER (PARTITION BY family), 1) AS hours_pct
    FROM cell WHERE n_obs >= {MIN_OBS}
    GROUP BY family, p_any_occ_bucket ORDER BY family, p_any_occ_bucket
""", "B_buckets")

# C ------------------------------------------------------------------------------------------
show("C. By local hour: empty-hour share vs quiet-cell share (train)", """
    SELECT h.family,
           CASE WHEN h.local_weekday >= 6 THEN 'weekend' ELSE 'weekday' END AS day_type,
           h.local_hour,
           round(100 * avg(CASE WHEN NOT h.any_occupied THEN 1 ELSE 0 END), 1) AS empty_pct,
           round(100 * avg(CASE WHEN c.quiet THEN 1 ELSE 0 END), 1)          AS quiet_cell_pct
    FROM h JOIN cell c USING (sensor, local_weekday, local_hour)
    GROUP BY ALL ORDER BY h.family, day_type, h.local_hour
""", "C_by_hour")

# D ------------------------------------------------------------------------------------------
show("D. 'Mostly empty' blocked cells (5 % < p_any_occ <= 30 %): size of their occupied hours", f"""
    SELECT h.family,
           CASE WHEN h.n_slots_occupied = 1  THEN '1 slot (5 min)'
                WHEN h.n_slots_occupied = 2  THEN '2 slots'
                WHEN h.n_slots_occupied <= 5 THEN '3-5 slots'
                WHEN h.n_slots_occupied <= 11 THEN '6-11 slots'
                ELSE '12 slots (whole hour)' END                     AS occupied_slots_in_hour,
           count(*)                                                  AS occupied_hours,
           round(100 * count(*) / sum(count(*)) OVER (PARTITION BY h.family), 1) AS pct
    FROM h JOIN cell c USING (sensor, local_weekday, local_hour)
    WHERE h.any_occupied AND c.n_obs >= {MIN_OBS} AND c.p_any_occ > {P_MAX} AND c.p_any_occ <= 0.30
    GROUP BY h.family, occupied_slots_in_hour ORDER BY h.family, min(h.n_slots_occupied)
""", "D_blocked_cell_sizes")

# E ------------------------------------------------------------------------------------------
con.execute(f"""
    CREATE TEMP TABLE s AS
    SELECT sensor, family, occ_rule, occ_source, slot_utc, hour(slot_local) AS local_hour, occupied,
           coalesce(sum(CASE WHEN occupied THEN 1 ELSE 0 END)
                    OVER (PARTITION BY sensor ORDER BY slot_utc ROWS BETWEEN 6 PRECEDING AND 6 FOLLOWING), 0)
             - CASE WHEN occupied THEN 1 ELSE 0 END                 AS occupied_neighbours_30min
    FROM {SLOTS}
    WHERE split = 'train' AND family IN ('Elsys', 'RN2483')
""")
show("E. Night (00:00-05:59 local) occupied slots: rule, source, isolated blips (train)", """
    SELECT family, occ_rule, occ_source,
           count(*)                                                       AS occupied_slots,
           round(100 * avg(CASE WHEN occupied_neighbours_30min = 0 THEN 1 ELSE 0 END), 1) AS isolated_pct,
           round(100 * count(*) / sum(count(*)) OVER (PARTITION BY family), 1)           AS pct_of_family
    FROM s WHERE occupied AND local_hour < 6
    GROUP BY family, occ_rule, occ_source ORDER BY family, occ_rule, occupied_slots DESC
""", "E_night_slots")

# F ------------------------------------------------------------------------------------------
show("F. Per sensor (train): empty hours, quiet cells, night occupancy (sorted by night occupancy)", f"""
    SELECT h.sensor, h.family, h.occ_rule,
           count(*)                                                                  AS hours,
           round(100 * avg(CASE WHEN NOT h.any_occupied THEN 1 ELSE 0 END), 1)       AS empty_pct,
           round(100 * avg(CASE WHEN c.quiet THEN 1 ELSE 0 END), 1)                  AS quiet_cell_pct,
           round(100 * avg(CASE WHEN h.any_occupied THEN 1 ELSE 0 END)
                 FILTER (WHERE h.local_hour < 6), 1)                                 AS night_occupied_hours_pct
    FROM h JOIN cell c USING (sensor, local_weekday, local_hour)
    GROUP BY ALL ORDER BY night_occupied_hours_pct DESC NULLS LAST
""", "F_per_sensor")

# G ------------------------------------------------------------------------------------------
show("G. What-if (train only): share of hours in quiet cells if an hour needs >= k occupied slots to count", f"""
    WITH cells AS (
        SELECT family, sensor, local_weekday, local_hour, count(*) AS n_obs,
               avg(CASE WHEN n_slots_occupied >= 1 THEN 1 ELSE 0 END) AS p1,
               avg(CASE WHEN n_slots_occupied >= 2 THEN 1 ELSE 0 END) AS p2,
               avg(CASE WHEN n_slots_occupied >= 3 THEN 1 ELSE 0 END) AS p3
        FROM h GROUP BY ALL)
    SELECT family,
           round(100 * sum(CASE WHEN n_obs >= {MIN_OBS} AND p1 <= {P_MAX} THEN n_obs ELSE 0 END) / sum(n_obs), 1) AS quiet_k1_pct,
           round(100 * sum(CASE WHEN n_obs >= {MIN_OBS} AND p2 <= {P_MAX} THEN n_obs ELSE 0 END) / sum(n_obs), 1) AS quiet_k2_pct,
           round(100 * sum(CASE WHEN n_obs >= {MIN_OBS} AND p3 <= {P_MAX} THEN n_obs ELSE 0 END) / sum(n_obs), 1) AS quiet_k3_pct,
           round(100 * sum(CASE WHEN n_obs <  {MIN_OBS} THEN n_obs ELSE 0 END) / sum(n_obs), 1)                  AS too_few_obs_pct
    FROM cells GROUP BY ROLLUP (family) ORDER BY family NULLS LAST
""", "G_whatif")

print(f"\nwritten: b03_A_gap.csv ... b03_G_whatif.csv in {OUT}")

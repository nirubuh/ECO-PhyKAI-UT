"""Step 5 evidence (read-only): facts to choose an occupancy definition per sensor family.

Uses ONLY the train period (split = 'train'), so the choice is not tuned on the test months.
Reads data/clean/messages.parquet. Writes nothing.

Questions:
  E1  Elsys: how do presence and motion relate? (per message)
  E2  Elsys: after the last motion, how long does the DEVICE keep presence >= 1 before it reports 0?
      (= the hold time Elsys already applies inside the sensor)
  E3  Pauses between motion messages: RN2483 (motion = 1) and Elsys (motion > 0).
      Short pauses = the same person still there; long pauses = room left. A dip in the
      distribution suggests a natural hold time.
  E4  Desk (ASCII) sensors: are presence messages only sent on a change? How long do states last?
      How does activity_level relate to presence?
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)

MSG = "data/clean/messages.parquet"
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.execute(f"CREATE VIEW m AS SELECT * FROM '{MSG}' WHERE split = 'train'")


def show(title, sql):
    print(f"\n== {title}")
    print(con.execute(sql).df().to_string(index=False))


# Bucket labels used for the pause distributions (minutes)
BUCKETS = """
CASE WHEN x < 5 THEN 'a <5 min' WHEN x < 10 THEN 'b 5-10' WHEN x < 15 THEN 'c 10-15'
     WHEN x < 20 THEN 'd 15-20' WHEN x < 30 THEN 'e 20-30' WHEN x < 60 THEN 'f 30-60'
     WHEN x < 120 THEN 'g 1-2 h' WHEN x < 480 THEN 'h 2-8 h' ELSE 'i >8 h' END"""

# ---- E1 ----------------------------------------------------------------------------------------
show("E1. Elsys messages with presence: motion per presence code", """
SELECT presence, msg_type, count(*) msgs,
  round(avg((motion > 0)::INT), 3) share_motion_gt0, round(avg(motion), 2) mean_motion
FROM m WHERE family = 'Elsys' AND presence IS NOT NULL GROUP BY ALL ORDER BY 1, 2""")

show("E1b. Elsys sensors WITHOUT presence: how often is motion > 0?", """
SELECT count(DISTINCT sensor) sensors, count(*) msgs, round(avg((motion > 0)::INT), 3) share_motion_gt0
FROM m WHERE family = 'Elsys' AND sensor NOT IN (SELECT DISTINCT sensor FROM m WHERE presence IS NOT NULL)""")

# ---- E2 ----------------------------------------------------------------------------------------
show("E2. Elsys: minutes from the last motion to the device switching presence to 0", f"""
WITH s AS (
  SELECT sensor, ts_utc, presence,
    lag(presence) OVER w AS prev_presence,
    max(CASE WHEN motion > 0 THEN ts_utc END) OVER w AS last_motion_ts
  FROM m WHERE family = 'Elsys' AND presence IS NOT NULL
  WINDOW w AS (PARTITION BY sensor ORDER BY ts_utc)),
t AS (SELECT epoch(ts_utc - last_motion_ts) / 60.0 AS x FROM s
      WHERE presence = 0 AND prev_presence >= 1 AND last_motion_ts IS NOT NULL)
SELECT count(*) switches_to_0, round(quantile_cont(x, .10), 1) p10_min, round(median(x), 1) median_min,
       round(quantile_cont(x, .90), 1) p90_min, round(quantile_cont(x, .99), 1) p99_min FROM t""")

# ---- E3 ----------------------------------------------------------------------------------------
for fam, cond in [("RN2483", "motion = 1"), ("Elsys", "motion > 0")]:
    show(f"E3. {fam}: pause between consecutive motion messages ({cond})", f"""
WITH g AS (
  SELECT epoch(ts_utc - lag(ts_utc) OVER (PARTITION BY sensor ORDER BY ts_utc)) / 60.0 AS x
  FROM m WHERE family = '{fam}' AND {cond}),
b AS (SELECT {BUCKETS} AS pause, count(*) n FROM g WHERE x IS NOT NULL GROUP BY 1)
SELECT pause, n, round(n / sum(n) OVER (), 3) share,
       round(sum(n) OVER (ORDER BY pause) / sum(n) OVER (), 3) cumulative_share
FROM b ORDER BY pause""")

# ---- E4 ----------------------------------------------------------------------------------------
show("E4a. Desk sensors: does a presence message repeat the previous value? (change-only would be ~0)", """
WITH p AS (SELECT sensor, presence, lag(presence) OVER (PARTITION BY sensor ORDER BY ts_utc) prev
           FROM m WHERE family = 'ASCII' AND presence IS NOT NULL)
SELECT count(*) presence_msgs, round(avg((presence = prev)::INT), 3) share_same_as_previous,
       sum((presence = 1 AND prev = 0)::INT) changes_0_to_1, sum((presence = 0 AND prev = 1)::INT) changes_1_to_0,
       sum((presence = 2)::INT) code_2
FROM p WHERE prev IS NOT NULL""")

show("E4b. Desk sensors: how long does each presence state last until the next presence message (minutes)", """
WITH p AS (SELECT presence, epoch(lead(ts_utc) OVER (PARTITION BY sensor ORDER BY ts_utc) - ts_utc) / 60.0 AS x
           FROM m WHERE family = 'ASCII' AND presence IS NOT NULL)
SELECT presence, count(*) n, round(quantile_cont(x, .10), 1) p10, round(median(x), 1) median,
       round(quantile_cont(x, .90), 1) p90, round(max(x) / 60, 1) max_hours
FROM p WHERE x IS NOT NULL GROUP BY 1 ORDER BY 1""")

show("E4c. Desk sensors: activity_level in messages that also carry presence", """
SELECT presence, count(*) n, round(avg((activity_level > 0)::INT), 3) share_activity_gt0,
       round(avg(activity_level), 1) mean_activity
FROM m WHERE family = 'ASCII' AND presence IS NOT NULL AND activity_level IS NOT NULL GROUP BY 1 ORDER BY 1""")

show("E4d. Desk sensors: activity_level in messages WITHOUT presence", """
SELECT count(*) n, round(avg((activity_level > 0)::INT), 3) share_activity_gt0, round(avg(activity_level), 1) mean_activity
FROM m WHERE family = 'ASCII' AND presence IS NULL AND activity_level IS NOT NULL""")

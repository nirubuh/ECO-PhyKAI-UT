"""Work-plan step 2 (read-only): B4-algo = per-room sensing policy from a simple statistical tuner (NO LLM).

Idea
----
B2 (rule P3h) already cuts radio messages to ~14 % of B0, but the node still reads its climate sensors
~294 times per room-day. Most rooms are empty at predictable times (nights, weekends). In those hours the
node can read its climate sensors less often (lever L3, adaptive sensing) without losing occupancy,
because the motion/presence sensor (PIR) is interrupt-driven and keeps working regardless.

This is the bar the LLM planner (B4-LLM, a later step) must beat AFTER paying for its own calls.

Part A - fit on TRAIN months only: occupancy profile per room
-------------------------------------------------------------
    From data/derived/occupancy_hourly.parquet (train split), per sensor x local weekday (1-7) x local hour (0-23):
        n_obs        = hours with >= 6 known slots
        p_any_occ    = share of those hours with any occupied slot   (strict: one occupied slot counts)
        mean_share   = mean occupied_share (for information)
    A cell is QUIET if n_obs >= MIN_OBS and p_any_occ <= P_MAX.
    Sensors with too few train observations get no quiet cells -> they behave exactly like B2.

Part B - replay on TEST months (same messages and node occupancy rules as step 1)
---------------------------------------------------------------------------------
    Node mode at each message:
        QUIET   if the message's local (weekday, hour) cell is quiet AND the node has not been occupied
                since the start of this hour (safety override: any occupancy -> NORMAL for the rest of the hour)
        NORMAL  otherwise
    Climate sensor read:
        NORMAL: every climate message in the data is a read (as B2)
        QUIET : a climate message is a read only if >= Q_MIN minutes since the node's last read
    Send rule (P3h on the node's LAST READ values):
        occupancy flip (checked at every message, PIR always on) -> send at once
        |dT| >= 0.2 C or |dRH| >= 2 %  (only at reads)
        heartbeat: 1 h in NORMAL, HB_QUIET_H hours in QUIET
    Quality: the receiver holds the last sent values; errors are measured against the TRUE reading in the
    data at every climate message (so skipped reads show up as error).

Parameters
----------
    One configuration is declared in advance as "B4-algo" (DEFAULT) so the choice is not tuned on test data.
    A small grid is reported as a sensitivity table only.

Inputs (read only)
------------------
    data/clean/messages.parquet, data/clean/sensors.parquet, data/derived/occupancy_hourly.parquet

Outputs (new files in analysis/baseline/out/)
---------------------------------------------
    b02_profiles.parquet   sensor x local_weekday x local_hour: n_obs, p_any_occ, mean_share   (train only)
    b02_summary.csv        one row per family x config (columns: SUMMARY_COLS below)
    b02_per_sensor.csv     one row per sensor x config
    b02_quiet_check.csv    per config: how often a test hour labelled quiet was actually occupied
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

TEMP_DB, RH_DB = 0.2, 2.0
HB_NORMAL_S = 3600
SLOT_S = 300
MAX_GAP_S = 3600
MIN_OBS = 8                 # at least 8 observed hours (≈ 8 weeks) per weekday-hour cell
HB_QUIET_H = 3

DEFAULT = (0.05, 30)        # B4-algo, declared before running: P_MAX = 5 %, quiet read interval 30 min
GRID = [(p, q) for p in (0.02, 0.05, 0.10) for q in (15, 30, 60)]
CONFIGS = [("B2", None, None)] + [
    ("B4-algo" if (p, q) == DEFAULT else f"grid p{int(p*100)}_q{q}", p, q) for p, q in GRID]

OUT = Path("analysis/baseline/out")
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---------------------------------------------------------------- A. profiles (train only)
profiles = con.execute(f"""
    SELECT sensor, local_weekday, local_hour,
           count(*)                                   AS n_obs,
           avg(CASE WHEN any_occupied THEN 1 ELSE 0 END) AS p_any_occ,
           avg(occupied_share)                        AS mean_share
    FROM 'data/derived/occupancy_hourly.parquet'
    WHERE split = 'train' AND n_slots_known >= 6
    GROUP BY ALL
""").df()
profiles.to_parquet(OUT / "b02_profiles.parquet", index=False)
print(f"profiles: {len(profiles):,} cells for {profiles.sensor.nunique()} sensors")

# ---------------------------------------------------------------- B. test messages (as step 1)
df = con.execute("""
    SELECT m.sensor, m.family,
           epoch(m.ts_utc)                               AS t,
           epoch(date_trunc('hour', m.ts_utc))           AS hour_start,   -- DST shifts are whole hours
           CAST(m.ts_local AS DATE)                      AS d_local,
           CAST(isodow(m.ts_local) AS BIGINT)            AS local_weekday,
           CAST(hour(m.ts_local) AS BIGINT)              AS local_hour,
           m.msg_type = 'climate'                        AS is_climate,
           m.temp_c, CAST(m.rh AS DOUBLE)                AS rh,
           m.motion, m.presence,
           (m.family = 'Elsys' AND s.n_presence > 0)     AS uses_presence
    FROM 'data/clean/messages.parquet' m
    JOIN 'data/clean/sensors.parquet'  s USING (sensor)
    WHERE m.split = 'test' AND m.family IN ('Elsys', 'RN2483')
    ORDER BY m.sensor, m.ts_utc, m.line_no
""").df()
print(f"loaded {len(df):,} test messages from {df.sensor.nunique()} sensors")


def node_occupancy(t, motion, presence, uses_presence):
    """Same causal rule as step 1."""
    occ = np.zeros(len(t), dtype=bool)
    if uses_presence:
        last = False
        for i in range(len(t)):
            if not np.isnan(presence[i]):
                last = presence[i] >= 1
            occ[i] = last
    else:
        last_motion_slot = -10**12
        for i in range(len(t)):
            slot = int(t[i] // SLOT_S)
            if motion[i] > 0:
                last_motion_slot = slot
            occ[i] = last_motion_slot >= slot - 1
    return occ


def replay(t, hour_start, cell_quiet, temp, rh, is_clim, occ, q_s):
    """Return (sent, read, quiet_mode, rx_temp, rx_rh). q_s=None -> plain B2."""
    n = len(t)
    sent = np.zeros(n, bool); read = np.zeros(n, bool); quiet = np.zeros(n, bool)
    rx_t = np.full(n, np.nan); rx_h = np.full(n, np.nan)
    node_t = node_h = np.nan; last_read = -1e18
    lt = None; ltemp = lrh = np.nan; locc = None
    last_occ_t = -1e18
    for i in range(n):
        if occ[i]:
            last_occ_t = t[i]
        q = q_s is not None and cell_quiet[i] and last_occ_t < hour_start[i]
        quiet[i] = q
        # climate read?
        if is_clim[i] and not np.isnan(temp[i]) and (not q or t[i] - last_read >= q_s):
            read[i] = True
            last_read = t[i]
            node_t = temp[i]
            if not np.isnan(rh[i]):
                node_h = rh[i]
        # send?
        hb = HB_QUIET_H * 3600 if q else HB_NORMAL_S
        if lt is None or np.isnan(ltemp):
            s = True
        else:
            s = (occ[i] != locc or t[i] - lt >= hb
                 or (read[i] and (abs(node_t - ltemp) >= TEMP_DB
                                  or (not np.isnan(node_h) and not np.isnan(lrh) and abs(node_h - lrh) >= RH_DB))))
        if s:
            sent[i] = True
            lt, ltemp, lrh, locc = t[i], node_t, node_h, occ[i]
        rx_t[i], rx_h[i] = ltemp, lrh
    return sent, read, quiet, rx_t, rx_h


def onset_delays(t, occ, sent):
    onsets = np.flatnonzero(occ[1:] & ~occ[:-1]) + 1
    known = np.where(sent & occ, t, np.inf)
    next_known = np.minimum.accumulate(known[::-1])[::-1]
    d = next_known[onsets] - t[onsets]
    return d[np.isfinite(d)]


# ---------------------------------------------------------------- replay all configs
prof_idx = profiles.set_index(["sensor", "local_weekday", "local_hour"])
per_sensor, pooled, quiet_hours = [], {}, []
for sensor, g in df.groupby("sensor", sort=False):
    t = g.t.to_numpy(float); hs = g.hour_start.to_numpy(float)
    temp_true = g.temp_c.to_numpy(float); rh_true = g.rh.to_numpy(float)
    is_clim = g.is_climate.to_numpy(bool)
    occ = node_occupancy(t, g.motion.to_numpy(float), g.presence.to_numpy(float), bool(g.uses_presence.iloc[0]))
    fam = g.family.iloc[0]; room_days = g.d_local.nunique()
    keys = pd.MultiIndex.from_arrays([g.sensor, g.local_weekday, g.local_hour])
    cell = prof_idx.reindex(keys)
    n_obs = cell.n_obs.fillna(0).to_numpy(); p_any = cell.p_any_occ.fillna(1).to_numpy()
    eval_mask = is_clim & ~np.isnan(temp_true)
    dur = np.minimum(np.diff(t, append=t[-1]), MAX_GAP_S)
    for name, p_max, q_min in CONFIGS:
        cq = (n_obs >= MIN_OBS) & (p_any <= p_max) if p_max is not None else np.zeros(len(t), bool)
        sent, read, quiet, rx_t, rx_h = replay(t, hs, cq, temp_true, rh_true, is_clim, occ,
                                               None if q_min is None else q_min * 60)
        te = np.abs(temp_true - rx_t)[eval_mask]; te = te[~np.isnan(te)]
        he = np.abs(rh_true - rx_h)[eval_mask]; he = he[~np.isnan(he)]
        idx = np.maximum.accumulate(np.where(sent, np.arange(len(sent)), 0))
        wrong_s = float((dur * (occ != occ[idx])).sum())
        dl = onset_delays(t, occ, sent)
        per_sensor.append({"sensor": sensor, "family": fam, "config": name, "room_days": room_days,
                           "has_quiet_cells": bool(cq.any()),
                           "quiet_time_%": 100 * float((dur * quiet).sum() / dur.sum()) if dur.sum() else np.nan,
                           "node_reads": int(read.sum()), "node_rule_checks": len(t),
                           "radio_msgs": int(sent.sum()), "gateway_model_runs": int(sent.sum()),
                           "temp_MAE": te.mean() if len(te) else np.nan})
        p = pooled.setdefault((fam, name), {"te": [], "he": [], "dl": [], "wrong": 0.0, "total": 0.0, "qs": 0.0})
        p["te"].append(te); p["he"].append(he); p["dl"].append(dl)
        p["wrong"] += wrong_s; p["total"] += float(dur.sum()); p["qs"] += float((dur * quiet).sum())
        # which (sensor, local hour) the node spent in quiet mode at least once -> checked against test occupancy
        if p_max is not None:
            qh = pd.DataFrame({"hour_start": hs[cq]}).drop_duplicates()
            qh["sensor"], qh["config"] = sensor, name
            quiet_hours.append(qh)
    print(f"  {sensor} ({fam}) done", flush=True)

ps = pd.DataFrame(per_sensor)
ps.to_csv(OUT / "b02_per_sensor.csv", index=False)

# ---------------------------------------------------------------- summary per family x config
SUMMARY_COLS = ["family", "config", "p_max", "q_min", "sensors", "sensors_with_quiet_cells", "room_days",
                "quiet_time_%", "reads_per_room_day", "reads_vs_B2_%", "msgs_per_room_day", "msgs_vs_B2_%",
                "temp_MAE", "temp_p99", "temp_err_gt_0.5_%", "rh_MAE", "occ_wrong_%",
                "onset_delay_p50_s", "onset_delay_p95_s"]
rows = []
for fam in ["Elsys", "RN2483", "all"]:
    sub_all = ps if fam == "all" else ps[ps.family == fam]
    b2 = sub_all[sub_all.config == "B2"]
    for name, p_max, q_min in CONFIGS:
        sub = sub_all[sub_all.config == name]
        ks = [k for k in pooled if k[1] == name and (fam == "all" or k[0] == fam)]
        te = np.concatenate([a for k in ks for a in pooled[k]["te"]])
        he = np.concatenate([a for k in ks for a in pooled[k]["he"]])
        dl = np.concatenate([a for k in ks for a in pooled[k]["dl"]])
        wrong = sum(pooled[k]["wrong"] for k in ks); total = sum(pooled[k]["total"] for k in ks)
        qs = sum(pooled[k]["qs"] for k in ks)
        rd = sub.room_days.sum()
        rows.append({"family": fam, "config": name, "p_max": p_max, "q_min": q_min,
                     "sensors": len(sub), "sensors_with_quiet_cells": int(sub.has_quiet_cells.sum()),
                     "room_days": rd, "quiet_time_%": round(100 * qs / total, 1),
                     "reads_per_room_day": round(sub.node_reads.sum() / rd, 1),
                     "reads_vs_B2_%": round(100 * sub.node_reads.sum() / b2.node_reads.sum(), 1),
                     "msgs_per_room_day": round(sub.radio_msgs.sum() / rd, 1),
                     "msgs_vs_B2_%": round(100 * sub.radio_msgs.sum() / b2.radio_msgs.sum(), 1),
                     "temp_MAE": round(te.mean(), 3), "temp_p99": round(np.quantile(te, .99), 2),
                     "temp_err_gt_0.5_%": round(100 * (te > 0.5).mean(), 2),
                     "rh_MAE": round(he.mean(), 2), "occ_wrong_%": round(100 * wrong / total, 2),
                     "onset_delay_p50_s": round(float(np.median(dl))) if len(dl) else None,
                     "onset_delay_p95_s": round(float(np.quantile(dl, .95))) if len(dl) else None})
summary = pd.DataFrame(rows, columns=SUMMARY_COLS)
summary.to_csv(OUT / "b02_summary.csv", index=False)

# ---------------------------------------------------------------- how good were the quiet labels on test?
qh = pd.concat(quiet_hours, ignore_index=True)
con.register("qh", qh)
check = con.execute("""
    SELECT q.config,
           count(*)                                              AS quiet_sensor_hours,
           avg(CASE WHEN o.any_occupied THEN 1 ELSE 0 END) * 100  AS actually_occupied_pct,
           avg(o.occupied_share) * 100                           AS mean_occupied_share_pct
    FROM qh q
    JOIN 'data/derived/occupancy_hourly.parquet' o
      ON o.sensor = q.sensor AND epoch(o.hour_utc) = q.hour_start
    WHERE o.n_slots_known >= 6
    GROUP BY q.config ORDER BY q.config
""").df()
check.to_csv(OUT / "b02_quiet_check.csv", index=False)

print()
print(summary.to_string(index=False))
print()
print(check.to_string(index=False))
print(f"\nwritten: b02_profiles.parquet, b02_summary.csv, b02_per_sensor.csv, b02_quiet_check.csv in {OUT}")

"""Work-plan step 2c (read-only, proposed in analysis/baseline/README.md): B4-reactive = reactive quiet mode
on the sensor node (NO weekly schedule, NO training data, NO LLM).

Idea
----
b02 (B4-algo) used a fixed weekday x hour schedule from the train months and only achieved 27.9 % quiet time
(21.4 % fewer climate sensor reads), even though ~69 % of hours are empty. b03 showed why: weekday evenings
and early mornings are mostly empty, just not on the same weekday every week.

B4-reactive applies the same "observe instead of predict" principle directly on the node:
    - The PIR motion/presence sensor stays always-on (interrupt-driven), so occupancy is never delayed.
    - Whenever the node has seen NO occupancy for >= N_MIN consecutive minutes (at ANY hour), it enters
      QUIET mode: climate sensors (T/RH/light) are read every Q_MIN minutes instead of every 5 min, and
      the heartbeat stretches from 1 h to HB_QUIET_H (3 h).
    - The instant occupancy turns True, the node returns to NORMAL mode immediately.
    - Starts in NORMAL mode at the first message (conservative boot state).

Pre-declared main setting (v4, updated 2026-11-30 after s21 heartbeat check):
    B4-reactive   N_MIN = 30 min empty -> Q_MIN = 30 min climate reads, 1 h heartbeat (--hb 1 default;
                  keeps 1 h dead-sensor detection and zero clash with the Pi's 1 h known-hour rule;
                  pass --hb 3 to reproduce the earlier 3 h heartbeat run)
Sensitivity grid:
    N_MIN in {15, 30, 60} min  x  Q_MIN in {15, 30, 60} min

Guard G1:
    Recomputes B2 (plain P3h, no quiet mode) and verifies exact agreement with b02_per_sensor.csv
    (node_reads, radio_msgs, temp_MAE) across all 79 sensors; stops and writes nothing on any mismatch.

Inputs (read only):
    data/clean/messages.parquet, data/clean/sensors.parquet,
    analysis/baseline/out/b01_summary.csv, analysis/baseline/out/b02_per_sensor.csv, b02_summary.csv

Outputs (analysis/baseline/out/):
    b04_summary.csv      one row per family (Elsys, RN2483, all) x config
    b04_per_sensor.csv   one row per sensor x config
"""
import argparse
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

ap = argparse.ArgumentParser()
ap.add_argument("--hb", type=int, default=1, help="Quiet-mode heartbeat in hours (v4 default: 1)")
args = ap.parse_args()

TEMP_DB, RH_DB = 0.2, 2.0
HB_NORMAL_S = 3600
SLOT_S = 300
MAX_GAP_S = 3600
HB_QUIET_H = args.hb

DEFAULT = (30, 30)  # B4-reactive: 30 min empty -> 30 min climate read interval, HB_QUIET_H heartbeat
GRID = [(n_min, q_min) for n_min in (15, 30, 60) for q_min in (15, 30, 60)]
CONFIGS = [("B2", None, None)] + [
    ("B4-reactive" if (n_m, q_m) == DEFAULT else f"react n{n_m}_q{q_m}", n_m, q_m) for n_m, q_m in GRID
]

OUT = Path("analysis/baseline/out")
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

df = con.execute("""
    SELECT m.sensor, m.family,
           epoch(m.ts_utc)                               AS t,
           CAST(m.ts_local AS DATE)                      AS d_local,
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
    """Exact same causal rule as b01 / b02."""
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


def replay_reactive(t, temp, rh, is_clim, occ, n_s, q_s):
    """Return (sent, read, quiet_mode, rx_temp, rx_rh). q_s=None -> plain B2 (identical to b02)."""
    n = len(t)
    sent = np.zeros(n, bool)
    read = np.zeros(n, bool)
    quiet = np.zeros(n, bool)
    rx_t = np.full(n, np.nan)
    rx_h = np.full(n, np.nan)
    node_t = node_h = np.nan
    last_read = -1e18
    lt = None
    ltemp = lrh = np.nan
    locc = None
    hb_q = HB_QUIET_H * 3600
    last_occ_t = t[0] if n else 0.0  # conservative boot: start in NORMAL until n_s empty seconds elapse
    for i in range(n):
        ti = t[i]
        oi = occ[i]
        if oi:
            last_occ_t = ti
        q = (q_s is not None) and (not oi) and (ti - last_occ_t >= n_s)
        quiet[i] = q
        # climate read?
        if is_clim[i] and not np.isnan(temp[i]) and (not q or ti - last_read >= q_s):
            read[i] = True
            last_read = ti
            node_t = temp[i]
            if not np.isnan(rh[i]):
                node_h = rh[i]
        # send?
        hb = hb_q if q else HB_NORMAL_S
        if lt is None or np.isnan(ltemp):
            s = True
        else:
            s = (
                oi != locc
                or ti - lt >= hb
                or (
                    read[i]
                    and (
                        abs(node_t - ltemp) >= TEMP_DB
                        or (not np.isnan(node_h) and not np.isnan(lrh) and abs(node_h - lrh) >= RH_DB)
                    )
                )
            )
        if s:
            sent[i] = True
            lt, ltemp, lrh, locc = ti, node_t, node_h, oi
        rx_t[i], rx_h[i] = ltemp, lrh
    return sent, read, quiet, rx_t, rx_h


def onset_delays(t, occ, sent):
    onsets = np.flatnonzero(occ[1:] & ~occ[:-1]) + 1
    known = np.where(sent & occ, t, np.inf)
    next_known = np.minimum.accumulate(known[::-1])[::-1]
    d = next_known[onsets] - t[onsets]
    return d[np.isfinite(d)]


per_sensor, pooled = [], {}
for idx_s, (sensor, g) in enumerate(df.groupby("sensor", sort=False), 1):
    t = g.t.to_numpy(float)
    temp_true = g.temp_c.to_numpy(float)
    rh_true = g.rh.to_numpy(float)
    is_clim = g.is_climate.to_numpy(bool)
    occ = node_occupancy(t, g.motion.to_numpy(float), g.presence.to_numpy(float), bool(g.uses_presence.iloc[0]))
    fam = g.family.iloc[0]
    room_days = g.d_local.nunique()
    eval_mask = is_clim & ~np.isnan(temp_true)
    dur = np.minimum(np.diff(t, append=t[-1]), MAX_GAP_S)
    dur_sum = float(dur.sum())
    for name, n_min, q_min in CONFIGS:
        sent, read, quiet, rx_t, rx_h = replay_reactive(
            t, temp_true, rh_true, is_clim, occ,
            None if n_min is None else n_min * 60.0,
            None if q_min is None else q_min * 60.0,
        )
        te = np.abs(temp_true - rx_t)[eval_mask]
        te = te[~np.isnan(te)]
        he = np.abs(rh_true - rx_h)[eval_mask]
        he = he[~np.isnan(he)]
        idx = np.maximum.accumulate(np.where(sent, np.arange(len(sent)), 0))
        wrong_s = float((dur * (occ != occ[idx])).sum())
        dl = onset_delays(t, occ, sent)
        per_sensor.append({
            "sensor": sensor,
            "family": fam,
            "config": name,
            "room_days": room_days,
            "quiet_time_%": 100 * float((dur * quiet).sum() / dur_sum) if dur_sum else np.nan,
            "node_reads": int(read.sum()),
            "node_rule_checks": len(t),
            "radio_msgs": int(sent.sum()),
            "gateway_model_runs": int(sent.sum()),
            "temp_MAE": te.mean() if len(te) else np.nan,
        })
        p = pooled.setdefault((fam, name), {"te": [], "he": [], "dl": [], "wrong": 0.0, "total": 0.0, "qs": 0.0})
        p["te"].append(te)
        p["he"].append(he)
        p["dl"].append(dl)
        p["wrong"] += wrong_s
        p["total"] += dur_sum
        p["qs"] += float((dur * quiet).sum())
    if idx_s % 20 == 0 or idx_s == 79:
        print(f"  {idx_s}/79 sensors replayed", flush=True)

ps = pd.DataFrame(per_sensor)

# ---------------------------------------------------------------- GUARD G1: B2 reproduces b02_per_sensor.csv exactly
ref_ps = pd.read_csv(OUT / "b02_per_sensor.csv")
ref_b2 = ref_ps[ref_ps.config == "B2"][["sensor", "node_reads", "radio_msgs", "temp_MAE"]]
mine_b2 = ps[ps.config == "B2"][["sensor", "node_reads", "radio_msgs", "temp_MAE"]]
chk = mine_b2.merge(ref_b2, on="sensor", suffixes=("", "_b02"), how="outer", indicator=True)
unmatched = int((chk._merge != "both").sum())
d_reads = int((chk.node_reads - chk.node_reads_b02).abs().max())
d_msgs = int((chk.radio_msgs - chk.radio_msgs_b02).abs().max())
d_mae = float((chk.temp_MAE - chk.temp_MAE_b02).abs().max())
print(f"\nCHECK G1 vs b02_per_sensor (B2, {len(chk)} sensors): unmatched {unmatched}, "
      f"max |reads diff| = {d_reads}, max |msgs diff| = {d_msgs}, max |temp_MAE diff| = {d_mae:.2e}")
if unmatched or d_reads > 0 or d_msgs > 0 or d_mae > 1e-9:
    raise SystemExit("STOP (G1): B2 does not reproduce b02 exactly. Nothing written.")
print("CHECK G1 passed\n")

ps.to_csv(OUT / "b04_per_sensor.csv", index=False)

# Reference B0 message rates from b01_summary.csv for msgs_vs_B0_%
b01 = pd.read_csv(OUT / "b01_summary.csv")
b0_msgs_per_rd = b01[b01.policy == "B0"].set_index("family")["msgs_per_room_day"].to_dict()

SUMMARY_COLS = [
    "family", "config", "n_min", "q_min", "sensors", "room_days", "quiet_time_%",
    "reads_per_room_day", "reads_vs_B2_%", "msgs_per_room_day", "msgs_vs_B2_%", "msgs_vs_B0_%",
    "temp_MAE", "temp_p99", "temp_err_gt_0.5_%", "rh_MAE", "occ_wrong_%",
    "onset_delay_p50_s", "onset_delay_p95_s",
]
rows = []
for fam in ["Elsys", "RN2483", "all"]:
    sub_all = ps if fam == "all" else ps[ps.family == fam]
    b2 = sub_all[sub_all.config == "B2"]
    b0_m = b0_msgs_per_rd[fam]
    for name, n_min, q_min in CONFIGS:
        sub = sub_all[sub_all.config == name]
        ks = [k for k in pooled if k[1] == name and (fam == "all" or k[0] == fam)]
        te = np.concatenate([a for k in ks for a in pooled[k]["te"]])
        he = np.concatenate([a for k in ks for a in pooled[k]["he"]])
        dl = np.concatenate([a for k in ks for a in pooled[k]["dl"]])
        wrong = sum(pooled[k]["wrong"] for k in ks)
        total = sum(pooled[k]["total"] for k in ks)
        qs = sum(pooled[k]["qs"] for k in ks)
        rd = sub.room_days.sum()
        m_rd = sub.radio_msgs.sum() / rd
        rows.append({
            "family": fam,
            "config": name,
            "n_min": n_min,
            "q_min": q_min,
            "sensors": len(sub),
            "room_days": rd,
            "quiet_time_%": round(100 * qs / total, 1),
            "reads_per_room_day": round(sub.node_reads.sum() / rd, 1),
            "reads_vs_B2_%": round(100 * sub.node_reads.sum() / b2.node_reads.sum(), 1),
            "msgs_per_room_day": round(m_rd, 1),
            "msgs_vs_B2_%": round(100 * sub.radio_msgs.sum() / b2.radio_msgs.sum(), 1),
            "msgs_vs_B0_%": round(100 * m_rd / b0_m, 1),
            "temp_MAE": round(te.mean(), 3),
            "temp_p99": round(np.quantile(te, 0.99), 2),
            "temp_err_gt_0.5_%": round(100 * (te > 0.5).mean(), 2),
            "rh_MAE": round(he.mean(), 2),
            "occ_wrong_%": round(100 * wrong / total, 2),
            "onset_delay_p50_s": round(float(np.median(dl))) if len(dl) else None,
            "onset_delay_p95_s": round(float(np.quantile(dl, 0.95))) if len(dl) else None,
        })

summary = pd.DataFrame(rows, columns=SUMMARY_COLS)
summary.to_csv(OUT / "b04_summary.csv", index=False)

# Print clean comparison (all 79 sensors + B4-algo from b02_summary.csv)
b02_sum = pd.read_csv(OUT / "b02_summary.csv")
print("=== ALL 79 SENSORS (test months) ===")
print(summary[summary.family == "all"].drop(columns=["family", "sensors", "room_days"]).to_string(index=False))

print("\n=== BY FAMILY: B2 vs B4-algo (b02) vs B4-reactive (b04) ===")
b4_algo = b02_sum[b02_sum.config == "B4-algo"][["family", "config", "quiet_time_%", "reads_per_room_day", "reads_vs_B2_%", "msgs_per_room_day", "msgs_vs_B2_%", "temp_MAE", "temp_p99", "temp_err_gt_0.5_%", "occ_wrong_%"]]
b4_cmp = summary[summary.config.isin(["B2", "B4-reactive"])][["family", "config", "quiet_time_%", "reads_per_room_day", "reads_vs_B2_%", "msgs_per_room_day", "msgs_vs_B2_%", "temp_MAE", "temp_p99", "temp_err_gt_0.5_%", "occ_wrong_%"]]
print(pd.concat([b4_cmp, b4_algo], ignore_index=True).sort_values(["family", "config"]).to_string(index=False))
print(f"\nwritten: b04_summary.csv, b04_per_sensor.csv in {OUT} (HB_QUIET_H={HB_QUIET_H} h)")
con.close()
sys.stdout.flush()
os._exit(0)

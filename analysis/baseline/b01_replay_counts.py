"""Work-plan step 1 (read-only): baseline replay COUNTS on the cleaned TEST data.

Question answered
-----------------
For each baseline policy, how many times per room-day does each part of the pipeline work?
    node sensor reads   - how often the node reads its climate sensors
    node rule checks    - how often the node runs a send/no-send rule (tiny, but counted)
    radio messages      - how many messages the node sends
    gateway model runs  - how many times the gateway runs its model (once per received message)
And: does the receiver still know the room well enough (quality)?
These counts are later multiplied by measured / datasheet energy per action (work-plan steps 3-5).

Inputs (read only, never written)
---------------------------------
    data/clean/messages.parquet   one row per message (faithful layer)
    data/clean/sensors.parquet    which Elsys sensors report presence

Scope (decision D3)
-------------------
    Elsys + RN2483 sensors, test split only (2025-09-01 -> 2026-03-04, Amsterdam).
    Desk (ASCII) sensors are not replayed: they are extra presence input, not room nodes.

Node occupancy state (the agreed step-5 rules, applied causally at each message)
-------------------------------------------------------------------------------
    Elsys with presence : occupied = last reported presence code >= 1 (carried until the next report)
    RN2483, Elsys without presence:
                          occupied = motion seen in this 5-min UTC slot (up to now) or in the previous slot
                          (= the 5-min hold used in data/derived/occupancy_5min)
    This node state is also the TRUTH for the quality checks: the question is how well the receiver
    tracks what the node knows.

Policies
--------
    B0  status quo      : send every message (every reading + every event message), model on every message
    B1  fixed 15 min    : send a message only if >= 900 s since the last sent one; node reads only then
    B2  rule P3h        : send if occupancy state flipped, |dT| >= 0.2 C, |dRH| >= 2 %, or >= 3600 s since
                          the last sent message; node still reads every 5 min
    B3  offload all     : radio identical to B0, but the node runs no rule (the gateway decides)
    B4-algo / B4-LLM / dual prediction come in later steps.

Quality (receiver = last sent value, held until the next sent message)
----------------------------------------------------------------------
    temp_MAE, temp_p99, rh_MAE   : error at every climate message
    occ_wrong_%                  : share of time the receiver's occupancy differs from the node state,
                                   each message weighted by the time to the next message (capped at 3600 s)
    onset_delay p50/p95 (s)      : node turns occupied -> first SENT message saying occupied

Outputs (new files, nothing overwritten elsewhere)
--------------------------------------------------
    analysis/baseline/out/b01_summary.csv     one row per family x policy  (schema: see SUMMARY_COLS)
    analysis/baseline/out/b01_per_sensor.csv  one row per sensor x policy  (same counts, per sensor)

Notes / known simplifications
-----------------------------
    - Event-only messages carry no temperature; the node knows its last reading, so temperature and
      humidity are carried forward onto them for the deadband check (as in recheck r04).
    - Messages before a sensor's first temperature in the test period are always sent (conservative).
    - A room-day = a (sensor, Amsterdam date) with at least one message in the test period.
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

TEMP_DB, RH_DB = 0.2, 2.0      # P3h deadbands (°C, % RH)
HEARTBEAT_S = 3600             # P3h heartbeat
FIXED_S = 900                  # B1 interval
SLOT_S = 300                   # 5-min slot for the motion hold
MAX_GAP_S = 3600               # cap on the time weight of one message in occ_wrong_%

OUT = Path("analysis/baseline/out")
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---------------------------------------------------------------- 1. load (read-only)
df = con.execute("""
    SELECT m.sensor, m.family,
           epoch(m.ts_utc)                    AS t,
           CAST(m.ts_local AS DATE)           AS d_local,
           m.msg_type = 'climate'             AS is_climate,
           m.temp_c, CAST(m.rh AS DOUBLE)     AS rh,
           m.motion, m.presence,
           (m.family = 'Elsys' AND s.n_presence > 0) AS uses_presence
    FROM 'data/clean/messages.parquet' m
    JOIN 'data/clean/sensors.parquet'  s USING (sensor)
    WHERE m.split = 'test' AND m.family IN ('Elsys', 'RN2483')
    ORDER BY m.sensor, m.ts_utc, m.line_no
""").df()
print(f"loaded {len(df):,} test messages from {df.sensor.nunique()} sensors "
      f"({df.is_climate.sum():,} climate, {(~df.is_climate).sum():,} event)")


# ---------------------------------------------------------------- 2. node occupancy state
def node_occupancy(t, motion, presence, uses_presence):
    """Causal occupancy state at each message, following the agreed step-5 rules."""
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
            if motion[i] > 0:          # NaN > 0 is False
                last_motion_slot = slot
            occ[i] = last_motion_slot >= slot - 1
    return occ


# ---------------------------------------------------------------- 3. policies
def replay(t, temp, rh, occ, policy):
    """Return a boolean array: which messages the node sends under the policy."""
    if policy in ("B0", "B3"):
        return np.ones(len(t), dtype=bool)
    sent = np.zeros(len(t), dtype=bool)
    lt = ltemp = lrh = locc = None
    for i in range(len(t)):
        if lt is None or np.isnan(ltemp) or np.isnan(temp[i]):
            s = True if policy == "B2" else (lt is None or t[i] - lt >= FIXED_S)
        elif policy == "B1":
            s = t[i] - lt >= FIXED_S
        else:  # B2 = P3h
            s = (occ[i] != locc or t[i] - lt >= HEARTBEAT_S
                 or abs(temp[i] - ltemp) >= TEMP_DB
                 or (not np.isnan(rh[i]) and not np.isnan(lrh) and abs(rh[i] - lrh) >= RH_DB))
        if s:
            sent[i] = True
            lt, ltemp, lrh, locc = t[i], temp[i], rh[i], occ[i]
    return sent


def quality(t, temp, rh, occ, is_clim, sent):
    """Receiver error when it holds the last sent message's values."""
    idx = np.maximum.accumulate(np.where(sent, np.arange(len(sent)), 0))
    te = np.abs(temp - temp[idx])[is_clim]
    re = np.abs(rh - rh[idx])[is_clim]
    te, re = te[~np.isnan(te)], re[~np.isnan(re)]
    dur = np.minimum(np.diff(t, append=t[-1]), MAX_GAP_S)
    wrong_s = float((dur * (occ != occ[idx])).sum())
    onsets = np.flatnonzero(occ[1:] & ~occ[:-1]) + 1
    known = np.where(sent & occ, t, np.inf)
    next_known = np.minimum.accumulate(known[::-1])[::-1]
    delays = next_known[onsets] - t[onsets]
    return te, re, wrong_s, float(dur.sum()), delays[np.isfinite(delays)]


POLICIES = [("B0", "status quo (always-on)"),
            ("B1", "fixed 15 min"),
            ("B2", "rule P3h"),
            ("B3", "offload all")]

# ---------------------------------------------------------------- 4. replay per sensor
per_sensor, pooled = [], {}
for sensor, g in df.groupby("sensor", sort=False):
    t = g.t.to_numpy(float)
    temp = g.temp_c.ffill().to_numpy(float)          # node knows its last reading
    rh = g.rh.ffill().to_numpy(float)
    is_clim = g.is_climate.to_numpy(bool)
    occ = node_occupancy(t, g.motion.to_numpy(float), g.presence.to_numpy(float),
                         bool(g.uses_presence.iloc[0]))
    fam = g.family.iloc[0]
    room_days = g.d_local.nunique()
    for pol, _ in POLICIES:
        sent = replay(t, temp, rh, occ, pol)
        n_sent = int(sent.sum())
        reads = n_sent if pol == "B1" else int(is_clim.sum())
        rule_checks = len(t) if pol in ("B1", "B2") else 0
        te, re, wrong_s, total_s, dl = quality(t, temp, rh, occ, is_clim, sent)
        per_sensor.append({"sensor": sensor, "family": fam, "policy": pol, "room_days": room_days,
                           "n_messages_in_data": len(t), "node_reads": reads,
                           "node_rule_checks": rule_checks, "radio_msgs": n_sent,
                           "gateway_model_runs": n_sent,
                           "temp_MAE": te.mean() if len(te) else np.nan,
                           "occ_wrong_%": 100 * wrong_s / total_s if total_s else np.nan})
        p = pooled.setdefault((fam, pol), {"te": [], "re": [], "dl": [], "wrong": 0.0, "total": 0.0})
        p["te"].append(te); p["re"].append(re); p["dl"].append(dl)
        p["wrong"] += wrong_s; p["total"] += total_s
    print(f"  {sensor} ({fam}) done", flush=True)

ps = pd.DataFrame(per_sensor)
ps.to_csv(OUT / "b01_per_sensor.csv", index=False)

# ---------------------------------------------------------------- 5. summary per family x policy
SUMMARY_COLS = ["family", "policy", "name", "sensors", "room_days",
                "reads_per_room_day", "rule_checks_per_room_day", "msgs_per_room_day",
                "model_runs_per_room_day", "msgs_vs_B0_%",
                "temp_MAE", "temp_p99", "rh_MAE", "occ_wrong_%", "onset_delay_p50_s", "onset_delay_p95_s"]
rows = []
names = dict(POLICIES)
for fam in ["Elsys", "RN2483", "all"]:
    sub_all = ps if fam == "all" else ps[ps.family == fam]
    b0_msgs = sub_all[sub_all.policy == "B0"].radio_msgs.sum()
    for pol, _ in POLICIES:
        sub = sub_all[sub_all.policy == pol]
        keys = [k for k in pooled if k[1] == pol and (fam == "all" or k[0] == fam)]
        te = np.concatenate([a for k in keys for a in pooled[k]["te"]])
        re = np.concatenate([a for k in keys for a in pooled[k]["re"]])
        dl = np.concatenate([a for k in keys for a in pooled[k]["dl"]])
        wrong = sum(pooled[k]["wrong"] for k in keys); total = sum(pooled[k]["total"] for k in keys)
        rd = sub.room_days.sum()
        rows.append({"family": fam, "policy": pol, "name": names[pol], "sensors": len(sub), "room_days": rd,
                     "reads_per_room_day": round(sub.node_reads.sum() / rd, 1),
                     "rule_checks_per_room_day": round(sub.node_rule_checks.sum() / rd, 1),
                     "msgs_per_room_day": round(sub.radio_msgs.sum() / rd, 1),
                     "model_runs_per_room_day": round(sub.gateway_model_runs.sum() / rd, 1),
                     "msgs_vs_B0_%": round(100 * sub.radio_msgs.sum() / b0_msgs, 1),
                     "temp_MAE": round(te.mean(), 3), "temp_p99": round(np.quantile(te, .99), 2),
                     "rh_MAE": round(re.mean(), 2),
                     "occ_wrong_%": round(100 * wrong / total, 2),
                     "onset_delay_p50_s": round(float(np.median(dl))) if len(dl) else None,
                     "onset_delay_p95_s": round(float(np.quantile(dl, .95))) if len(dl) else None})
summary = pd.DataFrame(rows, columns=SUMMARY_COLS)
summary.to_csv(OUT / "b01_summary.csv", index=False)
print()
print(summary.to_string(index=False))
print(f"\nwritten: {OUT / 'b01_summary.csv'}, {OUT / 'b01_per_sensor.csv'}")

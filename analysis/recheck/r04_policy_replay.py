"""Recheck 4 (read-only): send/no-send policy replay on the TEST period, including event-only messages.

Differences from the old 06 script:
  - event-only messages (motion/presence, no temperature) are kept, so occupancy events are not lost;
  - only the agreed test period (2025-09-01 -> 2026-03-04, Amsterdam time) is replayed;
  - occupancy error is time-weighted (how long the receiver is wrong), not per message;
  - two occupancy definitions: 'raw' (state in each message) and 'held' (occupied until 15 min after the last motion);
  - messages per sensor-day use the days on which each sensor actually reported.
"""
import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)

TEMP_DB, RH_DB = 0.2, 2.0       # deadbands (°C, %RH)
HEARTBEAT_S = 3600
HOLD_S = 900                    # occupancy hold time for the 'held' definition
MAX_GAP_S = 3600                # a gap longer than this is not counted in time-weighted errors

con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")
df = con.execute("""
SELECT sensor,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys' ELSE 'RN2483' END AS family,
  epoch(time_received) AS t, time_received::DATE AS d,
  CASE WHEN temp_c > 45 THEN NULL ELSE temp_c END AS temp,
  CASE WHEN humidity = 0 OR humidity > 100 OR (sensor = '0004A30B001E4019' AND humidity > 90) THEN NULL ELSE humidity END AS rh,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN coalesce(presence >= 1, motion > 0) ELSE motion = 1 END AS occ
FROM 'data/eemcs-ecokai.parquet'
WHERE SendPer IS NULL AND hw_ver IS NULL
  AND (sensor LIKE 'A81758FFFE%' OR sensor LIKE '0004A30B00%')
  AND time_received >= TIMESTAMPTZ '2025-09-01 00:00:00+02' AND time_received < TIMESTAMPTZ '2026-03-05 00:00:00+01'
ORDER BY sensor, time_received
""").df()
df["is_climate"] = df.temp.notna()
df["occ"] = df.occ.fillna(False).astype(bool)
# carry the last known climate value onto event-only rows (the node knows its own temperature)
df[["temp", "rh"]] = df.groupby("sensor")[["temp", "rh"]].ffill()
df = df.dropna(subset=["temp", "rh"])
print(f"replaying {len(df):,} messages ({df.is_climate.sum():,} climate) from {df.sensor.nunique()} sensors")


def held_state(t, occ):
    """Occupied if any raw occupancy signal in the last HOLD_S seconds."""
    out = np.zeros(len(t), dtype=bool)
    last = -1e18
    for i in range(len(t)):
        if occ[i]:
            last = t[i]
        out[i] = t[i] - last <= HOLD_S
    return out


def replay(t, temp, rh, occ, policy):
    sent = np.zeros(len(t), dtype=bool)
    lt = ltemp = lrh = locc = None
    for i in range(len(t)):
        if lt is None or policy == "P0":
            s = True
        elif policy == "P1":
            s = t[i] - lt >= 900
        else:  # P3 family: occupancy flip, deadband, heartbeat
            s = (occ[i] != locc or t[i] - lt >= HEARTBEAT_S
                 or abs(temp[i] - ltemp) >= TEMP_DB or abs(rh[i] - lrh) >= RH_DB)
        if s:
            sent[i] = True
            lt, ltemp, lrh, locc = t[i], temp[i], rh[i], occ[i]
    return sent


def evaluate(t, temp, rh, occ_truth, occ_tx, is_clim, sent):
    idx = np.maximum.accumulate(np.where(sent, np.arange(len(sent)), 0))
    te = np.abs(temp - temp[idx])[is_clim]
    re = np.abs(rh - rh[idx])[is_clim]
    dur = np.minimum(np.diff(t, append=t[-1]), MAX_GAP_S)
    wrong_s = (dur * (occ_truth != occ_tx[idx])).sum()
    # onset delay: truth turns occupied -> first sent message saying occupied
    onsets = np.flatnonzero(occ_truth[1:] & ~occ_truth[:-1]) + 1
    known = np.where(sent & occ_tx, t, np.inf)
    next_known = np.minimum.accumulate(known[::-1])[::-1]
    delays = next_known[onsets] - t[onsets]
    return te, re, wrong_s, dur.sum(), delays[np.isfinite(delays)]


CASES = [("P0 always-on (current)", "P0", "raw"),
         ("P1 fixed 15 min", "P1", "raw"),
         ("P3 deadband + raw-occupancy flips + 1 h", "P3", "raw"),
         ("P3h deadband + held-occupancy (15 min) flips + 1 h", "P3", "held")]

rows = []
for fam, g_all in df.groupby("family"):
    groups = []
    for _, g in g_all.groupby("sensor", sort=False):
        t = g.t.to_numpy(); occ = g.occ.to_numpy()
        groups.append((t, g.temp.to_numpy(), g.rh.to_numpy(), occ, held_state(t, occ), g.is_climate.to_numpy()))
    sensor_days = g_all.groupby("sensor").d.nunique().sum()
    for name, pol, occ_def in CASES:
        n_sent = 0; tes, res, dl = [], [], []
        wrong_raw = wrong_held = total = 0.0
        for t, temp, rh, occ, held, clim in groups:
            tx = held if occ_def == "held" else occ
            sent = replay(t, temp, rh, tx, pol)
            n_sent += sent.sum()
            te, re, w_raw, tot, d = evaluate(t, temp, rh, occ, tx, clim, sent)
            _, _, w_held, _, d_held = evaluate(t, temp, rh, held, tx, clim, sent)
            tes.append(te); res.append(re); dl.append(d_held)
            wrong_raw += w_raw; wrong_held += w_held; total += tot
        te, re, dl = np.concatenate(tes), np.concatenate(res), np.concatenate(dl)
        rows.append({"family": fam, "policy": name,
                     "kept_%": round(100 * n_sent / len(g_all), 1),
                     "msgs/sensor-day": round(n_sent / sensor_days, 1),
                     "temp_MAE": round(te.mean(), 3), "temp_p99": round(np.quantile(te, .99), 2),
                     "RH_MAE": round(re.mean(), 2),
                     "occ_wrong_vs_raw_%": round(100 * wrong_raw / total, 2),
                     "occ_wrong_vs_held_%": round(100 * wrong_held / total, 2),
                     "onset_delay_held_p50_s": round(np.median(dl)) if len(dl) else None,
                     "onset_delay_held_p95_s": round(np.quantile(dl, .95)) if len(dl) else None})
        print("done", fam, name, flush=True)

out = pd.DataFrame(rows)
print(out.to_string(index=False))

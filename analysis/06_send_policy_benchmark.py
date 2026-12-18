"""Replay the real sensor streams through candidate send/no-send policies.

For each policy we count how many uplinks would still be sent and how well the receiver
(holding the last received value) reconstructs temperature, humidity and occupancy.
These numbers form the baseline benchmark for T2 (event-triggered / adaptive sensing).
"""
from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)

TEMP_DEADBAND_C = 0.2
RH_DEADBAND_PCT = 2.0
HEARTBEAT_S = 3600
EMPTY_PERIOD_S = 1800


@dataclass
class Policy:
    name: str
    deadband: bool          # send climate only when it moved more than the deadband
    occupancy_events: bool  # always send when occupancy state flips
    empty_period_s: int     # minimum period while the room is empty (0 = keep native rate)
    heartbeat_s: int        # always send at least this often (liveness)


POLICIES = [
    Policy("P0 always-on (current)", False, False, 0, 0),
    Policy("P1 fixed 15 min", False, False, 900, 900),
    Policy("P2 occupancy-adaptive (5 min busy / 30 min empty)", False, True, EMPTY_PERIOD_S, EMPTY_PERIOD_S),
    Policy("P3 deadband 0.2C/2%RH + occupancy events + 1 h heartbeat", True, True, 0, HEARTBEAT_S),
    Policy("P4 P3 + 30 min floor while empty", True, True, EMPTY_PERIOD_S, HEARTBEAT_S),
]


def replay(times, temp, rh, occupied, policy):
    """Return a boolean mask of messages that the policy would transmit."""
    sent = np.zeros(len(times), dtype=bool)
    last_t = last_temp = last_rh = None
    last_occ = None
    for i in range(len(times)):
        if last_t is None:
            send = True
        else:
            elapsed = times[i] - last_t
            occ_flip = policy.occupancy_events and occupied[i] != last_occ
            if policy.name.startswith("P0"):
                send = True
            elif occ_flip:
                send = True
            elif policy.heartbeat_s and elapsed >= policy.heartbeat_s:
                send = True
            else:
                min_gap = policy.empty_period_s if (policy.empty_period_s and not occupied[i]) else 0
                if policy.name.startswith("P1"):
                    send = elapsed >= policy.empty_period_s
                elif policy.deadband:
                    moved = abs(temp[i] - last_temp) >= TEMP_DEADBAND_C or abs(rh[i] - last_rh) >= RH_DEADBAND_PCT
                    send = moved and elapsed >= min_gap
                else:
                    send = elapsed >= (min_gap or 0) if not occupied[i] else True
        if send:
            sent[i] = True
            last_t, last_temp, last_rh, last_occ = times[i], temp[i], rh[i], occupied[i]
    return sent


def reconstruction(times, temp, rh, occupied, sent):
    """Zero-order hold at the receiver: errors vs the full stream, and occupancy detection delay."""
    idx = np.maximum.accumulate(np.where(sent, np.arange(len(sent)), 0))
    temp_err = np.abs(temp - temp[idx])
    rh_err = np.abs(rh - rh[idx])
    occ_wrong = occupied != occupied[idx]
    onsets = np.flatnonzero(occupied[1:] & ~occupied[:-1]) + 1
    delays = []
    for onset in onsets:
        later = np.flatnonzero(sent[onset:] & occupied[onset:])
        if len(later):
            delays.append(times[onset + later[0]] - times[onset])
    return temp_err, rh_err, occ_wrong, np.array(delays)


con = duckdb.connect()
con.execute("CREATE VIEW profile AS SELECT * FROM read_csv('analysis/out/sensor_profile.csv')")
frame = con.execute("""
SELECT r.sensor, epoch(r.time_received) AS t, r.temp_c, r.humidity,
       (coalesce(r.motion,0) > 0 OR coalesce(r.presence,0) >= 1) AS occupied
FROM 'data/eemcs-ecokai.parquet' r JOIN profile p USING (sensor)
WHERE p.family IN ('Elsys', 'RN2483-based')
  AND r.temp_c BETWEEN 5 AND 45 AND r.humidity BETWEEN 1 AND 100
ORDER BY r.sensor, r.time_received
""").df()
print(f"replaying {len(frame):,} climate messages from {frame.sensor.nunique()} sensors")

groups = [(g.t.to_numpy(), g.temp_c.to_numpy(), g.humidity.to_numpy(), g.occupied.to_numpy())
          for _, g in frame.groupby("sensor", sort=False)]
total_days = sum((t[-1] - t[0]) / 86400 for t, *_ in groups)

results = []
for policy in POLICIES:
    sent_total = 0
    temp_errs, rh_errs, occ_wrongs, delays = [], [], [], []
    for times, temp, rh, occupied in groups:
        sent = replay(times, temp, rh, occupied, policy)
        sent_total += sent.sum()
        te, re, ow, d = reconstruction(times, temp, rh, occupied, sent)
        temp_errs.append(te); rh_errs.append(re); occ_wrongs.append(ow); delays.append(d)
    te, re, ow, d = (np.concatenate(x) for x in (temp_errs, rh_errs, occ_wrongs, delays))
    results.append({
        "policy": policy.name,
        "uplinks_kept_%": round(100 * sent_total / len(frame), 1),
        "uplinks_per_sensor_day": round(sent_total / total_days, 1),
        "temp_MAE_C": round(te.mean(), 3),
        "temp_p99_err_C": round(np.quantile(te, 0.99), 2),
        "RH_MAE_%": round(re.mean(), 2),
        "occupancy_wrong_%": round(100 * ow.mean(), 2),
        "occ_onset_delay_median_s": round(np.median(d)) if len(d) else None,
        "occ_onset_delay_p95_s": round(np.quantile(d, 0.95)) if len(d) else None,
    })
    print("done", policy.name)

table = pd.DataFrame(results)
table.to_csv("analysis/out/send_policy_benchmark.csv", index=False)
print(table.to_string(index=False))

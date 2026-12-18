# `analysis/recheck/` — Dataset Quality & Policy Audit Scripts (`r01..r07`)

Independent verification scripts used to audit raw EEMCS sensor quality, reporting cadence, occupancy evidence, and hold-time calibration before building the thermal simulations.

## Contents
- `r01_raw_quality.py` — Checks missingness, duplicate timestamps, and out-of-range values.
- `r02_coverage_cadence.py` — Quantifies per-sensor uptime and actual transmission intervals.
- `r03_insights.py` — Extracts key statistical distributions across building sensors.
- `r04_policy_replay.py` — Replays candidate reporting rules on raw streams.
- `r05_gap_and_pir_change.py` — Inspects dropout gaps and PIR state-change behavior.
- `r06_occupancy_evidence.py` — Audits PIR/CO₂ occupancy signal reliability.
- `r07_hold_calibration.py` — Calibrates occupancy hold-window parameters.

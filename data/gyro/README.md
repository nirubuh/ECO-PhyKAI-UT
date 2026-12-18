# `data/gyro/` — Thingy:53 Gyroscope Capture Logs

Raw angular-velocity capture datasets recorded from the Nordic Thingy:53 BMI270 IMU during early hardware onboarding.

## Contents
- `fetch.py` — Utility script used to capture/save serial gyroscope readings.
- `still.json` — Stationary baseline noise/bias capture.
- `range500/` — Captures recorded with ±500 dps full-scale range.
- `range1000/` — Captures recorded with ±1000 dps full-scale range (eliminates clipping).
- `discarded/` — Superseded early test logs.

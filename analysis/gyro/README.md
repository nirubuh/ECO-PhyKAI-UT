# `analysis/gyro/` — Thingy:53 Gyroscope Calibration & Verification

Analysis scripts for evaluating the Thingy:53 BMI270 gyroscope logs stored in `data/gyro/`.

## Contents
- `gyro_common.py` — Shared loaders and helper functions for gyro JSON/CSV captures.
- `01_overview.py` — Plots full-capture angular velocity profiles.
- `02_still.py` — Measures stationary bias and noise floor.
- `03_axes.py` — Verifies X/Y/Z axis orientation and sign conventions.
- `04_turn90.py` — Integrates 90° rotation tests to check scale accuracy.
- `05_shake.py` — Analyzes high-rate shake dynamics.
- `06_clipping_demo.py` — Demonstrates ±500 dps saturation vs. ±1000 dps range.
- `out/` — Generated diagnostic plots (`range500/`, `range1000/`, `discarded/`).
- `discarded/` — Superseded early scripts kept for reference.

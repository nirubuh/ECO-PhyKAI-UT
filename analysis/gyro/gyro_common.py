"""Shared helpers for the Thingy:53 gyroscope analysis.

Every recording is a CSV written by firmware/thingy53-gyro/gyro_live.py:
    t_ms      Thingy clock, milliseconds since the Thingy booted
    gx/gy/gz  rotation rate around X/Y/Z in degrees per second (°/s)
    ax/ay/az  acceleration along X/Y/Z in m/s² (includes gravity)
"""
import os
import pathlib

import numpy as np
import pandas as pd

# Which dataset to analyse: the firmware's gyro range. Default 1000;
# reproduce the earlier analysis with  GYRO_RANGE=500  in the environment.
RANGE_DPS = int(os.environ.get("GYRO_RANGE", "1000"))
CLIP_DPS = RANGE_DPS * 0.998      # values at/above this are treated as clipped

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "gyro" / f"range{RANGE_DPS}"
OUT_DIR = pathlib.Path(__file__).resolve().parent / "out" / f"range{RANGE_DPS}"
OUT_DIR.mkdir(parents=True, exist_ok=True)

GYRO = ["gx_dps", "gy_dps", "gz_dps"]
ACC = ["ax_ms2", "ay_ms2", "az_ms2"]
AXES = ["X", "Y", "Z"]
LABELS = ["still", "spin-flat", "tilt", "roll", "turn90", "shake"]


def load(label: str) -> pd.DataFrame:
    """Load the newest recording with this label and add helper columns:
    t   = seconds since the first sample of this recording
    dt  = seconds between this sample and the previous one (0.01 at 100 Hz)
    """
    files = sorted(DATA_DIR.glob(f"{label}_*.csv"))
    if not files:
        raise FileNotFoundError(f"no recording for label '{label}' in {DATA_DIR}")
    d = pd.read_csv(files[-1])
    d["t"] = (d.t_ms - d.t_ms.iloc[0]) / 1000.0
    d["dt"] = d.t_ms.diff().fillna(10) / 1000.0
    return d


def integrate(rate_dps: pd.Series, dt_s: pd.Series, bias_dps: float = 0.0) -> pd.Series:
    """Turn a rotation RATE into an ANGLE: add up (rate - bias) * dt over time.
    This is a rectangle-rule numerical integral; at 100 Hz each step is 0.01 s."""
    return ((rate_dps - bias_dps) * dt_s).cumsum()


def magnitude(d: pd.DataFrame, cols) -> pd.Series:
    """Length of a 3D vector, e.g. total rotation speed sqrt(gx²+gy²+gz²)."""
    return np.sqrt((d[cols] ** 2).sum(axis=1))

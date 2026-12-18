"""External data step k01: clean the KNMI hourly weather data, station 290 Twenthe.

Why
---
The building-energy simulation needs OUTDOOR temperature (heat loss ~ indoor - outdoor) and solar radiation
(sun warms rooms, which affects the fitted cool-down curves). Our room-sensor data has neither.

Input (read only, never changed)
--------------------------------
    data/external/knmi/raw/uurgeg_290_2021-2030.zip   downloaded 2026-11-23 from cdn.knmi.nl
        SHA-256 3f76cbea4c06eff71136f49ff9d03fbe1baa17ef96af9f3b2306d79b8814bd2f   (checked below)
    data/external/knmi/raw/uurgeg_290_2021-2030.txt   the text table inside the zip (read from here)

File format (KNMI)
------------------
    31 explanation lines, then a header line starting with '# STN,YYYYMMDD,HH,...', then one row per hour.
    HH = 1..24 in UT; hour HH covers (HH-1):00 -> HH:00 UT. HH = 24 = midnight at the END of that date.
    Instantaneous values (T, U) are observed at the END of the hour; sums/means (Q, SQ, FH) cover the hour.
    Units are mostly tenths. Code -1 in SQ means "less than 0.05 h" (a trace), not a negative value.

Rules (same principles as our own cleaning)
-------------------------------------------
    K1  keep only 2024-07-31 .. 2026-03-05 (our data period plus one day of margin on each side)
    K2  convert units: T/10 -> °C, FH/10 -> m/s, SQ/10 -> h, Q (J/cm² per hour) * 10000 / 3600 -> mean W/m²
    K3  blank ONLY impossible values, and flag each one:
            temperature outside -40 .. 50 °C, humidity outside 0 .. 100 %, radiation < 0
    K4  SQ = -1 (trace) -> sun_h left empty, flag_sun_trace = TRUE (no number is invented)
    K5  keep the raw KNMI columns next to the converted ones, for tracing back

Output (new file)
-----------------
    data/external/knmi/knmi_290_hourly.parquet   one row per UT hour
    Columns:
        hour_start_utc    TIMESTAMPTZ  start of the KNMI hour (joins with our hour_utc / slot_utc)
        obs_time_utc      TIMESTAMPTZ  end of the hour = time T and U were observed
        knmi_date, knmi_hh             raw KNMI date (YYYYMMDD) and hour (1-24)
        temp_out_c        DOUBLE   outdoor air temperature at 1.5 m, °C, at obs_time_utc
        solar_wm2         DOUBLE   global solar radiation, mean over the hour, W/m²
        sun_h             DOUBLE   sunshine duration in the hour, h (empty if trace)
        wind_ms           DOUBLE   mean wind speed over the hour, m/s
        rh_out_pct        BIGINT   outdoor relative humidity, %, at obs_time_utc
        flag_temp_impossible, flag_rh_impossible, flag_solar_impossible, flag_sun_trace   BOOLEAN
        raw_T, raw_Q, raw_SQ, raw_FH, raw_U                                               BIGINT (as in the file)
"""
import hashlib
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

RAW_DIR = Path("data/external/knmi/raw")
ZIP = RAW_DIR / "uurgeg_290_2021-2030.zip"
TXT = RAW_DIR / "uurgeg_290_2021-2030.txt"
EXPECTED_SHA256 = "3f76cbea4c06eff71136f49ff9d03fbe1baa17ef96af9f3b2306d79b8814bd2f"
OUT = Path("data/external/knmi/knmi_290_hourly.parquet")
FIRST_DAY, LAST_DAY = 20240731, 20260305          # K1

# ---------------------------------------------------------------- 0. input fingerprint
sha = hashlib.sha256(ZIP.read_bytes()).hexdigest()
print(f"zip SHA-256 {sha}  ->  {'matches the download' if sha == EXPECTED_SHA256 else 'DOES NOT MATCH - stop'}")
if sha != EXPECTED_SHA256:
    raise SystemExit("input file changed since download; not continuing")

# ---------------------------------------------------------------- 1. parse
lines = TXT.read_text(encoding="latin-1").splitlines()
header_idx = next(i for i, ln in enumerate(lines) if ln.startswith("# STN,YYYYMMDD"))
columns = [c.strip() for c in lines[header_idx].lstrip("#").split(",")]
raw = pd.read_csv(TXT, skiprows=header_idx + 1, header=None, names=columns,
                  skipinitialspace=True, encoding="latin-1", dtype="Int64")
raw = raw.dropna(how="all")
print(f"parsed {len(raw):,} hourly rows, columns: {columns}")
print(f"file covers {raw.YYYYMMDD.min()} .. {raw.YYYYMMDD.max()}, stations: {sorted(raw.STN.unique().tolist())}")

# ---------------------------------------------------------------- 2. K1 period
df = raw[(raw.YYYYMMDD >= FIRST_DAY) & (raw.YYYYMMDD <= LAST_DAY)].copy()
print(f"K1: kept {len(df):,} rows for {FIRST_DAY} .. {LAST_DAY}")

# ---------------------------------------------------------------- 3. time
date = pd.to_datetime(df.YYYYMMDD.astype(str), format="%Y%m%d").dt.tz_localize("UTC")
df["obs_time_utc"] = date + pd.to_timedelta(df.HH.astype(int), unit="h")
df["hour_start_utc"] = df.obs_time_utc - pd.Timedelta(hours=1)

# ---------------------------------------------------------------- 4. K2 units, K3 impossible values, K4 trace code
t = df["T"].astype("float") / 10
q = df["Q"].astype("float") * 10000 / 3600
u = df["U"].astype("float")
sq = df["SQ"].astype("float")

df["flag_temp_impossible"] = ((t < -40) | (t > 50)).fillna(False).astype(bool)
df["flag_rh_impossible"] = ((u < 0) | (u > 100)).fillna(False).astype(bool)
df["flag_solar_impossible"] = (q < 0).fillna(False).astype(bool)
df["flag_sun_trace"] = (sq == -1).fillna(False).astype(bool)

df["temp_out_c"] = t.where(~df.flag_temp_impossible)
df["solar_wm2"] = q.where(~df.flag_solar_impossible)
df["rh_out_pct"] = u.where(~df.flag_rh_impossible).astype("Int64")
df["sun_h"] = (sq / 10).where(~df.flag_sun_trace)
df["wind_ms"] = df["FH"].astype("float") / 10

out = pd.DataFrame({
    "hour_start_utc": df.hour_start_utc, "obs_time_utc": df.obs_time_utc,
    "knmi_date": df.YYYYMMDD, "knmi_hh": df.HH,
    "temp_out_c": df.temp_out_c, "solar_wm2": df.solar_wm2.round(2), "sun_h": df.sun_h,
    "wind_ms": df.wind_ms, "rh_out_pct": df.rh_out_pct,
    "flag_temp_impossible": df.flag_temp_impossible, "flag_rh_impossible": df.flag_rh_impossible,
    "flag_solar_impossible": df.flag_solar_impossible, "flag_sun_trace": df.flag_sun_trace,
    "raw_T": df["T"], "raw_Q": df["Q"], "raw_SQ": df["SQ"], "raw_FH": df["FH"], "raw_U": df["U"],
}).sort_values("hour_start_utc").reset_index(drop=True)

# ---------------------------------------------------------------- 5. checks (printed, nothing fixed silently)
expected = pd.date_range(out.hour_start_utc.min(), out.hour_start_utc.max(), freq="h")
missing = expected.difference(out.hour_start_utc)
print("\nchecks")
print(f"  rows {len(out):,}; expected hours {len(expected):,}; missing hours {len(missing)}; "
      f"duplicate hours {out.hour_start_utc.duplicated().sum()}")
if len(missing):
    print(f"  first missing hours: {list(missing[:10])}")
for c in ["flag_temp_impossible", "flag_rh_impossible", "flag_solar_impossible", "flag_sun_trace"]:
    print(f"  {c}: {int(out[c].sum())}")
for c in ["temp_out_c", "solar_wm2", "sun_h", "wind_ms", "rh_out_pct"]:
    s = out[c].astype("float")
    print(f"  {c:11s} empty {int(s.isna().sum()):5d}   min {np.nanmin(s):8.2f}   median {np.nanmedian(s):8.2f}   max {np.nanmax(s):8.2f}")

# ---------------------------------------------------------------- 6. write
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.register("out_df", out)
con.execute(f"COPY (SELECT * FROM out_df ORDER BY hour_start_utc) TO '{OUT.as_posix()}' (FORMAT parquet)")
print(f"\nwritten {OUT} ({OUT.stat().st_size / 1024:.0f} kB)")
print(con.execute(f"DESCRIBE SELECT * FROM '{OUT.as_posix()}'").df()[["column_name", "column_type"]].to_string(index=False))
print("\nfirst rows:")
print(con.execute(f"SELECT * FROM '{OUT.as_posix()}' ORDER BY hour_start_utc LIMIT 5").df().to_string(index=False))

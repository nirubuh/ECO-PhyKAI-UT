"""Clean step c07: hourly building energy from the open UT Energy API, in faithful form.

Source (raw, never modified)
----------------------------
    data/building_energy_hourly.parquet, made by analysis/02_fetch_building_energy.py (energyapi.utwente.nl).
    Columns: building, energy_type, unit, ts (TIMESTAMPTZ), value (BIGINT), corrected (BOOLEAN, set by the API).
    8 buildings x electricity / heat (+ cold for 5 buildings) = 21 series, 1 Aug 2024 .. 4 Mar 2026 (local).
    The fetch converted the API's timestamp text to UTC and did not keep the text itself; the first hour is
    2024-07-31 22:00 UTC = 1 Aug 00:00 Amsterdam, so the offsets were read correctly.

What the inspection found (2026-11-23), and the rule for each
------------------------------------------------------------
    E1  Duplicate hour: every series has TWO rows for 2025-02-28 23:00 UTC (= 1 Mar 00:00 local, the boundary
        between the February and March requests). The first row has a normal value, the second is 0.
        Rule: keep the FIRST row in file order (the February request); put the other value in
        value_duplicate_other and set flag_duplicate_ts. Nothing is averaged or chosen by value.
    E2  Daylight-saving end (2024-10-27, 2025-10-26): the API merged the two local 02:00 hours into ONE row at
        00:00 UTC (electricity there is ~2x a normal hour and often has corrected = TRUE); 01:00 UTC is absent.
        Rule: keep the merged value as is and set flag_dst_two_hours (the row holds two hours of energy, so
        sums stay right); add the absent 01:00 UTC row with value empty and flag_hour_not_in_source.
        No value is split or invented.
    E3  Negative values: Ravelijn electricity 792 h (-1..-10 kWh, mostly winter nights, so not solar panels),
        Ravelijn heat 6 h and Zilverling heat 11 h (all -1 GJ). They are probably meter arithmetic: the series
        is whole GJ / kWh per hour (differences of a rounded meter register), so a -1 next to a +1 can be a
        rounding step, and Ravelijn electricity may be a difference of two meters. Blanking them would bias
        sums upwards. Rule: KEEP the value and set flag_negative (filterable). Decision needed from the user.
    E4  corrected (API flag) is kept unchanged. Cubicus electricity is corrected in 13,209 of 13,944 hours.
    E5  Heat and cold are whole GJ per hour (1 GJ = 277.8 kWh), so single hours are coarse (0, 1, 2 ...);
        only sums over days are meaningful. value_kwh is added for all types (electricity: same number).
    No series is excluded, no zero run is labelled as an outage: usability is judged in a later step.

Output (new file)
-----------------
    data/clean/building_energy_hourly.parquet   one row per building x energy_type x UTC hour (complete grid)
        building, energy_type, unit, hour_utc (TIMESTAMPTZ, join key with sensor_hourly.hour_utc and
        knmi hour_start_utc), hour_local (TIMESTAMP, Amsterdam), local_date, local_hour, split,
        value (as in the source), value_kwh, corrected, flag_negative, flag_dst_two_hours,
        flag_duplicate_ts, value_duplicate_other, flag_hour_not_in_source
"""
import hashlib
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

RAW = Path("data/building_energy_hourly.parquet")
OUT = Path("data/clean/building_energy_hourly.parquet")
GJ_TO_KWH = 1e6 / 3600          # 1 GJ = 277.78 kWh
SPLIT_UTC = pd.Timestamp("2025-09-01 00:00", tz="Europe/Amsterdam").tz_convert("UTC")
DST_END_DAYS = ["2024-10-27", "2025-10-26"]

print("raw SHA-256:", hashlib.sha256(RAW.read_bytes()).hexdigest())
raw = pd.read_parquet(RAW)
raw["ts"] = pd.to_datetime(raw.ts, utc=True)
raw["file_pos"] = np.arange(len(raw))
print(f"raw rows {len(raw):,}, series {raw.groupby(['building', 'energy_type']).ngroups}")

# E1 duplicates: keep the first row in file order, carry the other value
key = ["building", "energy_type", "ts"]
raw = raw.sort_values(key + ["file_pos"])
dup_other = raw[raw.duplicated(key, keep="first")].set_index(key).value.rename("value_duplicate_other")
assert not dup_other.index.duplicated().any(), "more than two rows for one hour"
e = raw.drop_duplicates(key, keep="first").set_index(key).join(dup_other).reset_index()
e["flag_duplicate_ts"] = e.value_duplicate_other.notna()
print(f"E1 duplicate hours: {int(e.flag_duplicate_ts.sum())} (at {sorted(e[e.flag_duplicate_ts].ts.astype(str).unique())})")

# E2 complete UTC grid per series; absent hours added empty
grid = pd.date_range(e.ts.min(), e.ts.max(), freq="h")
series = e[["building", "energy_type", "unit"]].drop_duplicates()
full = series.merge(pd.DataFrame({"ts": grid}), how="cross")
e = full.merge(e.drop(columns="file_pos"), on=["building", "energy_type", "unit", "ts"], how="left")
e["flag_hour_not_in_source"] = e.value.isna()
local = e.ts.dt.tz_convert("Europe/Amsterdam")
dst_merged = local.dt.strftime("%Y-%m-%d").isin(DST_END_DAYS) & (e.ts.dt.hour == 0)
e["flag_dst_two_hours"] = dst_merged & e.value.notna()
print(f"E2 hours not in source: {int(e.flag_hour_not_in_source.sum())} "
      f"(at {sorted(e[e.flag_hour_not_in_source].ts.astype(str).unique())})")

# E3, E5
e["flag_negative"] = e.value < 0
e["value_kwh"] = np.where(e.unit == "GJ", e.value * GJ_TO_KWH, e.value)
e["hour_utc"] = e.ts
e["hour_local"] = local.dt.tz_localize(None)
e["local_date"] = e.hour_local.dt.date
e["local_hour"] = e.hour_local.dt.hour
e["split"] = np.where(e.ts < SPLIT_UTC, "train", "test")
e["value"] = e.value.astype("Int64")
e["value_duplicate_other"] = e.value_duplicate_other.astype("Int64")
e["corrected"] = e.corrected.astype("boolean")

cols = ["building", "energy_type", "unit", "hour_utc", "hour_local", "local_date", "local_hour", "split", "value",
        "value_kwh", "corrected", "flag_negative", "flag_dst_two_hours", "flag_duplicate_ts",
        "value_duplicate_other", "flag_hour_not_in_source"]
e = e[cols].sort_values(["building", "energy_type", "hour_utc"]).reset_index(drop=True)
assert not e.duplicated(["building", "energy_type", "hour_utc"]).any()
OUT.parent.mkdir(parents=True, exist_ok=True)
duckdb.from_df(e).write_parquet(str(OUT))   # duckdb keeps hour_utc as TIMESTAMPTZ (UTC)

# ---------------------------------------------------------------- report
pd.set_option("display.width", 250)
summ = e.groupby(["building", "energy_type", "unit"]).agg(
    hours=("value", "size"), empty=("value", lambda v: int(v.isna().sum())),
    zero_share=("value", lambda v: round(float((v == 0).mean()), 3)),
    negative=("flag_negative", "sum"), corrected=("corrected", "sum"),
    min=("value", "min"), median=("value", "median"), max=("value", "max"),
    total_mwh=("value_kwh", lambda v: round(v.sum() / 1000, 1))).reset_index()
print("\n=== per series ===")
print(summ.to_string(index=False))
print(f"\nE3 negative values kept and flagged: {int(e.flag_negative.sum())}")
print(f"E2 rows holding two DST hours: {int(e.flag_dst_two_hours.sum())}")
print(f"\nwritten: {OUT} ({len(e):,} rows, {OUT.stat().st_size / 1e3:.0f} kB)")

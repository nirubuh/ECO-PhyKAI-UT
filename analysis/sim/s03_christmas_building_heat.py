"""Simulation step s03 (read-only check): did the BUILDINGS keep using heat during the Christmas breaks?

Why
---
s02 found that empty rooms only cooled from ~19.5 to ~17-18 °C over two weeks of Christmas, which physics says
is only possible if heat was still being supplied. This checks that independently with the buildings' own
heat meters. It uses the building data ON ITS OWN (no link to room sensors: there is no sensor -> building map).

Input (read only)
-----------------
    data/building_energy_hourly.parquet        columns: building, energy_type, unit, ts (UTC, hour start), value, corrected
        energy_type 'heat' (GJ per hour) and 'electricity' (kWh per hour, for context)
    data/external/knmi/knmi_290_hourly.parquet outdoor temperature, joined on ts = hour_start_utc

Periods (Amsterdam dates; ts is converted from UTC to Amsterdam time to assign the date)
-----------------------------------------------------------------------------------------
    for each winter (2024/25, 2025/26):
        before  = the 14 days before the break
        xmas    = the break (2024-12-21..2025-01-05, 2025-12-20..2026-01-04)
        after   = the 14 days after the break

Per building x energy type x winter x period
--------------------------------------------
    days, hours, sum, per_day       energy per day in the period (GJ or kWh)
    zero_hours_share                share of hours with value 0 (heat series are known to be coarse)
    corrected_hours                 hours flagged 'corrected' by the source
    temp_out_mean_c                 mean outdoor temperature in the period
    hdd_per_day                     heating degree-days per day = mean over days of max(0, 18 - daily mean temp_out_c)
    heat_per_hdd                    heat per degree-day (heat only), so cold and mild periods can be compared
    xmas_vs_normal_%                per_day (and heat_per_hdd) at Christmas as % of the mean of 'before' and 'after'

Output (new file)
-----------------
    analysis/sim/out/s03_building_christmas.csv
"""
from pathlib import Path

import duckdb
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out/s03_building_christmas.csv")
BREAKS = {"2024/25": ("2024-12-21", "2025-01-05"), "2025/26": ("2025-12-20", "2026-01-04")}

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.execute("""
    CREATE TEMP VIEW e AS
    SELECT b.building, b.energy_type, b.unit, b.value, b.corrected,
           CAST(timezone('Europe/Amsterdam', b.ts) AS DATE) AS local_date,
           w.temp_out_c
    FROM 'data/building_energy_hourly.parquet' b
    LEFT JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = b.ts
    WHERE b.energy_type IN ('heat', 'electricity')
""")

period_sql = []
for winter, (a, b) in BREAKS.items():
    period_sql.append(f"""
        WHEN local_date BETWEEN DATE '{a}' - INTERVAL 14 DAY AND DATE '{a}' - INTERVAL 1 DAY THEN '{winter}|before'
        WHEN local_date BETWEEN DATE '{a}' AND DATE '{b}'                                    THEN '{winter}|xmas'
        WHEN local_date BETWEEN DATE '{b}' + INTERVAL 1 DAY AND DATE '{b}' + INTERVAL 14 DAY THEN '{winter}|after'""")
case = "CASE " + "".join(period_sql) + " END"

res = con.execute(f"""
    WITH p AS (SELECT *, {case} AS wp FROM e),
    daily AS (
        SELECT building, energy_type, unit, wp, local_date,
               sum(value) AS day_sum, count(*) AS hours,
               sum(CASE WHEN value = 0 THEN 1 ELSE 0 END) AS zero_hours,
               sum(CASE WHEN corrected THEN 1 ELSE 0 END) AS corrected_hours,
               avg(temp_out_c) AS temp_out_day
        FROM p WHERE wp IS NOT NULL
        GROUP BY building, energy_type, unit, wp, local_date)
    SELECT building, energy_type, unit,
           split_part(wp, '|', 1) AS winter, split_part(wp, '|', 2) AS period,
           count(*) AS days, sum(hours) AS hours, round(sum(day_sum), 2) AS total,
           round(avg(day_sum), 3) AS per_day,
           round(sum(zero_hours) / sum(hours), 3) AS zero_hours_share,
           sum(corrected_hours) AS corrected_hours,
           round(avg(temp_out_day), 2) AS temp_out_mean_c,
           round(avg(greatest(0, 18 - temp_out_day)), 2) AS hdd_per_day
    FROM daily
    GROUP BY building, energy_type, unit, wp
""").df()
res["heat_per_hdd"] = (res.per_day / res.hdd_per_day).where(res.energy_type == "heat").round(3)

# Christmas compared with the mean of the two neighbouring periods
key = ["building", "energy_type", "winter"]
normal = res[res.period.isin(["before", "after"])].groupby(key)[["per_day", "heat_per_hdd"]].mean()
x = res[res.period == "xmas"].set_index(key)[["per_day", "heat_per_hdd"]]
cmp = (100 * x / normal).round(1).add_suffix("_xmas_vs_normal_%").reset_index()
res = res.merge(cmp, on=key, how="left")
res.loc[res.period != "xmas", ["per_day_xmas_vs_normal_%", "heat_per_hdd_xmas_vs_normal_%"]] = None

order = {"before": 0, "xmas": 1, "after": 2}
res = res.sort_values(["energy_type", "building", "winter", "period"], key=lambda s: s.map(order) if s.name == "period" else s)
OUT.parent.mkdir(parents=True, exist_ok=True)
res.to_csv(OUT, index=False)

cols = ["building", "winter", "period", "days", "per_day", "zero_hours_share", "corrected_hours",
        "temp_out_mean_c", "hdd_per_day", "heat_per_hdd", "per_day_xmas_vs_normal_%", "heat_per_hdd_xmas_vs_normal_%"]
print("=== HEAT (GJ per day) ===")
print(res[res.energy_type == "heat"][cols].to_string(index=False))
print("\n=== ELECTRICITY (kWh per day), for context ===")
print(res[res.energy_type == "electricity"][cols[:9] + ["per_day_xmas_vs_normal_%"]].to_string(index=False))
print("\n=== Christmas as % of neighbouring weeks (heat) ===")
h = res[(res.energy_type == "heat") & (res.period == "xmas")]
print(h[["building", "winter", "per_day_xmas_vs_normal_%", "heat_per_hdd_xmas_vs_normal_%"]].to_string(index=False))
print(f"\nwritten: {OUT}")

"""Step e01 (2026-11-26, user request): simulated saving % -> kWh with the building heat meters, and energy payback.
Design: analysis/sim/DESIGN-e01-energy.md (user decisions: building meters; key three planners; payback counts only
the Pi 5 gateway the system adds; energy only, no money). Read-only.

1. Saving % (72 main rooms, test season, with safeguard, 3 tau cases) from out/s15_planner_comparison.csv for
   C2_safeguard (current rule), C2+A_rule_90+VT10_sg (new method), C2+VT10_sg (new method, energy-focused).
2. Building heat (data/clean/building_energy_hourly.parquet, heat, value_kwh) per local day; heating degree-days
   HDD = max(0, 18 - daily mean KNMI outdoor temperature) as in s03.
   Energy signature per building on the 2024-25 heating months (train): daily kWh = a + b * HDD (least squares).
3. Test window 2025-10-01 .. 2026-03-04 (the simulation window; data ends 4 March):
     heat_all_kwh        metered heat (negative hours kept, as in the clean layer)
     heat_weather_kwh    b * window HDD, at most heat_all_kwh (space heating; the main base)
   kWh saved = saving % x base, per planner x tau case x base. Extra vs the current rule likewise.
   A building with all-zero heat (Cubicus) is reported as 'no heat data' and left out of the totals; a fit with
   R^2 < 0.5 is flagged, not dropped. Totals: 'all buildings with heat data' (a what-if, no room->building map).
4. Payback (one Pi 5 per building, 2.0-3.6 W, all hours; sensors already exist and are not counted):
     pi_share_pct     Pi kWh over the window / kWh saved over the window
     payback_days     Pi kWh for a full year / kWh saved per window day
   against the main base, for the total saving and for the extra saving of the new methods over the current rule.
Outputs (out/e01/): e01_signature.csv, e01_building_kwh.csv, e01_payback.csv
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "e01"
DIR.mkdir(exist_ok=True)
FIT_FROM, FIT_TO = "2024-10-01", "2025-03-31"
WIN_FROM, WIN_TO = "2025-10-01", "2026-03-04"
HDD_BASE_C = 18.0
MIN_R2 = 0.5
PI_W = {"low": 2.0, "high": 3.6}
PLANNERS = {"C2_safeguard": "current rule", "C2+A_rule_90+VT10_sg": "new method",
            "C2+VT10_sg": "new method, energy-focused"}
REF = "C2_safeguard"
CASES = {"optimistic": "saving_opt", "central": "saving_central", "pessimistic": "saving_pess"}

# ---------------------------------------------------------------- 1. saving %
cmp = pd.read_csv(OUT / "s15_planner_comparison.csv")
sav = cmp[cmp.planner.isin(PLANNERS)].drop_duplicates("planner").set_index("planner")
missing = set(PLANNERS) - set(sav.index)
if missing:
    raise SystemExit(f"STOP: planners missing in s15: {missing}")
print("saving % (72 main rooms, test season, with safeguard):")
print(sav[list(CASES.values())].loc[list(PLANNERS)].to_string())

# ---------------------------------------------------------------- 2. daily heat + degree-days
D = duckdb.sql(f"""
    WITH w AS (
        SELECT CAST(timezone('Europe/Amsterdam', hour_start_utc) AS DATE) AS local_date, avg(temp_out_c) AS t_out
        FROM 'data/external/knmi/knmi_290_hourly.parquet' GROUP BY 1
    ), h AS (
        SELECT building, local_date, sum(value_kwh) AS heat_kwh, count(value_kwh) AS hours,
               sum(CASE WHEN flag_negative THEN 1 ELSE 0 END) AS neg_hours
        FROM 'data/clean/building_energy_hourly.parquet' WHERE energy_type = 'heat' GROUP BY 1, 2
    )
    SELECT h.*, w.t_out, greatest(0, {HDD_BASE_C} - w.t_out) AS hdd FROM h LEFT JOIN w USING (local_date)
    ORDER BY building, local_date
""").df()
D["local_date"] = pd.to_datetime(D.local_date)
if D.hdd.isna().any():
    raise SystemExit(f"STOP: {int(D.hdd.isna().sum())} building-days without outdoor temperature")

sig, rows = [], []
for b, g in D.groupby("building"):
    fit = g[g.local_date.between(FIT_FROM, FIT_TO)]
    win = g[g.local_date.between(WIN_FROM, WIN_TO)]
    heat_all = win.heat_kwh.sum()
    s = {"building": b, "fit_days": len(fit), "window_days": len(win), "window_hdd": win.hdd.sum(),
         "heat_all_kwh": heat_all, "neg_hours_window": int(win.neg_hours.sum())}
    if fit.heat_kwh.abs().sum() == 0 or heat_all == 0:
        s.update(status="no heat data")
        sig.append(s)
        continue
    X = np.c_[np.ones(len(fit)), fit.hdd]
    (a, slope), *_ = np.linalg.lstsq(X, fit.heat_kwh.to_numpy(), rcond=None)
    pred = X @ np.array([a, slope])
    r2 = 1 - ((fit.heat_kwh - pred) ** 2).sum() / ((fit.heat_kwh - fit.heat_kwh.mean()) ** 2).sum()
    weather = min(max(slope, 0) * win.hdd.sum(), heat_all)
    s.update(a_kwh_per_day=a, b_kwh_per_hdd=slope, r2=r2, heat_weather_kwh=weather,
             weather_share_pct=100 * weather / heat_all,
             status="ok" if r2 >= MIN_R2 else f"weak fit (R2 < {MIN_R2})")
    sig.append(s)
    for p, label in PLANNERS.items():
        for case, col in CASES.items():
            pct = sav.loc[p, col]
            ref = sav.loc[REF, col]
            for base, kwh in [("weather-dependent (main)", weather), ("all heat (upper)", heat_all)]:
                rows.append({"building": b, "planner": p, "label": label, "tau_case": case, "base": base,
                             "base_kwh": kwh, "saving_pct": pct, "kwh_saved": pct / 100 * kwh,
                             "extra_kwh_vs_current": (pct - ref) / 100 * kwh})
SIG = pd.DataFrame(sig)
SIG.round(3).to_csv(DIR / "e01_signature.csv", index=False)
print(f"\n=== energy signature on {FIT_FROM} .. {FIT_TO} (daily heat kWh = a + b x HDD) and the window "
      f"{WIN_FROM} .. {WIN_TO} ===")
print(SIG.round(2).to_string(index=False))

K = pd.DataFrame(rows)
tot = K.groupby(["planner", "label", "tau_case", "base"], sort=False)[["base_kwh", "kwh_saved",
                                                                        "extra_kwh_vs_current"]].sum().reset_index()
tot.insert(0, "building", "ALL buildings with heat data")
K = pd.concat([K, tot], ignore_index=True)
K.round(1).to_csv(DIR / "e01_building_kwh.csv", index=False)

show = K[(K.building == "ALL buildings with heat data")].pivot_table(
    index=["base", "label"], columns="tau_case", values="kwh_saved", sort=False)[list(CASES)]
print(f"\n=== kWh saved over the window, all {SIG.status.ne('no heat data').sum()} buildings with heat data "
      f"(what-if: their rooms behave like our 72 main rooms) ===")
print((show / 1000).round(1).rename(columns=lambda c: f"{c} (MWh)").to_string())
cen = K[(K.tau_case == "central") & (K.base == "weather-dependent (main)") & (K.building != "ALL buildings with heat data")]
print("\n=== per building, central tau, weather-dependent base: MWh saved (extra vs current rule) ===")
pb = cen.pivot_table(index="building", columns="label", values="kwh_saved", sort=False) / 1000
ex = cen.pivot_table(index="building", columns="label", values="extra_kwh_vs_current", sort=False) / 1000
print(pb.round(1).to_string())
print(ex.drop(columns="current rule").round(1).add_prefix("extra: ").to_string())

# ---------------------------------------------------------------- 4. energy payback (Pi 5 per building)
win_days = (pd.Timestamp(WIN_TO) - pd.Timestamp(WIN_FROM)).days + 1
pay = []
for _, r in cen.iterrows():
    for lvl, w in PI_W.items():
        pi_win = w * 24 * win_days / 1000
        pi_year = w * 24 * 365 / 1000
        for what, saved in [("total saving", r.kwh_saved), ("extra vs current rule", r.extra_kwh_vs_current)]:
            if r.planner == REF and what != "total saving":
                continue
            pay.append({"building": r.building, "planner": r.planner, "label": r.label, "pi_power": f"{w} W",
                        "what": what, "kwh_saved_window": saved, "pi_kwh_window": pi_win, "pi_kwh_year": pi_year,
                        "pi_share_pct": 100 * pi_win / saved if saved > 0 else np.nan,
                        "payback_days": pi_year / (saved / win_days) if saved > 0 else np.nan})
PB = pd.DataFrame(pay)
PB.round(2).to_csv(DIR / "e01_payback.csv", index=False)
print(f"\n=== energy payback, one Pi 5 per building, central tau, weather-dependent base (window {win_days} days) ===")
print(PB.groupby(["label", "what", "pi_power"], sort=False).agg(
    buildings=("building", "size"), pi_share_pct_median=("pi_share_pct", "median"),
    pi_share_pct_max=("pi_share_pct", "max"), payback_days_median=("payback_days", "median"),
    payback_days_max=("payback_days", "max")).round(2).to_string())
print(f"\nwritten: {DIR / 'e01_signature.csv'}, {DIR / 'e01_building_kwh.csv'}, {DIR / 'e01_payback.csv'}")

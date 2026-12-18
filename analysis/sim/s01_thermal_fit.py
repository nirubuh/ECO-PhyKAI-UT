"""Simulation step s01: fit a first-order RC (1R1C) thermal model per room, two variants, and test them.

Model (grey-box: physics shape, numbers from data), one step = one hour
-----------------------------------------------------------------------
    temp_in(h+1) - temp_in(h) = - k * (temp_in(h) - temp_out(h)) + heat terms
        k      fraction of the indoor-outdoor gap lost per hour  ->  tau_h = -1 / ln(1 - k)   (time constant, hours)

    Variant A  "dark"     : heat terms = gain                                   fitted on EMPTY + DARK hour pairs
    Variant B  "with sun" : heat terms = gain_night * (1-is_day) + gain_day * is_day + s * solar_wm2
                                                                                fitted on ALL EMPTY hour pairs
        gain*  constant warming while the room is empty (setback heating, equipment), °C per hour
        s      how strongly this room warms per W/m² of KNMI solar radiation, °C per hour per (W/m²)
        is_day 1 if solar_wm2 > 0 in the step's hour
    Fitted by ordinary least squares (numpy.linalg.lstsq), per sensor (one sensor stands for one room).

Column-name map (agreed, to avoid confusion)
--------------------------------------------
    temp_in_c   = sensor_hourly.temp_last  (last indoor reading in the hour ~ END of the hour)
    temp_out_c  = knmi_290_hourly.temp_out_c (observed at the END of the KNMI hour)
    solar_wm2   = knmi_290_hourly.solar_wm2  (mean over the hour)
    hour_utc    = sensor_hourly.hour_utc = occupancy_hourly.hour_utc = knmi_290_hourly.hour_start_utc (START, UTC)
    is_empty    = occupancy_hourly.any_occupied = FALSE AND n_slots_known = 12 (all 12 slots known, none occupied)
    split       = train / test as agreed (Amsterdam date)
    Not used: temp_mean/min/max, rh*, light*, local_* (description only), KNMI raw columns.

Hour pair (h -> h+1) is used when
---------------------------------
    both hours exist, are consecutive (exactly 1 h apart), both is_empty, both have temp_in_c.
    The step from end of hour h to end of hour h+1 IS hour h+1, so the sun term uses solar_wm2 of hour h+1.
    Variant A additionally needs solar_wm2 = 0 in hour h AND hour h+1 (dark pair).

How the variants are judged (data the fit has not seen)
------------------------------------------------------
    1. Inside the TRAIN pairs of each sensor (time order): fit on the first 70 % ("fit70"),
       validate on the last 30 % ("val").  ->  choose the variant on val.
    2. Refit on ALL train pairs  ->  final parameters  ->  report once on the TEST months ("test").
    3. Free-run test (what the simulation does): for each EMPTY STRETCH (run of consecutive empty hours with
       temp_in_c), take the measured temp_in_c only at the start, then let the model run alone for
       H = 1, 3, 6, 12, 24 hours using temp_out_c (and solar for B). Compare with the measured temp_in_c.
       Baseline "persistence": temperature stays at its start value.
       light_set = 'dark' if every hour up to H is dark, else 'with_day'.
       Metrics: rmse_c (typical error), bias_c = mean(predicted - measured) (negative = model too cold
       -> would overstate setback savings).
    4. tau stability: refit on the TEST pairs alone -> tau_test_refit_h, compared with the train tau.

Usable fit (fit_ok) and flags
-----------------------------
    fit_ok    : >= MIN_PAIRS pairs, 0 < k < 1, TAU_OK_MIN <= tau_h <= TAU_OK_MAX; B also needs >= MIN_DAY_PAIRS day pairs.
    fit_reason: why not ok (kept in the output, never silently dropped)
    flag_tau_outside_typical: tau outside TAU_TYP_MIN..TAU_TYP_MAX (typical rooms), for inspection only

Inputs (read only)
------------------
    data/clean/sensor_hourly.parquet, data/derived/occupancy_hourly.parquet,
    data/external/knmi/knmi_290_hourly.parquet

Outputs (new files)
-------------------
    data/derived/room_thermal_params.parquet   one row per sensor x variant  (schema: PARAM_COLS)
    analysis/sim/out/s01_freerun_eval.csv      one row per sensor x model x period x light_set x horizon
    analysis/sim/out/s01_summary.csv           fleet summary per model x period x light_set x horizon
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

MIN_PAIRS = 100
MIN_DAY_PAIRS = 30
TAU_OK_MIN, TAU_OK_MAX = 5, 500        # physically possible range for a usable fit
TAU_TYP_MIN, TAU_TYP_MAX = 10, 200     # typical rooms; outside -> flag only
FIT_SHARE = 0.70
HORIZONS = [1, 3, 6, 12, 24]

OUT_PARAMS = Path("data/derived/room_thermal_params.parquet")
OUT_DIR = Path("analysis/sim/out")
OUT_DIR.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")

# ---------------------------------------------------------------- 1. assemble hourly rows (read only)
hourly = con.execute("""
    SELECT h.sensor, h.family, h.hour_utc, h.split,
           CASE WHEN h.n_temp > 0 THEN h.temp_last END                   AS temp_in_c,
           w.temp_out_c, w.solar_wm2,
           coalesce(o.any_occupied = FALSE AND o.n_slots_known = 12, FALSE) AS is_empty
    FROM 'data/clean/sensor_hourly.parquet' h
    JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc
    WHERE h.family IN ('Elsys', 'RN2483')
    ORDER BY h.sensor, h.hour_utc
""").df()
hourly["hour_utc"] = pd.to_datetime(hourly.hour_utc, utc=True)
print(f"hourly rows: {len(hourly):,} for {hourly.sensor.nunique()} sensors; "
      f"empty hours with temp: {(hourly.is_empty & hourly.temp_in_c.notna()).sum():,}")


# ---------------------------------------------------------------- 2. helpers
def make_pairs(g):
    """Consecutive empty hour pairs h -> h+1 with indoor temperature in both."""
    nxt = g.shift(-1)
    ok = ((nxt.hour_utc - g.hour_utc) == pd.Timedelta(hours=1)) & g.is_empty & nxt.is_empty.astype(bool) \
        & g.temp_in_c.notna() & nxt.temp_in_c.notna()
    p = pd.DataFrame({
        "hour_utc": g.hour_utc, "split": g.split,
        "x": g.temp_in_c - g.temp_out_c,                 # indoor-outdoor gap at the start of the step
        "y": nxt.temp_in_c - g.temp_in_c,                # change over the step
        "solar": nxt.solar_wm2,                          # sun during the step (= hour h+1)
        "dark": (g.solar_wm2 == 0) & (nxt.solar_wm2 == 0),
    })[ok.fillna(False).astype(bool)]
    p["is_day"] = (p.solar > 0).astype(float)
    return p


def design(p, variant):
    if variant == "A":
        return np.column_stack([-p.x, np.ones(len(p))])
    return np.column_stack([-p.x, 1 - p.is_day, p.is_day, p.solar])


def fit(p, variant):
    """Least squares; returns dict of parameters + reason if not usable."""
    p = p[p.dark] if variant == "A" else p
    res = {"n_pairs": len(p), "n_day_pairs": int(p.is_day.sum()) if variant == "B" else 0}
    if len(p) < 3:
        return {**res, "coef": None, "r2": np.nan, "reason": f"too few pairs ({len(p)})"}
    X, y = design(p, variant), p.y.to_numpy()
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    ss_tot = ((y - y.mean()) ** 2).sum()
    r2 = 1 - ((y - X @ coef) ** 2).sum() / ss_tot if ss_tot > 0 else np.nan
    k = coef[0]
    tau = -1 / np.log(1 - k) if 0 < k < 1 else np.nan
    reasons = []
    if len(p) < MIN_PAIRS:
        reasons.append(f"pairs {len(p)} < {MIN_PAIRS}")
    if variant == "B" and res["n_day_pairs"] < MIN_DAY_PAIRS:
        reasons.append(f"day pairs {res['n_day_pairs']} < {MIN_DAY_PAIRS}")
    if not 0 < k < 1:
        reasons.append(f"k = {k:.4f} not in (0, 1)")
    elif not TAU_OK_MIN <= tau <= TAU_OK_MAX:
        reasons.append(f"tau {tau:.1f} h outside {TAU_OK_MIN}-{TAU_OK_MAX}")
    return {**res, "coef": coef, "k": k, "tau": tau, "r2": r2, "reason": "; ".join(reasons)}


def stretches(g):
    """Runs of consecutive empty hours with indoor temperature -> list of row-index arrays."""
    usable = g.is_empty & g.temp_in_c.notna()
    new_run = ~usable | (g.hour_utc.diff() != pd.Timedelta(hours=1)) | ~usable.shift(1, fill_value=False)
    run_id = new_run.cumsum()
    return [idx.to_numpy() for _, idx in g[usable].groupby(run_id[usable]).groups.items() if len(idx) >= 2]


def free_run(g, rows, model, coef):
    """Simulate from the measured start temperature; return {H: (pred, measured, all_dark)}."""
    t_in, t_out, sol = g.temp_in_c.to_numpy(), g.temp_out_c.to_numpy(), g.solar_wm2.to_numpy()
    r = list(rows)                     # g has a 0..n-1 index (reset_index), so labels = positions
    T = t_in[r[0]]
    out, dark = {}, sol[r[0]] == 0
    for j in range(1, min(len(r), max(HORIZONS) + 1)):
        s = sol[r[j]]
        dark = dark and s == 0
        if model == "A":
            T = T - coef[0] * (T - t_out[r[j - 1]]) + coef[1]
        elif model == "B":
            day = 1.0 if s > 0 else 0.0
            T = T - coef[0] * (T - t_out[r[j - 1]]) + coef[1] * (1 - day) + coef[2] * day + coef[3] * s
        # persistence: T unchanged
        if j in HORIZONS:
            out[j] = (T, t_in[r[j]], dark)
    return out


# ---------------------------------------------------------------- 3. per sensor: fit, validate, test
params, evals = [], []
for sensor, g in hourly.groupby("sensor", sort=False):
    g = g.reset_index(drop=True)
    fam = g.family.iloc[0]
    pairs = make_pairs(g)
    tr, te = pairs[pairs.split == "train"], pairs[pairs.split == "test"]
    cut = tr.hour_utc.iloc[int(len(tr) * FIT_SHARE)] if len(tr) >= 10 else None
    fit70_pairs = tr[tr.hour_utc < cut] if cut is not None else tr.iloc[:0]

    runs = stretches(g)
    run_period = []
    for rows in runs:
        start_t, start_split = g.hour_utc.iloc[rows[0]], g.split.iloc[rows[0]]
        if start_split == "test":
            run_period.append("test")
        elif cut is not None and start_t >= cut:
            run_period.append("val")
        else:
            run_period.append(None)               # inside the fit70 window: not used for judging

    for variant in ["A", "B"]:
        f70, fall, ftest = fit(fit70_pairs, variant), fit(tr, variant), fit(te, variant)
        c = fall["coef"]
        row = {"sensor": sensor, "family": fam, "variant": variant,
               "n_pairs_train": fall["n_pairs"], "n_day_pairs_train": fall["n_day_pairs"],
               "n_pairs_fit70": f70["n_pairs"], "n_pairs_test": ftest["n_pairs"],
               "k_per_h": fall.get("k", np.nan), "tau_h": fall.get("tau", np.nan),
               "gain_c_per_h": c[1] if (c is not None and variant == "A") else np.nan,
               "gain_night_c_per_h": c[1] if (c is not None and variant == "B") else np.nan,
               "gain_day_c_per_h": c[2] if (c is not None and variant == "B") else np.nan,
               "solar_c_per_h_per_wm2": c[3] if (c is not None and variant == "B") else np.nan,
               "r2_train": fall["r2"],
               "tau_fit70_h": f70.get("tau", np.nan), "tau_test_refit_h": ftest.get("tau", np.nan),
               "fit_ok": fall["reason"] == "", "fit_reason": fall["reason"] or "ok"}
        row["flag_tau_outside_typical"] = bool(np.isfinite(row["tau_h"])
                                               and not TAU_TYP_MIN <= row["tau_h"] <= TAU_TYP_MAX)
        params.append(row)

        # free-run judging: val uses the fit70 parameters, test uses the all-train parameters
        for period, fobj in [("val", f70), ("test", fall)]:
            if fobj["coef"] is None or fobj["reason"]:
                continue
            for rows, rp in zip(runs, run_period):
                if rp != period:
                    continue
                for H, (pred, meas, dark) in free_run(g, rows, variant, fobj["coef"]).items():
                    evals.append({"sensor": sensor, "family": fam, "model": variant, "period": period,
                                  "light_set": "dark" if dark else "with_day", "horizon_h": H,
                                  "err": pred - meas})
    # baseline "persistence" (temperature stays at its start value), on the same val / test stretches
    for rows, rp in zip(runs, run_period):
        if rp is None:
            continue
        for H, (pred, meas, dark) in free_run(g, rows, "persistence", None).items():
            evals.append({"sensor": sensor, "family": fam, "model": "persistence", "period": rp,
                          "light_set": "dark" if dark else "with_day", "horizon_h": H, "err": pred - meas})
    print(f"  {sensor} ({fam}) pairs train {len(tr):5d} test {len(te):5d} stretches {len(runs):4d}", flush=True)

prm = pd.DataFrame(params)
PARAM_COLS = list(prm.columns)
con.register("prm", prm)
con.execute(f"COPY (SELECT * FROM prm ORDER BY sensor, variant) TO '{OUT_PARAMS.as_posix()}' (FORMAT parquet)")

# ---------------------------------------------------------------- 4. free-run metrics
ev = pd.DataFrame(evals)
per =(ev.groupby(["sensor", "family", "model", "period", "light_set", "horizon_h"])
         .err.agg(n_stretches="size", rmse_c=lambda e: float(np.sqrt((e ** 2).mean())), bias_c="mean")
         .reset_index())
per.to_csv(OUT_DIR / "s01_freerun_eval.csv", index=False)

# fleet summary: median over rooms; plus head-to-head counts on rooms that have both A and B
summ = (per.groupby(["model", "period", "light_set", "horizon_h"])
           .agg(rooms=("sensor", "nunique"), stretches=("n_stretches", "sum"),
                median_rmse_c=("rmse_c", "median"), median_bias_c=("bias_c", "median"))
           .reset_index())
wide = per.pivot_table(index=["sensor", "period", "light_set", "horizon_h"], columns="model", values="rmse_c")
for c in ["A", "B", "persistence"]:
    if c not in wide:
        wide[c] = np.nan


def better(w, a, b):
    """Rooms (with both values) where model a has a lower RMSE than model b."""
    both = w[[a, b]].dropna()
    return len(both), int((both[a] < both[b]).sum())


h2h = []
for (period, light, H), w in wide.groupby(level=["period", "light_set", "horizon_h"]):
    n_ab, b_wins = better(w, "B", "A")
    n_ap, a_wins = better(w, "A", "persistence")
    n_bp, bp_wins = better(w, "B", "persistence")
    h2h.append({"period": period, "light_set": light, "horizon_h": H,
                "rooms_A_and_B": n_ab, "rooms_B_better_than_A": b_wins,
                "rooms_A_better_than_persistence": a_wins, "rooms_B_better_than_persistence": bp_wins})
summ = summ.merge(pd.DataFrame(h2h), on=["period", "light_set", "horizon_h"], how="left")
summ.to_csv(OUT_DIR / "s01_summary.csv", index=False)

# ---------------------------------------------------------------- 5. print
print("\n=== fits (all train pairs) ===")
print(prm.groupby(["variant", "family"]).agg(
    sensors=("sensor", "size"), fit_ok=("fit_ok", "sum"),
    tau_median_h=("tau_h", "median"), tau_p10_h=("tau_h", lambda s: s.quantile(.1)),
    tau_p90_h=("tau_h", lambda s: s.quantile(.9)), r2_median=("r2_train", "median"),
    flagged_outside_typical=("flag_tau_outside_typical", "sum")).round(3).to_string())
print("\n=== reasons a fit is not usable ===")
print(prm[~prm.fit_ok].groupby(["variant", "fit_reason"]).size().to_string())
ok = prm[prm.fit_ok]
print("\n=== tau stability (fit_ok rooms): train tau vs test-refit tau ===")
stab = ok.dropna(subset=["tau_test_refit_h"]).assign(ratio=lambda d: d.tau_test_refit_h / d.tau_h)
print(stab.groupby("variant").ratio.describe(percentiles=[.1, .5, .9]).round(2).to_string())
print("\n=== free-run summary (median over rooms) ===")
print(summ.sort_values(["period", "light_set", "horizon_h", "model"]).round(3).to_string(index=False))
print(f"\nwritten: {OUT_PARAMS}, {OUT_DIR / 's01_freerun_eval.csv'}, {OUT_DIR / 's01_summary.csv'}")

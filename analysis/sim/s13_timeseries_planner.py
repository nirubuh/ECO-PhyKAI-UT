"""Step s13 (2026-11-24, workflow step 2): weekly planners from pretrained time-series models (zero-shot).

Why
---
Do pretrained forecasters plan rooms better than the rules (C2), the logistic model (s12) and, later, the LLM (s10)?
They forecast each room's HOURLY occupancy for the coming week, which also gives an arrival hour (the comfort lever
found in s12b: late warm-ups cause most extra cold hours). Zero-shot: the models are NOT fitted to our data.

Models (downloaded 2026-11-24, all Apache-2.0, see DOWNLOADS-timeseries.md), CPU only
    chronos2          amazon/chronos-2 (120M), history only
    chronos2_cal      the same + the confirmed closure blocks as a past AND known-future covariate (0/1 per hour):
                      the same calendar information C2 / LR_cal get, nothing else (user rule)
    chronos2s         autogluon/chronos-2-small (28M), history only
    chronos2s_cal     the same + closure blocks
    timesfm25         google/timesfm-2.5-200m-transformers (200M), history only (no covariates in this version)

Input per room and planning Monday M (no look-ahead: only hours BEFORE M 00:00 local)
    target   hourly occupied share = occupied 5-min slots / known slots in the hour (occupancy_hourly.parquet,
             occupied_share; room = max over its sensors), on a regular local-hour grid. Unknown hours stay NaN
             (the DST duplicate hour in October is merged with max; the missing March hour is NaN).
    context  the CONTEXT_H = 1,344 h (8 weeks) before M: the same 8-week look-back as every other planner.
             Chronos-2 reads NaN natively (it masks unknown hours). TimesFM 2.5 cannot: for TimesFM ONLY, leading
             unknown hours are cut off and inner gaps are filled by linear interpolation before the call. This is a
             model-input step, nothing is written back to the data.
    horizon  168 h = Monday 00:00 .. Sunday 23:00. Chronos-2: one call. TimesFM 2.5 (128 h per call in the
             transformers version): 128 h, then its median is appended to the context and the last 40 h are
             forecast (the usual autoregressive continuation).

From hourly quantile forecasts to a weekly plan (rules fixed in advance, no tuning on test data)
    stay hour        an hour counts as a stay if its occupied share >= 0.25 (3 of 12 slots = 15 min, the s05 stay)
    P_h              forecast probability that hour h is a stay = 1 - F_h(0.25), F_h interpolated linearly between
                     the model's quantile levels (Chronos-2: 21 levels 0.01-0.99; TimesFM: 9 levels 0.1-0.9; beyond
                     the outer levels: 0 or 1)
    p_used (day)     max over hours 05-23 of P_h (the most likely stay hour; a lower bound of P(any stay))
    plan             heat if p_used >= 0.5 (main) / >= 0.3 (_t03, comfort-first), the same thresholds as s12
    arrival          first hour >= 05 with P_h >= 0.3 (an early, comfort-safe estimate). None -> empty; the simulation
                     then uses the P3 arrival, exactly as s09 does for missing arrivals
    no context       if a room has no known hour in the 8 weeks: no forecast; the day is planned 'heat' (p_used =
                     1, as P0) and counted in no_forecast_days
Scores (same days and same formulas as s12): the s06 scored test days, main (72 unflagged rooms) and flagged apart,
    with C2, P3 and the pre-registered LR_cal next to them; calibration (Brier, ECE, 10 bins); arrival MAE.
    CPU time per weekly batch is measured for every model (Pi estimate). NOTE: if the s10 LLM run is using the CPU at
    the same time, these times are inflated; the timing file records whether s10 was running (user to note).
Not here: the hourly simulation (saving %, comfort) of these plans -> s13b, with s12b's checked simulation code.

Inputs (read only): data/derived/occupancy_hourly.parquet, data/derived/sensor_map.csv,
    data/external/ut_calendar/ut_academic_calendar_2024_2026.csv, analysis/sim/out/s06_day_predictions.csv,
    analysis/sim/out/s12/s12_day_predictions.csv, analysis/sim/out/room_flags.csv, models/chronos-2*, models/timesfm-2.5*
Outputs (new, analysis/sim/out/s13/): s13_day_predictions.csv, s13_summary.csv, s13_calibration.csv, s13_timing.csv
"""
import argparse
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import torch

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
ROOT = Path(".")
OUT = Path("analysis/sim/out")
DIR = OUT / "s13"
CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
WEEKS = pd.date_range("2025-09-29", "2026-03-02", freq="W-MON")
SEASON = (pd.Timestamp("2025-10-01"), pd.Timestamp("2026-03-04"))
CONTEXT_H, HORIZON_H = 1344, 168
STAY_SHARE = 0.25
THRESHOLDS = {"": 0.5, "_t03": 0.3}
ARR_P = 0.3
VERSIONS = {  # name -> (family, model dir, closure covariate)
    "chronos2": ("chronos", "models/chronos-2", False),
    "chronos2_cal": ("chronos", "models/chronos-2", True),
    "chronos2s": ("chronos", "models/chronos-2-small", False),
    "chronos2s_cal": ("chronos", "models/chronos-2-small", True),
    "timesfm25": ("timesfm", "models/timesfm-2.5-200m-transformers", False),
}
ap = argparse.ArgumentParser()
ap.add_argument("--only", nargs="*", choices=list(VERSIONS), help="run only these versions (default: all)")
ap.add_argument("--weeks", type=int, default=None, help="smoke test: only the first N weeks")
ap.add_argument("--note", default="", help="free text stored with the timing (e.g. 's10 running')")
args = ap.parse_args()
RUN = args.only or list(VERSIONS)
WEEKS_RUN = WEEKS[: args.weeks] if args.weeks else WEEKS

# ---------------------------------------------------------------- hourly occupied share per room (regular local grid)
occ = duckdb.sql("""
    SELECT COALESCE(m.room_id, o.sensor) AS room_id, o.hour_local, max(o.occupied_share) AS share
    FROM 'data/derived/occupancy_hourly.parquet' o
    LEFT JOIN read_csv_auto('data/derived/sensor_map.csv') m USING (sensor)
    WHERE o.family IN ('Elsys', 'RN2483')
    GROUP BY ALL""").df()
grid = pd.date_range("2024-08-01 00:00", WEEKS[-1] + pd.Timedelta(hours=HORIZON_H - 1), freq="h")
gi = {t: i for i, t in enumerate(grid)}
occ = occ[occ.hour_local.isin(gi)]

s06 = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"],
                  usecols=["room_id", "local_date", "family", "used", "arrival", "closure_block", "p_used_roll",
                           "p_used_train", "P3_rolling_8wk_used", "P3_rolling_8wk_arr", "C2_closure_blocks_used",
                           "C2_closure_blocks_arr"])
s06 = s06[s06.local_date.between(*SEASON)].reset_index(drop=True)
lr = pd.read_csv(OUT / "s12" / "s12_day_predictions.csv", parse_dates=["local_date"],
                 usecols=["room_id", "local_date", "LR_cal_p_used", "LR_cal_used", "LR_cal_arr"])
s06 = s06.merge(lr, on=["room_id", "local_date"], how="left")
rooms = sorted(s06.room_id.unique())
ri = {r: i for i, r in enumerate(rooms)}
Y = np.full((len(rooms), len(grid)), np.nan, dtype=np.float32)
o = occ[occ.room_id.isin(ri)]
Y[o.room_id.map(ri).to_numpy(), o.hour_local.map(gi).to_numpy()] = o.share.to_numpy(np.float32)
print(f"hourly grid: {len(rooms)} rooms x {len(grid):,} local hours, known {np.isfinite(Y).mean():.1%}")

# closure block per local date (s06 definition, read from s06 is not enough: it has test days only) -> as in s06
cal = pd.read_csv(CAL, usecols=["date", "is_weekend", "university_closed"], parse_dates=["date"]).sort_values("date")
cal = cal.reset_index(drop=True)
block, wk = cal.university_closed.to_numpy(copy=True), cal.is_weekend.to_numpy()
changed = True
while changed:
    changed = False
    for i in range(len(cal)):
        if wk[i] and not block[i] and ((i > 0 and block[i - 1]) or (i + 1 < len(cal) and block[i + 1])):
            block[i] = True
            changed = True
blk = pd.Series(block, index=cal.date)
CLOSURE_H = grid.normalize().map(blk).fillna(False).astype(np.float32).to_numpy()
chk = s06[["local_date", "closure_block"]].drop_duplicates()
if (chk.local_date.map(blk).fillna(False).astype(bool) != chk.closure_block.astype(bool)).any():
    raise SystemExit("STOP: closure blocks here differ from s06's")


# ---------------------------------------------------------------- helpers
def prob_stay(qvals, qlevels):
    """qvals (..., n_q) quantile values per hour -> P(share >= STAY_SHARE), linear between levels, 0/1 beyond."""
    v = np.maximum.accumulate(np.asarray(qvals, dtype=float), axis=-1)        # enforce non-decreasing quantiles
    flat = v.reshape(-1, v.shape[-1])
    F = np.array([np.interp(STAY_SHARE, row, qlevels, left=0.0, right=1.0) for row in flat])
    return (1.0 - F).reshape(v.shape[:-1])


def timesfm_input(ctx):
    """TimesFM only: cut leading unknown hours, fill inner gaps linearly. None if no known hour."""
    known = np.isfinite(ctx)
    if not known.any():
        return None
    x = ctx[np.argmax(known):].astype(np.float64)
    idx = np.arange(len(x))
    k = np.isfinite(x)
    x[~k] = np.interp(idx[~k], idx[k], x[k])
    return torch.tensor(x, dtype=torch.float32)


def load(version):
    fam, path, _ = VERSIONS[version]
    if fam == "chronos":
        from chronos import Chronos2Pipeline
        pipe = Chronos2Pipeline.from_pretrained(str(ROOT / path), device_map="cpu")
        return pipe, np.array(pipe.quantiles, dtype=float)
    from transformers import TimesFm2_5ModelForPrediction
    m = TimesFm2_5ModelForPrediction.from_pretrained(str(ROOT / path)).eval()
    return m, np.array(m.config.quantiles, dtype=float)


def forecast_week(version, model, m):
    """Quantile forecasts (n_rooms x 168 x n_q) for the week starting at grid index m; NaN rows = no context."""
    fam, _, use_cal = VERSIONS[version]
    ctx = Y[:, m - CONTEXT_H:m]                       # strictly before Monday 00:00 (no look-ahead)
    has = np.isfinite(ctx).any(axis=1)
    out = None
    if fam == "chronos":
        idx = np.where(has)[0]
        if use_cal:
            inputs = [{"target": ctx[i], "past_covariates": {"closure": CLOSURE_H[m - CONTEXT_H:m]},
                       "future_covariates": {"closure": CLOSURE_H[m:m + HORIZON_H]}} for i in idx]
        else:
            inputs = [ctx[i] for i in idx]
        preds = model.predict(inputs, prediction_length=HORIZON_H, context_length=CONTEXT_H)
        q = np.stack([p[0].numpy().T for p in preds])                         # (n, 168, n_q)
        out = np.full((len(rooms), HORIZON_H, q.shape[-1]), np.nan)
        out[idx] = q
    else:
        tens = [timesfm_input(ctx[i]) for i in range(len(rooms))]
        idx = [i for i, t in enumerate(tens) if t is not None]
        with torch.no_grad():
            r1 = model(past_values=[tens[i] for i in idx], forecast_context_len=CONTEXT_H).full_predictions
            ext = [torch.cat([tens[i], r1[j, :, model.config.decode_index]])[-CONTEXT_H:] for j, i in enumerate(idx)]
            r2 = model(past_values=ext, forecast_context_len=CONTEXT_H).full_predictions
        full = torch.cat([r1, r2], dim=1)[:, :HORIZON_H, 1:].numpy()            # drop the mean column -> 9 quantiles
        out = np.full((len(rooms), HORIZON_H, full.shape[-1]), np.nan)
        out[idx] = full
    return np.clip(out, 0.0, 1.0)


# ---------------------------------------------------------------- run
DIR.mkdir(exist_ok=True)
rows, timing = [], []
for v in RUN:
    t_load = time.perf_counter()
    model, qlev = load(v)
    load_s = time.perf_counter() - t_load
    print(f"\n{v}: loaded in {load_s:.1f} s, {len(qlev)} quantile levels; torch threads {torch.get_num_threads()}",
          flush=True)
    for M in WEEKS_RUN:
        m = gi[M]
        t0 = time.perf_counter()
        q = forecast_week(v, model, m)
        wall = time.perf_counter() - t0
        n_fc = int(np.isfinite(q[:, 0, 0]).sum())
        timing.append({"version": v, "week_start": M.date(), "rooms_forecast": n_fc, "wall_s": round(wall, 3),
                       "s_per_room": round(wall / max(n_fc, 1), 4), "load_s": round(load_s, 1),
                       "torch_threads": torch.get_num_threads(), "note": args.note})
        P = prob_stay(q, qlev)                                                    # (rooms, 168)
        for d in range(7):
            day = M + pd.Timedelta(days=d)
            ph = P[:, 24 * d + 5:24 * d + 24]                                     # hours 05-23
            for r_i, room in enumerate(rooms):
                if not np.isfinite(q[r_i, 0, 0]):
                    rows.append({"version": v, "room_id": room, "local_date": day, "p_used": 1.0, "arr": np.nan,
                                 "no_forecast": True})
                    continue
                hit = np.where(ph[r_i] >= ARR_P)[0]
                rows.append({"version": v, "room_id": room, "local_date": day, "p_used": float(ph[r_i].max()),
                             "arr": float(5 + hit[0]) if len(hit) else np.nan, "no_forecast": False})
        print(f"  week {M.date()}: {n_fc} rooms forecast in {wall:.1f} s", flush=True)
    del model

F = pd.DataFrame(rows)
wide = F.pivot_table(index=["room_id", "local_date"], columns="version", values=["p_used", "arr", "no_forecast"],
                     aggfunc="first")
wide.columns = [f"{v}_{c}" for c, v in wide.columns]
out = s06.merge(wide.reset_index(), on=["room_id", "local_date"], how="left")
out = out[out.local_date.between(WEEKS_RUN[0], WEEKS_RUN[-1] + pd.Timedelta(days=6))].copy()
for v in RUN:
    if out[f"{v}_p_used"].isna().any():
        raise SystemExit(f"STOP: a scored day has no {v} plan")
    for suf, th in THRESHOLDS.items():
        out[f"{v}{suf}_used"] = out[f"{v}_p_used"] >= th
flags = pd.read_csv(OUT / "room_flags.csv")
out["group"] = np.where(out.room_id.isin(set(flags.loc[flags.flag_always_occupied, "room_id"])), "flagged", "main")
out.to_csv(DIR / "s13_day_predictions.csv", index=False)
pd.DataFrame(timing).to_csv(DIR / "s13_timing.csv", index=False)

# ---------------------------------------------------------------- scores (as s12)
out["p_P3"] = out.p_used_roll.fillna(out.p_used_train).fillna(1.0)
out["p_C2"] = out.p_P3.where(~out.closure_block.astype(bool), 0.0)
PLANS = {"P3_rolling_8wk": ("P3_rolling_8wk_used", "P3_rolling_8wk_arr"),
         "C2_rule": ("C2_closure_blocks_used", "C2_closure_blocks_arr"), "LR_cal": ("LR_cal_used", "LR_cal_arr")}
for v in RUN:
    for suf in THRESHOLDS:
        PLANS[f"{v}{suf}"] = (f"{v}{suf}_used", f"{v}_arr")


def day_scores(g, used_col, arr_col):
    pu, au = g[used_col].astype(bool), g.used.astype(bool)
    arr_plan = g[arr_col].fillna(g.P3_rolling_8wk_arr)               # missing arrival -> P3 arrival, as s09
    both = pu & au & g.arrival.notna() & arr_plan.notna()
    err = arr_plan[both] - g.arrival[both]
    return {"days": len(g), "correct_pct": 100 * (pu == au).mean(),
            "occupied_on_setback_days": int((~pu & au).sum()), "heated_unused_days": int((pu & ~au).sum()),
            "recall_unused": (~pu & ~au).sum() / max((~au).sum(), 1),
            "arrival_mae_h": err.abs().mean(), "late_gt_0_5h_share": (err > 0.5).mean(),
            "early_median_h": (-err[err < 0]).median()}


summ, cal_rows = [], []
for grp in ["main", "flagged"]:
    g = out[out.group == grp]
    for name, (uc, ac) in PLANS.items():
        summ.append({"group": grp, "planner": name, **day_scores(g, uc, ac)})
    y = g.used.astype(float).to_numpy()
    for name, pc in [(v, f"{v}_p_used") for v in RUN] + [("P3_rolling_8wk", "p_P3"), ("C2_rule", "p_C2"),
                                                          ("LR_cal", "LR_cal_p_used")]:
        p = g[pc].to_numpy(float)
        bins = np.clip((p * 10).astype(int), 0, 9)
        ece = 0.0
        for b in range(10):
            sel = bins == b
            if sel.any():
                cal_rows.append({"group": grp, "planner": name, "bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}",
                                 "days": int(sel.sum()), "mean_p": p[sel].mean(), "observed_used": y[sel].mean()})
                ece += sel.mean() * abs(p[sel].mean() - y[sel].mean())
        summ.append({"group": grp, "planner": f"{name} (probability)", "brier": float(np.mean((p - y) ** 2)),
                     "ece": ece})
S = pd.DataFrame(summ)
S.round(4).to_csv(DIR / "s13_summary.csv", index=False)
pd.DataFrame(cal_rows).round(4).to_csv(DIR / "s13_calibration.csv", index=False)

print("\n=== day scores, main = 72 unflagged rooms (missing arrival -> P3 arrival, as in the simulation) ===")
print(S[(S.group == "main") & S.days.notna()].drop(columns=["brier", "ece"]).round(3).to_string(index=False))
print("\n=== probability quality, main rooms (Brier, ECE: lower is better) ===")
print(S[(S.group == "main") & S.brier.notna()][["planner", "brier", "ece"]].round(3).to_string(index=False))
print("\n=== flagged rooms ===")
print(S[(S.group == "flagged") & S.days.notna()][["planner", "correct_pct", "occupied_on_setback_days"]]
      .round(3).to_string(index=False))
nf = {v: int(out[f"{v}_no_forecast"].astype(bool).sum()) for v in RUN}
print(f"\nscored days without a forecast (no known hour in the 8 weeks; planned heat): {nf}")
T = pd.DataFrame(timing)
print("\n=== CPU time per weekly batch (laptop) ===")
print(T.groupby("version").agg(weeks=("wall_s", "size"), mean_s=("wall_s", "mean"), max_s=("wall_s", "max"),
                               s_per_room=("s_per_room", "mean"), load_s=("load_s", "first")).round(3).to_string())
print(f"\nwritten: {DIR}/s13_day_predictions.csv, s13_summary.csv, s13_calibration.csv, s13_timing.csv")

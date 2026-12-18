"""Step s13 v2 (2026-11-24): time-series planners with (1) the full-year look-back and (2) a calibration fitted on past
weeks only. Same models as s13 v1, still zero-shot (the forecasting models are not fitted to our data).

Why (from the s13 v1 results, README 's13 results')
    v1 gave the models only 8 weeks (1,344 h), so in early October they saw the empty summer and set rooms back when
    teaching restarted, like every 8-week planner. v1's day probability (the highest single-hour P(stay)) is too low
    by construction (days given 0.35 were used 62 % of the time).
Changes against v1 (fixed in advance, before any v2 result; nothing else changes)
    1. CONTEXT_H = 8,192 h (about 49 weeks), the Chronos-2 maximum (TimesFM gets the same, its limit is 16,384), so a
       forecast in early October also sees last year's October. Before the data starts (2024-08-01) the context is
       unknown (NaN): Chronos masks it, TimesFM cuts it off (as in v1). Same full-year history as option A.
    2. Calibration (Platt scaling): P(day used) = sigmoid(a + b * logit(p_raw)), p_raw = v1's day probability (clipped
       to 0.001..0.999). a, b are refitted for every planning Monday M and every version on the known room-days of the
       weeks forecast BEFORE M (all rooms pooled, no room flag used, no calendar). Fit: the s12 L2 logistic fit
       (lambda = 1). To have past weeks for the first test Monday, the models also forecast the 17 Mondays
       2025-06-02 .. 2025-09-22 (calibration warm-up only, never scored). The heat thresholds stay 0.5 and 0.3 (_t03),
       now applied to the calibrated probability.
    Unchanged: target (hourly occupied share, unknown = NaN), stay = share >= 0.25, P_h from the quantiles, p_raw =
    max P_h over 05-23 h, arrival = first hour >= 05 with P_h >= 0.3 (raw hourly P; the day calibration does not touch
    it), the closure covariate of the _cal versions, the scores and the scored days.
Hybrid (option 5 of the improvement list; defined now, before v2 results, so not tuned on them)
    C2+<version>_arr   heat / setback exactly as C2_rule; arrival hour from the time-series version (no hour -> P3
                       arrival, as s09). At day level only the arrival scores differ from C2; its effect on late
                       warm-up hours needs the hourly simulation (s13b).
TimesFM drop rule (fixed now, the user asked to drop TimesFM if it cannot be improved)
    timesfm25 is kept for later steps only if BOTH: (a) its v2 calibrated Brier (main rooms) is lower than its v1 Brier
    (0.130), and (b) it is not worse than chronos2s v2 (the same information: history only; 7-10x faster).
    Otherwise it is dropped. The script prints the verdict.
Truth for the calibration: room-day 'used' from s05d with the s06 / s12 room rules (known days only, nothing filled).

Inputs (read only): as s13 v1, plus analysis/sim/out/s05d_room_day_history.csv and out/s13/s13_day_predictions.csv
Outputs (new, analysis/sim/out/s13v2/): s13v2_day_predictions.csv, s13v2_summary.csv, s13v2_calibration.csv,
    s13v2_platt.csv (a, b and training size per version and Monday), s13v2_timing.csv
Options: --only <versions>, --test-weeks N (smoke test: warm-up + first N test weeks), --note "<text>"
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
DIR = OUT / "s13v2"
CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
TEST_WEEKS = pd.date_range("2025-09-29", "2026-03-02", freq="W-MON")
WARM_WEEKS = pd.date_range("2025-06-02", "2025-09-22", freq="W-MON")
SEASON = (pd.Timestamp("2025-10-01"), pd.Timestamp("2026-03-04"))
CONTEXT_H, HORIZON_H = 8192, 168
GRID_START = pd.Timestamp("2024-06-01")          # >= 8,192 h before the first warm-up Monday; no data before 2024-08-01
STAY_SHARE = 0.25
THRESHOLDS = {"": 0.5, "_t03": 0.3}
ARR_P = 0.3
CLIP = 1e-3
LAMBDA = 1.0
VERSIONS = {  # name -> (family, model dir, closure covariate)
    "chronos2": ("chronos", "models/chronos-2", False),
    "chronos2_cal": ("chronos", "models/chronos-2", True),
    "chronos2s": ("chronos", "models/chronos-2-small", False),
    "chronos2s_cal": ("chronos", "models/chronos-2-small", True),
    "timesfm25": ("timesfm", "models/timesfm-2.5-200m-transformers", False),
}
ap = argparse.ArgumentParser()
ap.add_argument("--only", nargs="*", choices=list(VERSIONS), help="run only these versions (default: all)")
ap.add_argument("--test-weeks", type=int, default=None, help="smoke test: warm-up + only the first N test weeks")
ap.add_argument("--note", default="", help="free text stored with the timing (e.g. 's10 running')")
args = ap.parse_args()
RUN = args.only or list(VERSIONS)
TEST_RUN = TEST_WEEKS[: args.test_weeks] if args.test_weeks else TEST_WEEKS
ALL_WEEKS = WARM_WEEKS.append(TEST_RUN)

# ---------------------------------------------------------------- hourly occupied share per room (as v1, longer grid)
occ = duckdb.sql("""
    SELECT COALESCE(m.room_id, o.sensor) AS room_id, o.hour_local, max(o.occupied_share) AS share
    FROM 'data/derived/occupancy_hourly.parquet' o
    LEFT JOIN read_csv_auto('data/derived/sensor_map.csv') m USING (sensor)
    WHERE o.family IN ('Elsys', 'RN2483')
    GROUP BY ALL""").df()
grid = pd.date_range(GRID_START, TEST_WEEKS[-1] + pd.Timedelta(hours=HORIZON_H - 1), freq="h")
gi = {t: i for i, t in enumerate(grid)}
occ = occ[occ.hour_local.isin(gi)]
if gi[WARM_WEEKS[0]] < CONTEXT_H:
    raise SystemExit("STOP: the grid does not reach 8,192 h before the first warm-up Monday")

s06 = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"],
                  usecols=["room_id", "local_date", "family", "used", "arrival", "closure_block", "p_used_roll",
                           "p_used_train", "P3_rolling_8wk_used", "P3_rolling_8wk_arr", "C2_closure_blocks_used",
                           "C2_closure_blocks_arr"])
s06 = s06[s06.local_date.between(*SEASON)].reset_index(drop=True)
lr = pd.read_csv(OUT / "s12" / "s12_day_predictions.csv", parse_dates=["local_date"],
                 usecols=["room_id", "local_date", "LR_cal_p_used", "LR_cal_used", "LR_cal_arr"])
s06 = s06.merge(lr, on=["room_id", "local_date"], how="left")
v1 = pd.read_csv(OUT / "s13" / "s13_day_predictions.csv", parse_dates=["local_date"])
v1 = v1[["room_id", "local_date"] + [c for c in v1.columns if c.endswith("_p_used") and not c.startswith("LR")]]
v1 = v1.rename(columns={c: "v1_" + c for c in v1.columns if c.endswith("_p_used")})
s06 = s06.merge(v1, on=["room_id", "local_date"], how="left")
rooms = sorted(s06.room_id.unique())
ri = {r: i for i, r in enumerate(rooms)}
Y = np.full((len(rooms), len(grid)), np.nan, dtype=np.float32)
o = occ[occ.room_id.isin(ri)]
Y[o.room_id.map(ri).to_numpy(), o.hour_local.map(gi).to_numpy()] = o.share.to_numpy(np.float32)
print(f"hourly grid: {len(rooms)} rooms x {len(grid):,} local hours from {grid[0].date()}, "
      f"known {np.isfinite(Y).mean():.1%}")

# closure block per local date (s06 definition), checked against s06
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

# truth for the calibration: room-day used from s05d, same room rules as s06 / s12 (known days only)
d = pd.read_csv(OUT / "s05d_room_day_history.csv", parse_dates=["local_date"],
                usecols=["sensor", "local_date", "first_arrival_15min", "known_slots_after_5"])
d = d.merge(pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"]), on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0
d["has_stay"] = d.first_arrival_15min.notna()
truth = d.groupby(["room_id", "local_date"]).agg(known=("known", "any"), used=("has_stay", "any")).reset_index()
truth = truth[truth.known][["room_id", "local_date", "used"]]
tchk = s06[["room_id", "local_date", "used"]].merge(truth, on=["room_id", "local_date"], how="inner",
                                                     suffixes=("", "_t"))
if (tchk.used.astype(bool) != tchk.used_t.astype(bool)).any() or len(tchk) != s06.used.notna().sum():
    raise SystemExit("STOP: the calibration truth from s05d differs from s06's truth on the scored days")


# ---------------------------------------------------------------- helpers (as v1)
def prob_stay(qvals, qlevels):
    """qvals (..., n_q) quantile values per hour -> P(share >= STAY_SHARE), linear between levels, 0/1 beyond."""
    v = np.maximum.accumulate(np.asarray(qvals, dtype=float), axis=-1)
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
    if fam == "chronos":
        idx = np.where(has)[0]
        if use_cal:
            inputs = [{"target": ctx[i], "past_covariates": {"closure": CLOSURE_H[m - CONTEXT_H:m]},
                       "future_covariates": {"closure": CLOSURE_H[m:m + HORIZON_H]}} for i in idx]
        else:
            inputs = [ctx[i] for i in idx]
        preds = model.predict(inputs, prediction_length=HORIZON_H, context_length=CONTEXT_H)
        q = np.stack([p[0].numpy().T for p in preds])
        out = np.full((len(rooms), HORIZON_H, q.shape[-1]), np.nan)
        out[idx] = q
    else:
        tens = [timesfm_input(ctx[i]) for i in range(len(rooms))]
        idx = [i for i, t in enumerate(tens) if t is not None]
        with torch.no_grad():
            r1 = model(past_values=[tens[i] for i in idx], forecast_context_len=CONTEXT_H).full_predictions
            ext = [torch.cat([tens[i], r1[j, :, model.config.decode_index]])[-CONTEXT_H:] for j, i in enumerate(idx)]
            r2 = model(past_values=ext, forecast_context_len=CONTEXT_H).full_predictions
        full = torch.cat([r1, r2], dim=1)[:, :HORIZON_H, 1:].numpy()
        out = np.full((len(rooms), HORIZON_H, full.shape[-1]), np.nan)
        out[idx] = full
    return np.clip(out, 0.0, 1.0)


def fit_logistic(X, y, lam=LAMBDA, iters=50):
    """L2 logistic regression by Newton / IRLS; X standardised here, intercept unpenalised (copied from s12)."""
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    w = np.zeros(Z.shape[1])
    pen = np.full(Z.shape[1], lam)
    pen[0] = 0.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Z @ w))
        g = Z.T @ (p - y) + pen * w
        H = (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(pen)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w, mu, sd


def logit(p):
    p = np.clip(p, CLIP, 1 - CLIP)
    return np.log(p / (1 - p))


# ---------------------------------------------------------------- forecasts: warm-up + test Mondays
DIR.mkdir(exist_ok=True)
rows, timing = [], []
for v in RUN:
    # cache (added 2026-11-24 20:15): a version whose forecasts for ALL these Mondays are saved is not re-run
    fc_path, tm_path = DIR / f"forecast_{v}.csv", DIR / f"timing_{v}.csv"
    if fc_path.exists() and tm_path.exists():
        cached = pd.read_csv(fc_path, parse_dates=["week_start", "local_date"])
        if set(ALL_WEEKS) <= set(cached.week_start):
            cached = cached[cached.week_start.isin(ALL_WEEKS)]
            rows += cached.to_dict("records")
            timing += pd.read_csv(tm_path).to_dict("records")
            print(f"\n{v}: forecasts loaded from {fc_path} (not re-run)", flush=True)
            continue
    n_rows, n_tim = len(rows), len(timing)
    t_load = time.perf_counter()
    model, qlev = load(v)
    load_s = time.perf_counter() - t_load
    print(f"\n{v}: loaded in {load_s:.1f} s, {len(qlev)} quantile levels; torch threads {torch.get_num_threads()}",
          flush=True)
    for M in ALL_WEEKS:
        m = gi[M]
        t0 = time.perf_counter()
        q = forecast_week(v, model, m)
        wall = time.perf_counter() - t0
        n_fc = int(np.isfinite(q[:, 0, 0]).sum())
        timing.append({"version": v, "week_start": M.date(), "warm_up": M in WARM_WEEKS, "rooms_forecast": n_fc,
                       "wall_s": round(wall, 3), "s_per_room": round(wall / max(n_fc, 1), 4),
                       "load_s": round(load_s, 1), "context_h": CONTEXT_H, "torch_threads": torch.get_num_threads(),
                       "note": args.note})
        P = prob_stay(q, qlev)
        for dd in range(7):
            day = M + pd.Timedelta(days=dd)
            ph = P[:, 24 * dd + 5:24 * dd + 24]
            for r_i, room in enumerate(rooms):
                if not np.isfinite(q[r_i, 0, 0]):
                    rows.append({"version": v, "week_start": M, "room_id": room, "local_date": day, "p_raw": np.nan,
                                 "arr": np.nan, "no_forecast": True})
                    continue
                hit = np.where(ph[r_i] >= ARR_P)[0]
                rows.append({"version": v, "week_start": M, "room_id": room, "local_date": day,
                             "p_raw": float(ph[r_i].max()), "arr": float(5 + hit[0]) if len(hit) else np.nan,
                             "no_forecast": False})
        print(f"  {'warm-up' if M in WARM_WEEKS else 'test   '} {M.date()}: {n_fc} rooms in {wall:.1f} s", flush=True)
    del model
    pd.DataFrame(rows[n_rows:]).to_csv(fc_path, index=False)          # raw forecasts only, no calibration
    pd.DataFrame(timing[n_tim:]).to_csv(tm_path, index=False)
F = pd.DataFrame(rows).merge(truth, on=["room_id", "local_date"], how="left")
pd.DataFrame(timing).to_csv(DIR / "s13v2_timing.csv", index=False)

# ---------------------------------------------------------------- calibration: Platt, refitted per Monday on past weeks
F["p_cal"] = np.nan
platt = []
for v in RUN:
    fv = F[F.version == v]
    for M in TEST_RUN:
        train = fv[(fv.week_start < M) & fv.used.notna() & fv.p_raw.notna()]
        if (train.local_date >= M).any():
            raise SystemExit("STOP: calibration rows on or after the Monday (look-ahead)")
        w, mu, sd = fit_logistic(logit(train.p_raw.to_numpy())[:, None], train.used.astype(float).to_numpy())
        sel = (F.version == v) & (F.week_start == M) & F.p_raw.notna()
        z = (logit(F.loc[sel, "p_raw"].to_numpy()) - mu[0]) / sd[0]
        F.loc[sel, "p_cal"] = 1 / (1 + np.exp(-(w[0] + w[1] * z)))
        b = w[1] / sd[0]                                   # back to the logit(p_raw) scale
        platt.append({"version": v, "week_start": M.date(), "train_room_days": len(train),
                      "train_used_share": train.used.mean(), "a": w[0] - b * mu[0], "b": b})
pd.DataFrame(platt).round(4).to_csv(DIR / "s13v2_platt.csv", index=False)
F.loc[F.no_forecast, "p_cal"] = 1.0                       # no forecast -> heat (as v1)

T = F[F.week_start.isin(TEST_RUN)]
wide = T.pivot_table(index=["room_id", "local_date"], columns="version",
                     values=["p_raw", "p_cal", "arr", "no_forecast"], aggfunc="first", dropna=False)
wide.columns = [f"{v}_{c}" for c, v in wide.columns]
out = s06.merge(wide.reset_index(), on=["room_id", "local_date"], how="left")
out = out[out.local_date.between(TEST_RUN[0], TEST_RUN[-1] + pd.Timedelta(days=6))].copy()
for v in RUN:
    if out[f"{v}_p_cal"].isna().any():
        raise SystemExit(f"STOP: a scored day has no {v} plan")
    for suf, th in THRESHOLDS.items():
        out[f"{v}{suf}_used"] = out[f"{v}_p_cal"] >= th
flags = pd.read_csv(OUT / "room_flags.csv")
out["group"] = np.where(out.room_id.isin(set(flags.loc[flags.flag_always_occupied, "room_id"])), "flagged", "main")
out.to_csv(DIR / "s13v2_day_predictions.csv", index=False)

# ---------------------------------------------------------------- scores (as v1) + hybrid
out["p_P3"] = out.p_used_roll.fillna(out.p_used_train).fillna(1.0)
out["p_C2"] = out.p_P3.where(~out.closure_block.astype(bool), 0.0)
PLANS = {"P3_rolling_8wk": ("P3_rolling_8wk_used", "P3_rolling_8wk_arr"),
         "C2_rule": ("C2_closure_blocks_used", "C2_closure_blocks_arr"), "LR_cal": ("LR_cal_used", "LR_cal_arr")}
for v in RUN:
    for suf in THRESHOLDS:
        PLANS[f"{v}{suf}"] = (f"{v}{suf}_used", f"{v}_arr")
for v in RUN:
    PLANS[f"C2+{v}_arr"] = ("C2_closure_blocks_used", f"{v}_arr")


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
probs = [(f"{v} (v2 calibrated)", f"{v}_p_cal") for v in RUN] + [(f"{v} (v2 raw)", f"{v}_p_raw") for v in RUN]
probs += [(f"{v} (v1)", f"v1_{v}_p_used") for v in RUN if f"v1_{v}_p_used" in out]
probs += [("P3_rolling_8wk", "p_P3"), ("C2_rule", "p_C2"), ("LR_cal", "LR_cal_p_used")]
for grp in ["main", "flagged"]:
    g = out[out.group == grp]
    for name, (uc, ac) in PLANS.items():
        summ.append({"group": grp, "planner": name, **day_scores(g, uc, ac)})
    y = g.used.astype(float).to_numpy()
    for name, pc in probs:
        p = g[pc].to_numpy(float)
        if np.isnan(p).any():
            continue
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
S.round(4).to_csv(DIR / "s13v2_summary.csv", index=False)
pd.DataFrame(cal_rows).round(4).to_csv(DIR / "s13v2_calibration.csv", index=False)

print("\n=== day scores, main = 72 unflagged rooms (missing arrival -> P3 arrival, as in the simulation) ===")
print(S[(S.group == "main") & S.days.notna()].drop(columns=["brier", "ece"]).round(3).to_string(index=False))
print("\n=== probability quality, main rooms (Brier, ECE: lower is better) ===")
print(S[(S.group == "main") & S.brier.notna()][["planner", "brier", "ece"]].round(3).to_string(index=False))
print("\n=== flagged rooms ===")
print(S[(S.group == "flagged") & S.days.notna()][["planner", "correct_pct", "occupied_on_setback_days"]]
      .round(3).to_string(index=False))
nf = {v: int(out[f"{v}_no_forecast"].astype(bool).sum()) for v in RUN}
print(f"\nscored days without a forecast (planned heat): {nf}")
Tm = pd.DataFrame(timing)
print("\n=== CPU time per weekly batch (laptop, context 8,192 h) ===")
print(Tm.groupby("version").agg(weeks=("wall_s", "size"), mean_s=("wall_s", "mean"), max_s=("wall_s", "max"),
                                s_per_room=("s_per_room", "mean"), load_s=("load_s", "first")).round(3).to_string())

# TimesFM drop rule (fixed in advance)
if "timesfm25" in RUN and "chronos2s" in RUN and not args.test_weeks:
    br = S[(S.group == "main") & S.brier.notna()].set_index("planner").brier
    tf2, tf1, cs2 = (br["timesfm25 (v2 calibrated) (probability)"], br.get("timesfm25 (v1) (probability)", np.nan),
                     br["chronos2s (v2 calibrated) (probability)"])
    keep = (tf2 < tf1) and (tf2 <= cs2)
    print(f"\nTimesFM drop rule: v2 Brier {tf2:.4f} vs v1 {tf1:.4f} (must be lower) and vs chronos2s v2 {cs2:.4f} "
          f"(must not be higher) -> {'KEEP' if keep else 'DROP'} timesfm25")
print(f"\nwritten: {DIR}/s13v2_day_predictions.csv, s13v2_summary.csv, s13v2_calibration.csv, s13v2_platt.csv, "
      "s13v2_timing.csv")

"""Step s12 (2026-11-24, workflow step 1): a cheap learned weekly planner, logistic regression (numpy only).

Why
---
The LLM planner must beat a strong NON-LLM method, and the controller needs an honest, measured confidence per
day. Logistic regression gives a probability of use per room-day that can be checked (calibration) and is small
enough for a Thingy:53 or a Pi (10 weights). Same weekly plan shape as every other planner: per day heat or
setback, plus an arrival hour.

Two versions (fixed in advance)
-------------------------------
    LR_hist   history only, no calendar at all (comparable to P3_rolling_8wk)
    LR_cal    + confirmed UT calendar, the same information C2 gets: closure_block of the planned day as a
              feature, and past UNIVERSITY CLOSED days left out of the history features (as in the LLM prompt, P7)
    Training uses ALL months, holidays and summer included (full-year history, option A; confirmed by the user).
    No holiday / period features (decided 2026-11-24): calendar knowledge beyond the confirmed closure blocks stays
    reserved for the LLM, which reads it as context and is not fitted to our data. A fitted model would learn the
    weights of only one or two holidays of each kind (overfit), and a feature designed after seeing the test result
    (the early-October misses) would fit the method to the test season. A drafted LR_holiday version was removed.

Features for room r, planned day t in the week starting Monday M (only days BEFORE M are read)
---------------------------------------------------------------------------------------------
    share8, n8      share of used days among the known same-weekday days t-7, t-14, ..., t-56, and n8 = how many
                    of those 8 were known (/8). share8 = 0 when n8 = 0 (n8 tells the model it is empty)
    share4, n4      the same for t-7 .. t-28
    lag7, miss7     used on t-7 (0/1) and 1 if t-7 is unknown (then lag7 = 0)
    prev_share, prev_n   share of used days among the known days of the previous week M-7 .. M-1, and their count /7
    weekend         t is Saturday or Sunday
    closure_block   (LR_cal only) t is in a confirmed closure block (s06 definition)
    No look-ahead by construction: t-7k <= M-1 for every k >= 1 and every t in M .. M+6, and prev week ends at M-1.
    Unknown days are NOT filled: they only lower n8 / n4 or set miss7.

Training (re-fitted for every test week)
----------------------------------------
    rows   every known room-day t < M (all rooms, all months from the start of the data: full-year history, option
           A), each with features computed for ITS own week. So the model for week M has only seen the past.
    fit    L2-regularised logistic regression (lambda = 1 on standardised features, intercept not penalised),
           Newton / IRLS, numpy only. Coefficients per week are written out.
Decision (thresholds fixed in advance, no tuning on test data)
    heat if p_used >= 0.5 (main), variant: heat if p_used >= 0.3 (set back only when fairly sure, comfort-first)
POST-HOC variant, added after the first test results (user decision 2026-11-24), labelled in every output:
    LR_cal_closure_posthoc   LR_cal's decision on normal days, and C2's unchanged closure rule (set back on every
                             confirmed closure-block day; probability set to 0 there). Reason: LR_cal kept heating
                             61 % of closure-block days (its closure weight is learned from very few closures).
Arrival (heating target, decimal hour; same as s06's P3: an early = comfort-safe quantile)
    20th percentile of the 15-min arrivals on the used same-weekday days among t-7 .. t-56 (at least 3);
    else the room's used days in the 8 weeks before M (at least 3); else all its used days before M;
    else the fleet's same-weekday p20 before M. (LR_cal leaves past closed days out, as in its features.)
    The source is written per row (arr_source) so fallbacks can be filtered.

Scores (test heating season, the s06 scored room-days: known days 2025-10-01 .. 2026-03-04)
--------------------------------------------------------------------------------------
    per version x threshold, main (unflagged) and flagged rooms apart, with P3 and C2 on the SAME days:
      correct %, occupied-on-setback days (comfort risk), heated-unused days (missed saving), recall of unused days,
      arrival MAE h and share > 0.5 h late (on days predicted and actually used)
    calibration: Brier score (LR vs P3's rolling share, C2 = P3 share set to 0 on closure-block days),
      10 reliability bins (mean predicted p vs observed share used), expected calibration error (ECE)
No simulation here: the hourly saving / comfort of these plans is the next step (s09 plant + safeguard).

Inputs (read only): analysis/sim/out/s05d_room_day_history.csv, data/derived/sensor_map.csv,
    data/external/ut_calendar/ut_academic_calendar_2024_2026.csv, analysis/sim/out/s06_day_predictions.csv,
    analysis/sim/out/room_flags.csv
Outputs (new, analysis/sim/out/s12/): s12_day_predictions.csv, s12_coefficients.csv, s12_calibration.csv,
    s12_summary.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "s12"
CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
WEEKS = pd.date_range("2025-09-29", "2026-03-02", freq="W-MON")          # the same 23 test weeks as s10
SEASON = (pd.Timestamp("2025-10-01"), pd.Timestamp("2026-03-04"))
THRESHOLDS = {"": 0.5, "_t03": 0.3}                                     # column suffix -> heat if p >= threshold
LAMBDA = 1.0
ARR_Q, ARR_MIN = 0.2, 3
FEATS = {"LR_hist": ["share8", "n8", "share4", "n4", "lag7", "miss7", "prev_share", "prev_n", "weekend"]}
FEATS["LR_cal"] = FEATS["LR_hist"] + ["closure_block"]

# ---------------------------------------------------------------- room-day history (same room rules as s06)
d = pd.read_csv(OUT / "s05d_room_day_history.csv", parse_dates=["local_date"],
                usecols=["sensor", "local_date", "first_arrival_15min", "known_slots_after_5"])
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(smap, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0
d["has_stay"] = d.first_arrival_15min.notna()
rd = d.groupby(["room_id", "local_date"]).agg(known=("known", "any"), used=("has_stay", "any"),
                                              arrival=("first_arrival_15min", "min")).reset_index()
rd["used"] = rd.used.astype(float).where(rd.known)                     # 1 / 0 / NaN = unknown (not filled)
rd["arrival"] = rd.arrival.where(rd.used == 1)

# calendar: closure block exactly as in s06 (closed days + directly adjacent weekend pairs, chained)
cal = pd.read_csv(CAL, usecols=["date", "is_weekend", "university_closed"], parse_dates=["date"])
cal = cal.sort_values("date").reset_index(drop=True)
block, wk = cal.university_closed.to_numpy(copy=True), cal.is_weekend.to_numpy()
changed = True
while changed:
    changed = False
    for i in range(len(cal)):
        if wk[i] and not block[i] and ((i > 0 and block[i - 1]) or (i + 1 < len(cal) and block[i + 1])):
            block[i] = True
            changed = True
cal["closure_block"] = block

# full grid room x date (unknown days stay NaN), so day offsets are plain array shifts
rooms = sorted(rd.room_id.unique())
dates = pd.date_range(rd.local_date.min(), WEEKS[-1] + pd.Timedelta(days=6))
R, D = len(rooms), len(dates)
ri = {r: i for i, r in enumerate(rooms)}
di = {t: i for i, t in enumerate(dates)}
USED = np.full((R, D), np.nan)
ARR = np.full((R, D), np.nan)
USED[rd.room_id.map(ri), rd.local_date.map(di)] = rd.used
ARR[rd.room_id.map(ri), rd.local_date.map(di)] = rd.arrival
cal_idx = cal.set_index("date").reindex(dates)
CLOSED = cal_idx.university_closed.fillna(False).astype(bool).to_numpy()     # outside the calendar: not closed
BLOCK = cal_idx.closure_block.fillna(False).astype(bool).to_numpy()
WEEKEND = dates.day_of_week.to_numpy() >= 5
print(f"history grid: {R} rooms x {D} days ({dates[0].date()} .. {dates[-1].date()}), "
      f"known room-days {int(np.isfinite(USED).sum()):,}")


def shifted(a, k):
    """a[:, t - k] for every t (NaN where t - k is before the grid)."""
    out = np.full_like(a, np.nan)
    out[:, k:] = a[:, :-k]
    return out


def features(exclude_closed):
    """Feature arrays (R x D) for every room-day, each from days before that day's own Monday."""
    u = USED.copy()
    if exclude_closed:
        u[:, CLOSED] = np.nan                       # past closed days are left out of the history (LR_cal)
    lags = np.stack([shifted(u, 7 * k) for k in range(1, 9)])           # 8 x R x D, all before Monday(t)
    known = np.isfinite(lags)
    f = {}
    for name, n in [("8", 8), ("4", 4)]:
        kn = known[:n].sum(0)
        f[f"share{name}"] = np.where(kn > 0, np.nansum(lags[:n], 0) / np.maximum(kn, 1), 0.0)
        f[f"n{name}"] = kn / n
    f["lag7"] = np.nan_to_num(lags[0], nan=0.0)
    f["miss7"] = (~known[0]).astype(float)
    # previous week M-7 .. M-1: depends on the Monday only; t is day j of its week (j = 0 Monday)
    wd = dates.day_of_week.to_numpy()
    prev_s, prev_n = np.zeros((R, D)), np.zeros((R, D))
    for j in range(7):
        cols = np.where(wd == j)[0]
        # days M-7 .. M-1 = t - j - 7 .. t - j - 1
        win = np.stack([shifted(u, j + 1 + m) for m in range(7)])[:, :, cols]
        kn = np.isfinite(win).sum(0)
        prev_s[:, cols] = np.where(kn > 0, np.nansum(win, 0) / np.maximum(kn, 1), 0.0)
        prev_n[:, cols] = kn / 7
    f["prev_share"], f["prev_n"] = prev_s, prev_n
    f["weekend"] = np.broadcast_to(WEEKEND.astype(float), (R, D)).copy()
    f["closure_block"] = np.broadcast_to(BLOCK.astype(float), (R, D)).copy()
    return f


def p20(values):
    v = values[np.isfinite(values)]
    return np.quantile(v, ARR_Q) if len(v) >= ARR_MIN else np.nan


def arrival_plan(room, t, monday, exclude_closed):
    """Planned arrival (decimal hour) and its source, from days before the Monday only."""
    i, j = ri[room], di[t]
    a = ARR[i].copy()
    if exclude_closed:
        a[CLOSED] = np.nan
    same = [a[j - 7 * k] for k in range(1, 9) if j - 7 * k >= 0]
    v = p20(np.array(same))
    if np.isfinite(v):
        return v, "same_weekday_8wk"
    m = di[monday]
    v = p20(a[max(0, m - 56):m])
    if np.isfinite(v):
        return v, "room_8wk"
    v = p20(a[:m])
    if np.isfinite(v):
        return v, "room_all_before"
    fleet = ARR[:, :m][:, dates[:m].day_of_week == t.day_of_week]
    return p20(fleet.ravel()), "fleet_same_weekday"


def fit_logistic(X, y, lam=LAMBDA, iters=50):
    """L2 logistic regression by Newton / IRLS; X standardised here, intercept unpenalised."""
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


def predict(w, mu, sd, X):
    return 1 / (1 + np.exp(-(w[0] + ((X - mu) / sd) @ w[1:])))


# ---------------------------------------------------------------- scored days = the s06 scored test days
s06 = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"],
                  usecols=["room_id", "local_date", "family", "known", "used", "arrival", "closure_block",
                           "p_used_roll", "p_used_train", "P3_rolling_8wk_used", "P3_rolling_8wk_arr",
                           "C2_closure_blocks_used", "C2_closure_blocks_arr"])
s06 = s06[s06.local_date.between(*SEASON)].reset_index(drop=True)
flags = pd.read_csv(OUT / "room_flags.csv")
FLAGGED = set(flags.loc[flags.flag_always_occupied, "room_id"])
s06["group"] = np.where(s06.room_id.isin(FLAGGED), "flagged", "main")
# CHECK: the truth in s05d (via this script's room rules) equals s06's truth on every scored day
chk = s06[["room_id", "local_date", "used"]].merge(rd[["room_id", "local_date", "used"]], on=["room_id", "local_date"],
                                                   how="left", suffixes=("", "_hist"))
n_bad = int((chk.used != chk.used_hist).sum())
print(f"CHECK truth: {len(s06):,} scored s06 days, differences vs this script's history = {n_bad}")
if n_bad:
    raise SystemExit("STOP: the history used here does not reproduce s06's truth")

# ---------------------------------------------------------------- weekly fit + plan
rows, coefs = [], []
for version, cols in FEATS.items():
    excl = version == "LR_cal"                      # LR_cal leaves past closed days out of the history
    F = features(exclude_closed=excl)
    Xall = np.stack([F[c] for c in cols], axis=-1)                     # R x D x n_features
    for M in WEEKS:
        m = di[M]
        # training rows: known room-days strictly before Monday M (their features use days before THEIR Monday)
        tr_mask = np.isfinite(USED[:, :m])
        X = Xall[:, :m][tr_mask]
        y = USED[:, :m][tr_mask]
        w, mu, sd = fit_logistic(X, y)
        coefs.append({"version": version, "week_start": M.date(), "n_train": int(len(y)),
                      "train_used_share": round(float(y.mean()), 4), "intercept": w[0],
                      **{f"w_{c}": w[k + 1] for k, c in enumerate(cols)}})
        # plan the 7 days of the week for every scored room-day in it
        wk = s06[s06.local_date.between(M, M + pd.Timedelta(days=6))]
        for r in wk.itertuples():
            i, j = ri[r.room_id], di[r.local_date]
            p = float(predict(w, mu, sd, Xall[i, j][None, :])[0])
            arr, src = arrival_plan(r.room_id, r.local_date, M, excl)
            rows.append({"version": version, "room_id": r.room_id, "local_date": r.local_date, "p_used": p,
                         "arr": arr, "arr_source": src})
    print(f"{version}: fitted {len(WEEKS)} weeks (train rows {coefs[-len(WEEKS)]['n_train']:,} .. "
          f"{coefs[-1]['n_train']:,})")

P = pd.DataFrame(rows)
wide = P.pivot_table(index=["room_id", "local_date"], columns="version", values=["p_used", "arr"], aggfunc="first")
wide.columns = [f"{v}_{c}" for c, v in wide.columns]
src = P.pivot_table(index=["room_id", "local_date"], columns="version", values="arr_source", aggfunc="first")
src.columns = [f"{v}_arr_source" for v in src.columns]
out = s06.merge(wide.reset_index(), on=["room_id", "local_date"], how="left") \
         .merge(src.reset_index(), on=["room_id", "local_date"], how="left")
for v in FEATS:
    for suf, th in THRESHOLDS.items():
        out[f"{v}{suf}_used"] = out[f"{v}_p_used"] >= th
# POST-HOC variant (added 2026-11-24 AFTER seeing the first s12 test results, user decision; labelled as such):
# LR_cal on normal days + C2's unchanged closure rule (every confirmed closure-block day is set back). No new
# setting is tuned and no new calendar information is used. LR_hist / LR_cal stay the pre-registered results.
POST = "LR_cal_closure_posthoc"
out[f"{POST}_p_used"] = out.LR_cal_p_used.where(~out.closure_block, 0.0)
out[f"{POST}_arr"] = out.LR_cal_arr
for suf, th in THRESHOLDS.items():
    out[f"{POST}{suf}_used"] = out[f"{POST}_p_used"] >= th
if out[[f"{v}_p_used" for v in FEATS]].isna().any().any():
    raise SystemExit("STOP: a scored day got no logistic prediction")
DIR.mkdir(exist_ok=True)
out.to_csv(DIR / "s12_day_predictions.csv", index=False)
pd.DataFrame(coefs).to_csv(DIR / "s12_coefficients.csv", index=False)

# ---------------------------------------------------------------- scores
out["p_P3"] = out.p_used_roll.fillna(out.p_used_train).fillna(1.0)       # s06's P3 share (its own fallbacks)
out["p_C2"] = out.p_P3.where(~out.closure_block, 0.0)
truth = out.used.astype(bool)
PLANS = {"P3_rolling_8wk": ("P3_rolling_8wk_used", "P3_rolling_8wk_arr"),
         "C2_rule": ("C2_closure_blocks_used", "C2_closure_blocks_arr")}
for v in list(FEATS) + [POST]:
    for suf in THRESHOLDS:
        PLANS[f"{v}{suf}"] = (f"{v}{suf}_used", f"{v}_arr")


def day_scores(g, used_col, arr_col):
    pu, au = g[used_col].astype(bool), g.used.astype(bool)
    both = pu & au & g.arrival.notna() & g[arr_col].notna()
    err = (g.loc[both, arr_col] - g.loc[both, "arrival"])
    return {"days": len(g), "correct_pct": 100 * (pu == au).mean(),
            "occupied_on_setback_days": int((~pu & au).sum()), "heated_unused_days": int((pu & ~au).sum()),
            "recall_unused": (~pu & ~au).sum() / max((~au).sum(), 1),
            "arrival_mae_h": err.abs().mean(), "late_gt_0_5h_share": (err > 0.5).mean()}


summ = []
for grp in ["main", "flagged"]:
    g = out[out.group == grp]
    for name, (uc, ac) in PLANS.items():
        summ.append({"group": grp, "planner": name, **day_scores(g, uc, ac)})
S = pd.DataFrame(summ)


def brier(p, y):
    return float(np.mean((p - y) ** 2))


cal_rows, brier_rows = [], []
for grp in ["main", "flagged"]:
    g = out[out.group == grp]
    y = g.used.astype(float).to_numpy()
    for name, pc in [(v, f"{v}_p_used") for v in list(FEATS) + [POST]] + [("P3_rolling_8wk", "p_P3"),
                                                                          ("C2_rule", "p_C2")]:
        p = g[pc].to_numpy()
        bins = np.clip((p * 10).astype(int), 0, 9)
        ece = 0.0
        for b in range(10):
            sel = bins == b
            if sel.any():
                cal_rows.append({"group": grp, "planner": name, "bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}",
                                 "days": int(sel.sum()), "mean_p": p[sel].mean(), "observed_used": y[sel].mean()})
                ece += sel.mean() * abs(p[sel].mean() - y[sel].mean())
        brier_rows.append({"group": grp, "planner": name, "brier": brier(p, y), "ece": ece})
C = pd.DataFrame(cal_rows)
B = pd.DataFrame(brier_rows)
# Brier / ECE belong to the probability, so both thresholds of a version share them
S["prob_of"] = S.planner.str.replace("_t03", "", regex=False)
S = S.merge(B.rename(columns={"planner": "prob_of"}), on=["group", "prob_of"], how="left").drop(columns="prob_of")
S.round(4).to_csv(DIR / "s12_summary.csv", index=False)
C.round(4).to_csv(DIR / "s12_calibration.csv", index=False)

print("\n=== day scores on the s06 scored test days (main = 72 unflagged rooms, flagged apart) ===")
print(S.round(3).to_string(index=False))
print("\n=== calibration, main rooms: mean predicted p vs observed share used, per bin ===")
print(C[C.group == "main"].pivot_table(index="bin", columns="planner", values=["mean_p", "observed_used", "days"])
      .round(2).to_string())
print("\n=== arrival source (fallback chain) per version ===")
print(out[[f"{v}_arr_source" for v in FEATS]].apply(pd.Series.value_counts).fillna(0).astype(int).to_string())
print("\n=== coefficients (standardised features), first and last test week ===")
cf = pd.DataFrame(coefs)
print(cf[cf.week_start.isin([WEEKS[0].date(), WEEKS[-1].date()])].round(3).to_string(index=False))
print(f"\nwritten: {DIR / 's12_day_predictions.csv'}, s12_coefficients.csv, s12_calibration.csv, s12_summary.csv")

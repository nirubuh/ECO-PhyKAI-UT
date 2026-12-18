"""Step s18 (2026-11-25, user approval): arrival and departure models, tuned on the 2024-25 season.
Design: analysis/sim/DESIGN-arrival-departure.md (decisions D1 day-level coverage, D2 90 % / 90 % with 95 % / 95 % as
a second setting, D3 fit on confirmed rooms only). This step FITS and TUNES; it does not score the test season.
It writes the test-season predictions of the chosen settings for s18b (the single hourly test run).

Targets (used room-days only; nothing imputed)
    A  arrival hour   = earliest first_arrival_15min of the room's sensors (s05d), rebuilt exactly as s06 does
    D  departure hour = s18a departure_h (last hour with a 15-min stay, evening fully known)
Features for a day d in the week starting Monday M (all from days before M)
    same-weekday history: the last 8 same-weekday rows before d (s06's rolling window, >= 7 days back), giving the
        20th / 50th / 80th percentile of the target and the number of known values (needs >= 3, else the 28-day value)
    the room's all-weekday median of the target over the 28 days before M
    weekday (6 dummies + intercept), previous day in a closure block (confirmed calendar, the s06 rule)
Models (each refitted every Monday on all target rows of the FIT rooms dated before that Monday)
    QR    linear quantile regression at quantile q (pinball loss, IRLS in numpy; the result is a dot product)
    (v2 2026-11-25: the rule falls back to the same quantile of the last 28 days when < 3 same weekdays are
    known, as QR does; QR and rule are scored on the same days. v1 outputs: out/s18/v1_rule_no_fallback/)
    rule  the room's own same-weekday rolling quantile at level q (C2's arrival is this rule at q = 0.2)
Fit rooms (D3): main rooms with light verdict 'lit' or 'too_few' (s18a_check_light_rooms.csv). All rooms are
    predicted; unconfirmed (dark / mixed) and flagged rooms are reported apart.
Tuning on validation Mondays 2024-10-07 .. 2025-03-03 (heat days = actually used, not in a closure block)
    arrival   on time      floor(prediction) <= actual arrival   (the plan heats from floor(arrival), as in s09)
    departure not early    floor(prediction) >= actual departure (setback only after floor(departure))
    choice    the latest arrival q / earliest departure q whose coverage on the FIT rooms is >= the target
              (90 %; 95 % as the second setting). If no q reaches it, the most cautious q is taken and flagged.
Guards (stop the run)
    G1  the rebuilt rule at q = 0.2 reproduces s06's rolling arrival (arr_roll) on every test day where s06 has one
    G2  every fit row is dated before its Monday (no look-ahead)
Outputs (out/s18/): s18_validation.csv (every model x q x group), s18_choice.csv, s18_test_predictions.csv
    (chosen settings, test season, all rooms), s18_coefficients.csv (QR weights of the chosen q, last Monday)
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "s18"
CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
ROLL_N, ROLL_MIN = 8, 3
VAL_MONDAYS = pd.date_range("2024-10-07", "2025-03-03", freq="7D")
TEST_MONDAYS = pd.date_range("2025-09-29", "2026-03-02", freq="7D")
TEST_FROM, TEST_TO = "2025-10-01", "2026-03-04"          # the s06 / s09 test days
Q_ARR = [0.02, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30]
Q_DEP = [0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.98]
TARGETS = [0.90, 0.95]
ap = argparse.ArgumentParser()
ap.add_argument("--val-weeks", type=int, default=0, help="smoke test: only the first N validation Mondays")
args = ap.parse_args()
if args.val_weeks:
    VAL_MONDAYS = VAL_MONDAYS[:args.val_weeks]

# ---------------------------------------------------------------- room-day table (as s06, from s05d)
d = pd.read_csv(OUT / "s05d_room_day_history.csv", usecols=["sensor", "local_date", "first_arrival_15min",
                                                            "known_slots_after_5"], parse_dates=["local_date"])
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(smap, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0
d["has_stay"] = d.first_arrival_15min.notna()
r = d.groupby(["room_id", "local_date"]).agg(known=("known", "any"), used=("has_stay", "any"),
                                              arrival=("first_arrival_15min", "min")).reset_index()
r["used"] = r.used.astype(float).where(r.known)
r["weekday"] = r.local_date.dt.day_of_week

cal = pd.read_csv(CAL, usecols=["date", "is_weekend", "university_closed"], parse_dates=["date"]).sort_values("date")
block = cal.university_closed.to_numpy(copy=True)
wk = cal.is_weekend.to_numpy()
changed = True
while changed:                                        # s06's closure-block rule (weekends joined only when adjacent)
    changed = False
    for i in range(len(cal)):
        if wk[i] and not block[i]:
            if (i > 0 and block[i - 1]) or (i + 1 < len(cal) and block[i + 1]):
                block[i] = True
                changed = True
closure = pd.Series(block, index=cal.date.to_numpy())
r["closure_block"] = r.local_date.map(closure).fillna(False).astype(bool)
r["prev_closure"] = (r.local_date - pd.Timedelta(days=1)).map(closure).fillna(False).astype(bool)

dep = pd.read_csv(DIR / "s18a_departure_history.csv", usecols=["room_id", "local_date", "departure_h"],
                  parse_dates=["local_date"])
r = r.merge(dep, on=["room_id", "local_date"], how="left")
r["A"] = r.arrival.where(r.used == 1)
r["D"] = r.departure_h.where(r.used == 1)
r = r.sort_values(["room_id", "weekday", "local_date"]).reset_index(drop=True)

# ---------------------------------------------------------------- same-weekday rolling features (s06 window)
g = r.groupby(["room_id", "weekday"])
for t in ["A", "D"]:
    for q, name in [(0.2, "q20"), (0.5, "q50"), (0.8, "q80")]:
        r[f"{t}_{name}"] = g[t].transform(lambda s, q=q: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).quantile(q))
    r[f"{t}_n"] = g[t].transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=1).count())
    for q in sorted(set(Q_ARR if t == "A" else Q_DEP)):
        r[f"{t}_rule_{q:.2f}"] = g[t].transform(
            lambda s, q=q: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).quantile(q))

# G1: the rule at q = 0.2 must reproduce s06's rolling arrival on the test days
s06 = pd.read_csv(OUT / "s06_day_predictions.csv", usecols=["room_id", "local_date", "arr_roll"],
                  parse_dates=["local_date"])
c = s06.merge(r[["room_id", "local_date", "A_rule_0.20"]], on=["room_id", "local_date"], how="left")
has = c.arr_roll.notna()
gap = (c.arr_roll[has] - c["A_rule_0.20"][has]).abs()
n_bad = int((gap.isna() | (gap > 1e-9)).sum())
print(f"G1 rule q=0.2 vs s06 arr_roll on {int(has.sum()):,} test days with a value: mismatches {n_bad}")
if n_bad:
    raise SystemExit("STOP (G1): the rebuilt arrival history does not reproduce s06")
print("G1 passed")

# ---------------------------------------------------------------- 28-day all-weekday median before the Monday
r["monday"] = r.local_date - pd.to_timedelta(r.weekday, unit="D")
for t in ["A", "D"]:
    parts = []
    for room, s in r.groupby("room_id"):
        daily = s.set_index("local_date")[t].sort_index()
        daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max() + pd.Timedelta(days=7)))
        med = daily.rolling("28D", closed="left").median()          # value at date x = median of [x-28, x)
        part = {"room_id": room, "monday": med.index, f"{t}_m28": med.to_numpy()}
        for q in (Q_ARR if t == "A" else Q_DEP):                     # v2: the rule's own 28-day fallback
            part[f"{t}_r28_{q:.2f}"] = daily.rolling("28D", closed="left").quantile(q).to_numpy()
        parts.append(pd.DataFrame(part))
    r = r.merge(pd.concat(parts), on=["room_id", "monday"], how="left")
    # v2 (2026-11-25, user approval, decided on validation only): with fewer than 3 known same weekdays the rule
    # takes the same quantile of the room's last 28 days, like QR's fallback (v1 had no fallback, so it was scored
    # on fewer days). G1 above is computed before this, on the s06 rule itself.
    few = r[f"{t}_n"].fillna(0) < ROLL_MIN
    for q in (Q_ARR if t == "A" else Q_DEP):
        r[f"{t}_rule_{q:.2f}"] = r[f"{t}_rule_{q:.2f}"].where(~few, r[f"{t}_r28_{q:.2f}"])

flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
light = pd.read_csv(DIR / "s18a_check_light_rooms.csv")[["room_id", "group", "verdict"]]
r = r.merge(flags, on="room_id", how="left").merge(light[["room_id", "verdict"]], on="room_id", how="left")
r["flag_always_occupied"] = r.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
r["room_group"] = np.select([r.flag_always_occupied, r.verdict.isin(["lit", "too_few"]), r.verdict.notna()],
                            ["flagged", "confirmed", "unconfirmed"], default="no_light_check")
FIT_ROOMS = set(r.loc[r.room_group == "confirmed", "room_id"])
print(f"rooms: {r.groupby('room_group').room_id.nunique().to_dict()}; fit rooms = confirmed ({len(FIT_ROOMS)})")


def design(df, t):
    """Feature matrix; same-weekday stats fall back to the 28-day median when fewer than 3 are known."""
    few = df[f"{t}_n"].fillna(0) < ROLL_MIN
    m28 = df[f"{t}_m28"]
    cols = [df[f"{t}_{n}"].where(~few, m28) for n in ["q20", "q50", "q80"]]
    X = np.column_stack([np.ones(len(df))] + [c.to_numpy(float) for c in cols]
                        + [np.minimum(df[f"{t}_n"].fillna(0).to_numpy(float), ROLL_N) / ROLL_N, m28.to_numpy(float)]
                        + [(df.weekday == k).to_numpy(float) for k in range(1, 7)]
                        + [df.prev_closure.to_numpy(float)])
    return X, np.isfinite(X).all(axis=1)


FEATURES = ["intercept", "q20", "q50", "q80", "n_known_share", "median_28d"] + \
           [f"weekday_{k}" for k in range(1, 7)] + ["prev_day_closure"]


def fit_qr(X, y, q, iters=60, ridge=1e-4):
    """Linear quantile regression by iteratively reweighted least squares on the pinball loss."""
    mu, sd = X[:, 1:].mean(0), X[:, 1:].std(0)
    sd[sd == 0] = 1
    Z = np.column_stack([X[:, :1], (X[:, 1:] - mu) / sd])
    b = np.linalg.lstsq(Z, y, rcond=None)[0]
    reg = ridge * np.eye(Z.shape[1])
    reg[0, 0] = 0
    for _ in range(iters):
        res = y - Z @ b
        w = np.where(res >= 0, q, 1 - q) / np.maximum(np.abs(res), 1e-3)
        b_new = np.linalg.solve(Z.T @ (Z * w[:, None]) + reg, Z.T @ (w * y))
        if np.max(np.abs(b_new - b)) < 1e-6:
            b = b_new
            break
        b = b_new
    beta = np.r_[b[0] - np.sum(b[1:] * mu / sd), b[1:] / sd]          # back to raw feature units
    return beta


def predict_weeks(mondays, t, qs):
    """QR predictions for the days of the given weeks, refitted every Monday; returns {q: Series over r.index}."""
    X, ok = design(r, t)
    y = r[t].to_numpy(float)
    trainable = ok & np.isfinite(y) & r.room_id.isin(FIT_ROOMS).to_numpy() & ~r.closure_block.to_numpy()
    out = {q: pd.Series(np.nan, index=r.index) for q in qs}
    coef = {}
    for M in mondays:
        fit_rows = trainable & (r.local_date < M).to_numpy()
        if (r.local_date[fit_rows] >= M).any():
            raise SystemExit("STOP (G2): a fit row is not before its Monday")
        week = ok & (r.monday == M).to_numpy()
        for q in qs:
            beta = fit_qr(X[fit_rows], y[fit_rows], q)
            out[q][week] = X[week] @ beta
            coef[q] = (M, beta, int(fit_rows.sum()))
    return out, coef


def coverage(pred, t, rows):
    p, a = np.floor(pred[rows]), r.loc[rows, t]
    ok = p.notna() & a.notna()
    p, a = p[ok], a[ok]
    if t == "A":
        cov = (p <= a).mean()
        extra = (a - p).clip(lower=0).mean()            # hours heated before the real arrival (cost of caution)
    else:
        cov = (p >= a).mean()
        extra = (23 - p).clip(lower=0).mean()           # evening hours set back after the predicted departure
    return cov, extra, int(ok.sum())


# ---------------------------------------------------------------- validation (tuning)
val_rows_all = r.monday.isin(VAL_MONDAYS) & (r.used == 1) & ~r.closure_block
rows_out = []
qr = {}
for t, qs in [("A", Q_ARR), ("D", Q_DEP)]:
    print(f"\nfitting {t}: {len(VAL_MONDAYS)} validation Mondays x {len(qs)} quantiles ...", flush=True)
    qr[t], _ = predict_weeks(VAL_MONDAYS, t, qs)
    for q in qs:
        both = qr[t][q].notna() & r[f"{t}_rule_{q:.2f}"].notna()      # v2: QR and rule scored on the same days
        for model, pred in [("QR", qr[t][q]), ("rule", r[f"{t}_rule_{q:.2f}"])]:
            for grp in ["confirmed", "unconfirmed", "flagged"]:
                rows = val_rows_all & (r.room_group == grp) & both
                cov, extra, n = coverage(pred, t, rows)
                rows_out.append({"target": t, "model": model, "q": q, "group": grp, "days": n,
                                 "coverage_pct": 100 * cov, "mean_hours": extra})
V = pd.DataFrame(rows_out)
V.round(3).to_csv(DIR / "s18_validation.csv", index=False)

choice = []
for t in ["A", "D"]:
    for model in ["QR", "rule"]:
        v = V[(V.target == t) & (V.model == model) & (V.group == "confirmed")].sort_values("q")
        for tgt in TARGETS:
            okq = v[v.coverage_pct >= 100 * tgt]
            if len(okq):
                pick = okq.iloc[-1] if t == "A" else okq.iloc[0]        # latest arrival / earliest departure
                flag = ""
            else:
                pick = v.iloc[0] if t == "A" else v.iloc[-1]            # most cautious q
                flag = "target not reached"
            choice.append({"target": t, "model": model, "coverage_target_pct": int(100 * tgt), "q": pick.q,
                           "val_coverage_pct": round(pick.coverage_pct, 1), "val_mean_hours": round(pick.mean_hours, 2),
                           "val_days": int(pick.days), "note": flag})
C = pd.DataFrame(choice)
C.to_csv(DIR / "s18_choice.csv", index=False)

print("\n=== validation 2024-25, confirmed (fit) rooms: coverage % and mean hours per q ===")
print("  arrival: mean_hours = hours heated before the real arrival; departure: mean_hours = evening hours set back")
print(V[V.group == "confirmed"].pivot_table(index=["target", "q"], columns="model",
                                             values=["coverage_pct", "mean_hours"]).round(2).to_string())
print("\n=== chosen settings (on confirmed rooms) ===")
print(C.to_string(index=False))
print("\n=== the same chosen settings on the other groups (validation, reporting only) ===")
rep = C.merge(V, on=["target", "model", "q"])
print(rep[rep.group != "confirmed"][["target", "model", "coverage_target_pct", "q", "group", "days", "coverage_pct",
                                    "mean_hours"]].round(2).to_string(index=False))
c2 = V[(V.target == "A") & (V.model == "rule") & (np.isclose(V.q, 0.2))]
print("\nfor reference, C2's own arrival (rule q = 0.2) on validation:")
print(c2[["group", "days", "coverage_pct", "mean_hours"]].round(2).to_string(index=False))

if args.val_weeks:
    print("\nsmoke test (--val-weeks): no test predictions written")
    raise SystemExit(0)

# ---------------------------------------------------------------- test-season predictions of the chosen settings
test_rows = r.local_date.between(TEST_FROM, TEST_TO)
P = r.loc[test_rows, ["room_id", "local_date", "room_group"]].copy()
coef_rows = []
for t in ["A", "D"]:
    qs = sorted(set(C[(C.target == t) & (C.model == "QR")].q))
    preds, coef = predict_weeks(TEST_MONDAYS, t, qs)
    for _, row in C[C.target == t].iterrows():
        name = f"{t}_{row.model}_{row.coverage_target_pct}"
        src = preds[row.q] if row.model == "QR" else r[f"{t}_rule_{row.q:.2f}"]
        P[name] = src[test_rows].to_numpy()
    for q, (M, beta, n) in coef.items():
        coef_rows += [{"target": t, "q": q, "monday": M.date(), "fit_rows": n, "feature": f, "weight": w}
                      for f, w in zip(FEATURES, beta)]
P.to_csv(DIR / "s18_test_predictions.csv", index=False)
pd.DataFrame(coef_rows).round(4).to_csv(DIR / "s18_coefficients.csv", index=False)
print(f"\ntest-season predictions written (not scored here; s18b scores them once): "
      f"{len(P):,} room-days, columns {[c for c in P.columns if c[:2] in ('A_', 'D_')]}")
print(f"written: {DIR / 's18_validation.csv'}, s18_choice.csv, s18_test_predictions.csv, s18_coefficients.csv")

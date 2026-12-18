"""Simulation step s06 (read-only check, "B"): can unused room-days, their run lengths, and the real arrival time
be predicted a week ahead?

Why
---
s05/s05b: weekday morning start times save < 1 %. With tau ~ 200 h, savings come from MULTI-DAY setbacks
(holidays > weekends > single unused days), and the 15-min ("real") arrival is the right heating target.
The weekly planner (LLM, role R1) must therefore predict, a week ahead, (1) which room-days will be unused and
how long the unused runs are, and (2) when people really arrive. This script scores SIMPLE predictors on the
TEST heating season. They are the reference points the LLM planner has to beat; they are not the controller.

Unit = room
-----------
    data/derived/sensor_map.csv gives room_id per sensor (placeholder today: one sensor = one room).
    Room-day used     = at least one of its sensors has a 15-min stay (s05 first_arrival_15min) after 05:00
    Room-day unknown  = none of its sensors has known occupancy after 05:00 (not scored, breaks runs)
    Room arrival      = earliest first_arrival_15min of its sensors
    Room gap_sum_day  = mean over its sensors of s05 gap_sum_day (sum of temp_in - temp_out over the day)

Planning rule (what the weekly planner can know)
------------------------------------------------
    Weeks start on Monday (local). Predictions for a week use only days BEFORE that Monday.
    For the same weekday, "before the Monday" = at least 7 days earlier, so every predictor below may use
    observations of the same weekday up to 7 days back.

Predictors (all per room x weekday)
-----------------------------------
    P0_always_used     status quo reference: every day is used; arrival = room's train p20 arrival
    P1_last_week       copy the same weekday of last week (used / unused, arrival); unknown -> used, train p20
    P2_train_profile   train months only: unused if the train share of used days for that weekday < 0.5;
                       arrival = 20th percentile of train arrivals (early = comfort-safe)
    P3_rolling_8wk     same, but from the previous 8 observations of that weekday (at least 3 of them known;
                       else P2), i.e. a profile that keeps learning during the test months. Since option A
                       (2026-11-24) the observations come from the FULL-YEAR history (s05d), so the first test
                       weeks look back into September / August. Before option A, history was heating-season only
                       and October looked back into March (old outputs kept in analysis/sim/out/s06_v1_season_history/)
    oracle             the truth (upper bound)
    P0-P3 are the BASELINES (role 'baseline'): they know no calendar.

Calendar predictors, role 'llm_calendar_input' (revised 2026-11-23 on the user's instructions)
------------------------------------------------------------------------------------------------
    Holiday / calendar knowledge is reserved for the LLM planner's learning. C1-C3 are NOT controllers: they show
    what the confirmed UT calendar is worth as an INPUT to the LLM planner. Only confirmed dates are used
    (data/external/ut_calendar/ut_academic_calendar_2024_2026.csv, step k02); no hand-set dates.
    closure block      = university_closed days (Christmas closure weeks, public holidays, bridging / collective
                         closure days) PLUS weekend days directly adjacent to them, chained without a gap:
                         a Sat-Sun pair joins only if the Friday before it or the Monday after it is closed
                         (e.g. Sat-Sun 20-21 Dec 2025 before the closure from Mon 22 Dec; a weekend before a
                         Tuesday holiday does NOT join, because Monday is a gap)
    C1_closed_days                 P3, plus every university_closed day predicted unused
    C2_closure_blocks              P3, plus every closure-block day predicted unused
    C3_period_profile_plus_blocks  C2, but the rolling profile is learned per weekday x period class
                                   (lecture / exam / break = spring break or other non-teaching), from the
                                   previous 8 observations of that class (min 3; else P3), and closure-block days
                                   are LEFT OUT of the learning (the calendar already covers them)
    Decision for every predictor: unused if predicted used-probability < 0.5.

Scores (test heating season, known room-days only)
--------------------------------------------------
    unused prediction    TP / FP / FN, precision, recall
        FP = predicted unused but people came  -> OCCUPIED-ON-SETBACK day (comfort RISK, not a certain cold
             day: presence can change during the day and the room controller can still call for heat)
        FN = missed unused day                 -> missed saving
    setback value        ranks predictors by the energy their setbacks could save, relative to the oracle.
                         A run of L consecutive predicted-unused days (H = 24 L hours) is valued as
                         f(H) * sum of gap_sum_day over the run, f(H) = 1 - (tau/H) (1 - exp(-H/tau)),
                         = average share of the indoor-outdoor gap removed by a free-cooling setback of H hours
                         in a 1R1C room (tau = 200 h, conservative). Long runs count much more than single days.
          value_all_%      runs over all predicted-unused days (FP days included, i.e. as executed)
          value_correct_%  runs over correctly predicted unused days only (runs broken at FP days)
        both as % of the oracle. This is NOT a saving estimate (it ignores today's existing setbacks and
        recovery limits); the simulation does that. It only ranks the predictors.
    run recall           share of true unused days caught, by the length of the true run they belong to:
                         1 day, 2-3 days (weekends), 4-9 days, >= 10 days (holidays)
    period recall        the same, by UT calendar period of the day (lecture, exam, christmas_closure,
                         spring_break, ...); also the occupied-on-setback count per period
    arrival              on days predicted used and actually used, with both times known:
          mae_h, late_gt_0_5h_share (predicted arrival > 0.5 h after the real one -> heating starts too late,
          comfort risk at arrival), early_median_h (how much earlier than needed the prediction is, when early)

Inputs (read only)
------------------
    analysis/sim/out/s05_room_days.csv, analysis/sim/out/s05d_room_day_history.csv (full-year history, option A),
    data/derived/sensor_map.csv

Outputs (new files, analysis/sim/out/ only)
-------------------------------------------
    s06_day_predictions.csv   one row per room x test day: truth and every predictor's prediction
    s06_room_scores.csv       one row per room x predictor
    s06_summary.csv           one row per family (and 'all') x predictor
    s06_run_recall.csv        one row per family (and 'all') x predictor x true-run-length bin
    s06_period_recall.csv     one row per family (and 'all') x predictor x UT calendar period
"""
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 200)

OUT = Path("analysis/sim/out")
TAU_H = 200.0
ROLL_N, ROLL_MIN = 8, 3
ARR_Q = 0.2
PREDICTORS = ["P0_always_used", "P1_last_week", "P2_train_profile", "P3_rolling_8wk",
              "C1_closed_days", "C2_closure_blocks", "C3_period_profile_plus_blocks", "oracle"]
ROLE = {p: ("llm_calendar_input" if p.startswith("C") else "reference" if p == "oracle" else "baseline")
        for p in PREDICTORS}
CAL = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")

# ---------------------------------------------------------------- room-days (truth)
HIST_COLS = ["family", "split", "first_arrival_15min", "known_slots_after_5"]
d = pd.read_csv(OUT / "s05_room_days.csv", usecols=["sensor", "family", "split", "local_date", "gap_sum_day",
                                                   "first_arrival_15min", "known_slots_after_5"],
                parse_dates=["local_date"])
# option A (2026-11-24): add the full-year history from s05d, so the look-back (lag7, rolling) sees the real previous
# weeks, summer included. s05 rows are kept as they are (s05d equals s05 on them, checked by s05d's guard); s05d only
# ADDS days. in_s05 marks the old rows: the P2 train profile and the scored test days stay exactly the s05 days.
dd = pd.read_csv(OUT / "s05d_room_day_history.csv", usecols=["sensor", "local_date"] + HIST_COLS,
                 parse_dates=["local_date"])
d = d.assign(in_s05=True).merge(dd, on=["sensor", "local_date"], how="outer", suffixes=("", "_s05d"))
for c in HIST_COLS:
    d[c] = d[c].fillna(d[f"{c}_s05d"])
d = d.drop(columns=[f"{c}_s05d" for c in HIST_COLS])
d["in_s05"] = d.in_s05.astype("boolean").fillna(False).astype(bool)
m = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
d = d.merge(m, on="sensor", how="left")
d["room_id"] = d.room_id.fillna(d.sensor)
d["known"] = d.known_slots_after_5.fillna(0) > 0
d["has_stay"] = d.first_arrival_15min.notna()

r = d.groupby(["room_id", "local_date"]).agg(
    family=("family", "first"), split=("split", "first"), n_sensors=("sensor", "nunique"),
    known=("known", "any"), used=("has_stay", "any"), arrival=("first_arrival_15min", "min"),
    gap_sum_day=("gap_sum_day", "mean"), in_s05=("in_s05", "any")).reset_index()
r["used"] = r.used.astype(float).where(r.known)     # 1 = used, 0 = unused, NaN = unknown
r["weekday"] = r.local_date.dt.day_of_week          # 0 = Monday
r = r.sort_values(["room_id", "local_date"]).reset_index(drop=True)
# Missing gap_sum_day (no hourly temperature that day) is filled with the room mean ONLY on s05 days, as before
# option A; it is used only to weight setback runs in the s06 ranking. gap_sum_day_filled marks those values so
# they can be filtered. Days added by s05d (other months) keep gap_sum_day EMPTY: they are history only.
r["gap_sum_day_filled"] = r.gap_sum_day.isna() & r.in_s05
r.loc[r.gap_sum_day_filled, "gap_sum_day"] = r.groupby("room_id").gap_sum_day.transform("mean")[r.gap_sum_day_filled]

# UT calendar (k02): period of the day and whether the university is closed
cal = pd.read_csv(CAL, usecols=["date", "is_weekend", "period", "university_closed"], parse_dates=["date"])
cal = cal.sort_values("date").reset_index(drop=True)
# closure block = closed days + weekend pairs directly adjacent to a closed day (no gap). Repeat until stable so
# chains such as Fri holiday -> Sat-Sun -> Mon holiday are joined; a weekend only joins via its own Fri / Mon.
block = cal.university_closed.to_numpy(copy=True)
wk = cal.is_weekend.to_numpy()
changed = True
while changed:
    changed = False
    for i in range(len(cal)):
        if wk[i] and not block[i]:
            prev_ok = i > 0 and block[i - 1]
            next_ok = i + 1 < len(cal) and block[i + 1]
            if prev_ok or next_ok:
                block[i] = True
                changed = True
cal["closure_block"] = block
r = r.merge(cal.drop(columns="is_weekend").rename(columns={"date": "local_date"}), on="local_date", how="left")
r["period"] = r.period.fillna("not_covered")
r["university_closed"] = r.university_closed.fillna(False).astype(bool)
r["closure_block"] = r.closure_block.fillna(False).astype(bool)
r["period_class"] = np.select([r.period.isin(["lecture", "not_covered"]), r.period == "exam"],
                              ["lecture", "exam"], default="break")

# ---------------------------------------------------------------- predictors
# train profile per room x weekday
tr = r[(r.split == "train") & r.known & r.in_s05]      # heating-season train days only, as before option A
prof = tr.groupby(["room_id", "weekday"]).agg(p_used_train=("used", "mean"),
                                              arr_train=("arrival", lambda s: s.quantile(ARR_Q))).reset_index()
arr_room = tr.groupby("room_id").arrival.quantile(ARR_Q).rename("arr_train_room")
r = r.merge(prof, on=["room_id", "weekday"], how="left").merge(arr_room, on="room_id", how="left")
r["arr_train"] = r.arr_train.fillna(r.arr_train_room)

# last week (exactly 7 days earlier, same room)
lag = r[["room_id", "local_date", "used", "arrival"]].copy()
lag["local_date"] = lag.local_date + pd.Timedelta(days=7)
r = r.merge(lag.rename(columns={"used": "used_lag7", "arrival": "arr_lag7"}), on=["room_id", "local_date"], how="left")

# rolling: last ROLL_N known observations of the same weekday, strictly before this one (>= 7 days back)
r = r.sort_values(["room_id", "weekday", "local_date"])
known_obs = r.used.notna()
g = r.assign(u=r.used.where(known_obs)).groupby(["room_id", "weekday"])
r["p_used_roll"] = g.u.transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).mean())
r["arr_roll"] = g.arrival.transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).quantile(ARR_Q))
# period-aware rolling (C3): same weekday AND same period class (lecture / exam / break); closure-block days are
# left out of the learning (their used / arrival set to NaN), because the calendar already covers them
r = r.sort_values(["room_id", "weekday", "period_class", "local_date"])
g2 = r.assign(u_cal=r.used.where(~r.closure_block), a_cal=r.arrival.where(~r.closure_block)) \
      .groupby(["room_id", "weekday", "period_class"])
r["p_used_roll_period"] = g2.u_cal.transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).mean())
r["arr_roll_period"] = g2.a_cal.transform(lambda s: s.shift(1).rolling(ROLL_N, min_periods=ROLL_MIN).quantile(ARR_Q))
r = r.sort_values(["room_id", "local_date"]).reset_index(drop=True)

p_train = r.p_used_train.fillna(1.0)
p_roll = r.p_used_roll.fillna(p_train)
pred_used = {
    "P0_always_used": pd.Series(True, index=r.index),
    "P1_last_week": r.used_lag7.fillna(1.0) >= 0.5,
    "P2_train_profile": p_train >= 0.5,
    "P3_rolling_8wk": p_roll >= 0.5,
    "C1_closed_days": (p_roll >= 0.5) & ~r.university_closed,
    "C2_closure_blocks": (p_roll >= 0.5) & ~r.closure_block,
    "C3_period_profile_plus_blocks": (r.p_used_roll_period.fillna(p_roll) >= 0.5) & ~r.closure_block,
    "oracle": r.used.fillna(1.0) >= 0.5,
}
arr_p3 = r.arr_roll.fillna(r.arr_train)
pred_arr = {
    "P0_always_used": r.arr_train, "P1_last_week": r.arr_lag7.fillna(r.arr_train),
    "P2_train_profile": r.arr_train, "P3_rolling_8wk": arr_p3,
    "C1_closed_days": arr_p3, "C2_closure_blocks": arr_p3,
    "C3_period_profile_plus_blocks": r.arr_roll_period.fillna(arr_p3), "oracle": r.arrival,
}
for p in PREDICTORS:
    r[f"{p}_used"] = pred_used[p].astype(bool)
    r[f"{p}_arr"] = pred_arr[p]

test = r[(r.split == "test") & r.known & r.in_s05].copy()   # scored days = the s05 heating-season days, as before

# CHECK (option A): the scored days and their TRUTH must be exactly the pre-option-A ones; only the predictions
# (which read the look-back) may change. Compares with the copy of the old output; stops on any difference.
OLD = OUT / "s06_v1_season_history" / "s06_day_predictions.csv"
if OLD.exists():
    old = pd.read_csv(OLD, parse_dates=["local_date"], usecols=["room_id", "local_date", "known", "used", "arrival",
                                                                 "gap_sum_day", "split"])
    chk = old.merge(test[["room_id", "local_date", "known", "used", "arrival", "gap_sum_day", "split"]],
                    on=["room_id", "local_date"], how="outer", suffixes=("_old", ""), indicator=True)
    only_old, only_new = int((chk._merge == "left_only").sum()), int((chk._merge == "right_only").sum())
    both = chk[chk._merge == "both"]
    n_diff = {c: int((~(((both[f"{c}_old"] - both[c]).abs() < 1e-9) | (both[f"{c}_old"].isna() & both[c].isna()))).sum())
              for c in ["used", "arrival", "gap_sum_day"]}
    n_diff["split"] = int((both.split_old != both.split).sum())
    print(f"CHECK truth vs pre-option-A s06: days only old {only_old}, only new {only_new}, value differences {n_diff}")
    if only_old or only_new or any(n_diff.values()):
        raise SystemExit("STOP: option A changed the scored days or their truth; nothing written")
    print("CHECK passed: same scored days, same truth; only the look-back-based predictions can differ")
else:
    raise SystemExit(f"STOP: copy of the old output not found ({OLD}); make it before running option A")
if not r.loc[~r.in_s05, "gap_sum_day"].isna().all():
    raise SystemExit("STOP: a day added by s05d got a gap_sum_day value")
test.to_csv(OUT / "s06_day_predictions.csv", index=False)

# ---------------------------------------------------------------- scoring helpers
def f_setback(hours):
    hours = np.asarray(hours, dtype=float)
    return 1 - (TAU_H / hours) * (1 - np.exp(-hours / TAU_H))


def run_value(dates, setback, gap):
    """Sum over runs of consecutive setback days of f(24 L) * sum(gap). dates sorted, one room."""
    total, run_gap, run_len, prev = 0.0, 0.0, 0, None
    for dt, sb, gp in zip(dates, setback, gap):
        consecutive = prev is not None and (dt - prev).days == 1
        if sb and run_len > 0 and consecutive:      # extend the current run
            run_gap += gp
            run_len += 1
        else:                                       # close the current run (if any)
            if run_len > 0:
                total += f_setback(24 * run_len) * run_gap
            run_gap, run_len = (gp, 1) if sb else (0.0, 0)
        prev = dt
    if run_len > 0:
        total += f_setback(24 * run_len) * run_gap
    return total


def true_run_length(g):
    """For each day: length of the run of consecutive actually-unused days it belongs to (0 if used)."""
    unused = (~g.used.astype(bool)).to_numpy()
    dates = g.local_date.to_numpy()
    out = np.zeros(len(g), dtype=int)
    i = 0
    while i < len(g):
        if not unused[i]:
            i += 1; continue
        j = i
        while j + 1 < len(g) and unused[j + 1] and (dates[j + 1] - dates[j]).astype("timedelta64[D]").astype(int) == 1:
            j += 1
        out[i:j + 1] = j - i + 1
        i = j + 1
    return pd.Series(out, index=g.index)


test["true_run_len"] = test.groupby("room_id", group_keys=False).apply(true_run_length, include_groups=False)
test["run_bin"] = pd.cut(test.true_run_len, [0, 1, 3, 9, 10_000], labels=["1 day", "2-3 days", "4-9 days", ">=10 days"])
actual_unused = ~test.used.astype(bool)


def score(g, p):
    pu = g[f"{p}_used"]
    au = ~g.used.astype(bool)
    tp, fp, fn = int((~pu & au).sum()), int((~pu & ~au).sum()), int((pu & au).sum())
    oracle_v = run_value(g.local_date, au, g.gap_sum_day)
    v_all = run_value(g.local_date, ~pu, g.gap_sum_day)
    v_ok = run_value(g.local_date, ~pu & au, g.gap_sum_day)
    both = pu & ~au & g.arrival.notna() & g[f"{p}_arr"].notna()
    err = (g.loc[both, f"{p}_arr"] - g.loc[both, "arrival"])
    return {"days": len(g), "actual_unused": int(au.sum()), "pred_unused": int((~pu).sum()),
            "tp": tp, "fp_occupied_on_setback": fp, "fn_missed": fn,
            "precision": tp / (tp + fp) if tp + fp else np.nan, "recall": tp / (tp + fn) if tp + fn else np.nan,
            "value_oracle": oracle_v, "value_all": v_all, "value_correct": v_ok,
            "arr_days": int(both.sum()), "arr_mae_h": err.abs().mean(),
            "arr_late_gt_0_5h_share": (err > 0.5).mean() if len(err) else np.nan,
            "arr_early_median_h": (-err[err < 0]).median() if (err < 0).any() else np.nan}


rows = []
for (room, fam), g in test.groupby(["room_id", "family"]):
    for p in PREDICTORS:
        rows.append({"room_id": room, "family": fam, "predictor": p, **score(g, p)})
rooms = pd.DataFrame(rows)
rooms.insert(3, "role", rooms.predictor.map(ROLE))
rooms.to_csv(OUT / "s06_room_scores.csv", index=False)


def fleet(df):
    s = df.groupby("predictor", sort=False).agg(
        rooms=("room_id", "nunique"), days=("days", "sum"), actual_unused=("actual_unused", "sum"),
        pred_unused=("pred_unused", "sum"), tp=("tp", "sum"), fp_occupied_on_setback=("fp_occupied_on_setback", "sum"),
        fn_missed=("fn_missed", "sum"), value_oracle=("value_oracle", "sum"), value_all=("value_all", "sum"),
        value_correct=("value_correct", "sum"), arr_days=("arr_days", "sum")).reset_index()
    s["precision"] = (s.tp / (s.tp + s.fp_occupied_on_setback)).round(3)
    s["recall"] = (s.tp / (s.tp + s.fn_missed)).round(3)
    s["value_all_%_of_oracle"] = (100 * s.value_all / s.value_oracle).round(1)
    s["value_correct_%_of_oracle"] = (100 * s.value_correct / s.value_oracle).round(1)
    w = df.assign(mae_w=df.arr_mae_h * df.arr_days, late_w=df.arr_late_gt_0_5h_share * df.arr_days)
    a = w.groupby("predictor", sort=False)[["mae_w", "late_w", "arr_days"]].sum().reindex(s.predictor)
    s["arr_mae_h"] = (a.mae_w / a.arr_days).round(2).to_numpy()
    s["arr_late_gt_0_5h_share"] = (a.late_w / a.arr_days).round(3).to_numpy()
    return s.drop(columns=["value_oracle", "value_all", "value_correct"])


summ = pd.concat([fleet(rooms).assign(family="all")] +
                 [fleet(g).assign(family=f) for f, g in rooms.groupby("family")], ignore_index=True)
summ.insert(1, "role", summ.predictor.map(ROLE))
summ.to_csv(OUT / "s06_summary.csv", index=False)

rr = []
for fam, g in [("all", test)] + list(test.groupby("family")):
    au = ~g.used.astype(bool)
    for p in PREDICTORS:
        hit = au & ~g[f"{p}_used"]
        t = pd.DataFrame({"bin": g.run_bin, "au": au, "hit": hit})[au]
        b = t.groupby("bin", observed=False).agg(true_unused_days=("au", "sum"), caught=("hit", "sum")).reset_index()
        b["recall"] = (b.caught / b.true_unused_days).round(3)
        rr.append(b.assign(family=fam, predictor=p))
runrec = pd.concat(rr, ignore_index=True)
runrec.to_csv(OUT / "s06_run_recall.csv", index=False)

pr = []
for fam, g in [("all", test)] + list(test.groupby("family")):
    au = ~g.used.astype(bool)
    for p in PREDICTORS:
        pu = g[f"{p}_used"]
        t = pd.DataFrame({"period": g.period, "au": au, "hit": au & ~pu, "occ_sb": ~au & ~pu})
        b = t.groupby("period").agg(room_days=("au", "size"), true_unused_days=("au", "sum"), caught=("hit", "sum"),
                                    occupied_on_setback_days=("occ_sb", "sum")).reset_index()
        b["recall"] = (b.caught / b.true_unused_days).round(3)
        pr.append(b.assign(family=fam, predictor=p))
perrec = pd.concat(pr, ignore_index=True)
perrec.to_csv(OUT / "s06_period_recall.csv", index=False)

# ---------------------------------------------------------------- print
cols = ["family", "role", "predictor", "rooms", "days", "actual_unused", "pred_unused", "tp", "fp_occupied_on_setback", "fn_missed",
        "precision", "recall", "value_all_%_of_oracle", "value_correct_%_of_oracle", "arr_mae_h", "arr_late_gt_0_5h_share"]
added = cal[cal.closure_block & ~cal.university_closed & cal.date.between("2024-10-01", "2026-03-04")]
print("weekend days joined to an adjacent closure (Oct 2024 .. Mar 2026):", ", ".join(added.date.dt.strftime("%a %Y-%m-%d")))
print(f"=== test heating season, known room-days; setback value uses tau = {TAU_H:.0f} h ===")
print(summ[cols].to_string(index=False))
print("\n=== recall of true unused days by the length of the true unused run (all rooms) ===")
print(runrec[runrec.family == "all"].pivot(index="predictor", columns="bin", values="recall").loc[PREDICTORS].to_string())
print("\n=== true unused days per run-length bin (all rooms) ===")
print(runrec[(runrec.family == "all") & (runrec.predictor == "oracle")][["bin", "true_unused_days"]].to_string(index=False))
print("\n=== by UT calendar period (all rooms): recall of true unused days / occupied-on-setback days ===")
pa = perrec[perrec.family == "all"]
print(pa[pa.predictor == "oracle"][["period", "room_days", "true_unused_days"]].to_string(index=False))
print(pa.pivot(index="predictor", columns="period", values="recall").loc[PREDICTORS].to_string())
print(pa.pivot(index="predictor", columns="period", values="occupied_on_setback_days").loc[PREDICTORS].to_string())
print(f"\nwritten: s06_day_predictions.csv, s06_room_scores.csv, s06_summary.csv, s06_run_recall.csv, "
      f"s06_period_recall.csv in {OUT}")

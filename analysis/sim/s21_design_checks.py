"""Design checks s21 (2026-11-30): quantify three system-design choices on real data before updating v4 docs.

1. Node quiet-mode heartbeat trade-off (HB_QUIET_H = 1 h vs 2 h vs 3 h on B4-reactive 30 min / 30 min):
   Tests whether keeping a 1-hour heartbeat during quiet mode eliminates the 3-hour dead-sensor / unknown-hour
   clash with almost no extra radio cost. (Guard G1: HB=3 h matches b04_summary.csv identically.)
2. Wilson adaptive k step-down ('wilson' vs 'wilson_bidir' 42-day upper<=10% vs 'wilson_bidir_0ret' 28-day 0 returns):
   Tested on BOTH 2024-25 (data replay as s19c; Guard G2 matches s19c wilson) AND 2025-26 (hourly simulation on
   VT10_unified + VT10; Guard G3 matches s20b).
3. Weather forecast safety buffer (-2 C / -3 C on T_out inside lead_hours warm-up calculation):
   Tested on 2025-26 VT10_unified under (a) exact weather (cost of the safety buffer in saving % and cold hours)
   and (b) a +2 C warm-biased forecast error (proving the buffer protects comfort when the forecast is too optimistic).

Read-only on data/; writes compact tables to analysis/sim/out/s21/.
"""
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from plant import lead_hours, recovery_step, setback_step  # noqa: E402
from timeout_rule import timeout_hours  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

ROOT = Path(r"C:\InternshipUT")
OUT = ROOT / "analysis/sim/out"
DIR19 = OUT / "s19"
DIR20 = OUT / "s20"
DIR = OUT / "s21"
DIR.mkdir(exist_ok=True)

# ================================================================ CHECK 1: Quiet heartbeat 1h vs 2h vs 3h (b04)
print("=== CHECK 1: B4-reactive (30 min empty -> 30 min reads) with HB_QUIET_H = 1 h vs 2 h vs 3 h ===", flush=True)
con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
df_msg = con.execute(f"""
    SELECT m.sensor, m.family, epoch(m.ts_utc) AS t, CAST(m.ts_local AS DATE) AS d_local,
           m.msg_type = 'climate' AS is_climate, m.temp_c, CAST(m.rh AS DOUBLE) AS rh,
           m.motion, m.presence, (m.family = 'Elsys' AND s.n_presence > 0) AS uses_presence
    FROM '{ROOT / "data/clean/messages.parquet"}' m
    JOIN '{ROOT / "data/clean/sensors.parquet"}' s USING (sensor)
    WHERE m.split = 'test' AND m.family IN ('Elsys', 'RN2483')
    ORDER BY m.sensor, m.ts_utc, m.line_no
""").df()
con.close()

TEMP_DB, RH_DB, HB_NORMAL_S, SLOT_S, MAX_GAP_S = 0.2, 2.0, 3600, 300, 3600


def node_occ(t, motion, presence, uses_presence):
    occ = np.zeros(len(t), dtype=bool)
    if uses_presence:
        last = False
        for i in range(len(t)):
            if not np.isnan(presence[i]):
                last = presence[i] >= 1
            occ[i] = last
    else:
        last_slot = -10**12
        for i in range(len(t)):
            slot = int(t[i] // SLOT_S)
            if motion[i] > 0:
                last_slot = slot
            occ[i] = last_slot >= slot - 1
    return occ


def replay_hb(t, temp, rh, is_clim, occ, hb_quiet_h):
    n = len(t)
    sent = np.zeros(n, bool)
    read = np.zeros(n, bool)
    rx_t = np.full(n, np.nan)
    node_t = node_h = np.nan
    last_read = -1e18
    lt = None
    ltemp = lrh = np.nan
    locc = None
    hb_q = hb_quiet_h * 3600
    last_occ_t = t[0] if n else 0.0
    for i in range(n):
        ti, oi = t[i], occ[i]
        if oi:
            last_occ_t = ti
        q = (not oi) and (ti - last_occ_t >= 1800.0)
        if is_clim[i] and not np.isnan(temp[i]) and (not q or ti - last_read >= 1800.0):
            read[i] = True
            last_read = ti
            node_t = temp[i]
            if not np.isnan(rh[i]):
                node_h = rh[i]
        hb = hb_q if q else HB_NORMAL_S
        if lt is None or np.isnan(ltemp):
            s = True
        else:
            s = (oi != locc or ti - lt >= hb or (read[i] and (
                abs(node_t - ltemp) >= TEMP_DB or (not np.isnan(node_h) and not np.isnan(lrh) and abs(node_h - lrh) >= RH_DB)
            )))
        if s:
            sent[i] = True
            lt, ltemp, lrh, locc = ti, node_t, node_h, oi
        rx_t[i] = ltemp
    return sent, read, rx_t


hb_acc = {h: {"reads": 0, "msgs": 0, "rd": 0, "te": []} for h in (1, 2, 3)}
for sensor, g in df_msg.groupby("sensor", sort=False):
    t = g.t.to_numpy(float)
    temp_true = g.temp_c.to_numpy(float)
    rh_true = g.rh.to_numpy(float)
    is_clim = g.is_climate.to_numpy(bool)
    occ = node_occ(t, g.motion.to_numpy(float), g.presence.to_numpy(float), bool(g.uses_presence.iloc[0]))
    rd = g.d_local.nunique()
    ev = is_clim & ~np.isnan(temp_true)
    for h in (1, 2, 3):
        sent, read, rx_t = replay_hb(t, temp_true, rh_true, is_clim, occ, h)
        te = np.abs(temp_true - rx_t)[ev]
        hb_acc[h]["reads"] += int(read.sum())
        hb_acc[h]["msgs"] += int(sent.sum())
        hb_acc[h]["rd"] += rd
        hb_acc[h]["te"].append(te[~np.isnan(te)])

b01 = pd.read_csv(ROOT / "analysis/baseline/out/b01_summary.csv")
b0_m = float(b01[(b01.family == "all") & (b01.policy == "B0")].msgs_per_room_day.iloc[0])
b2_r = float(b01[(b01.family == "all") & (b01.policy == "B2")].reads_per_room_day.iloc[0])
b04_ref = pd.read_csv(ROOT / "analysis/baseline/out/b04_summary.csv")
b04_row = b04_ref[(b04_ref.family == "all") & (b04_ref.config == "B4-reactive")].iloc[0]

hb_rows = []
for h in (1, 2, 3):
    a = hb_acc[h]
    te = np.concatenate(a["te"])
    r_rd = a["reads"] / a["rd"]
    m_rd = a["msgs"] / a["rd"]
    hb_rows.append({
        "hb_quiet_h": h,
        "reads_per_day": round(r_rd, 1),
        "reads_vs_B2_%": round(100 * r_rd / b2_r, 1),
        "msgs_per_day": round(m_rd, 1),
        "msgs_vs_B0_%": round(100 * m_rd / b0_m, 1),
        "temp_MAE": round(float(te.mean()), 3),
        "temp_p99": round(float(np.quantile(te, 0.99)), 2),
        "max_dead_sensor_delay_h": h,
    })
HB_DF = pd.DataFrame(hb_rows)
HB_DF.to_csv(DIR / "s21_heartbeat_tradeoff.csv", index=False)
g1_hb = HB_DF[HB_DF.hb_quiet_h == 3].iloc[0]
print(f"G1 HB=3h vs b04_summary: reads {g1_hb.reads_per_day} vs {b04_row.reads_per_room_day}, msgs {g1_hb.msgs_per_day} vs {b04_row.msgs_per_room_day}")
if abs(g1_hb.reads_per_day - b04_row.reads_per_room_day) > 0.1 or abs(g1_hb.msgs_per_day - b04_row.msgs_per_room_day) > 0.1:
    raise SystemExit("STOP (G1): HB=3h does not match b04")
print(HB_DF.to_string(index=False))

# ================================================================ CHECK 2: Wilson bidirectional step-down (2024-25 replay)
print("\n=== CHECK 2A: Wilson step-down on 2024-25 (data replay, as s19c) ===", flush=True)
H24 = pd.read_parquet(DIR19 / "s19a_hourly_occupancy.parquet")
H24["local_date"] = pd.to_datetime(H24.local_date)
H24 = H24[H24.local_date.between("2024-10-01", "2025-03-31")].sort_values(["room_id", "hour_utc"]).reset_index(drop=True)
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
light = pd.read_csv(OUT / "s18/s18a_check_light_rooms.csv")[["room_id", "verdict"]]
G = pd.DataFrame({"room_id": H24.room_id.unique()}).merge(flags, on="room_id", how="left").merge(light, on="room_id", how="left")
G["flag_always_occupied"] = G.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
G["room_group"] = np.select([G.flag_always_occupied, G.verdict.isin(["lit", "too_few"]), G.verdict.notna()],
                            ["flagged", "confirmed", "unconfirmed"], default="no_light_check")
GROUP = G.set_index("room_id").room_group


def hours_sb(mask, stay_on, stay_known, day):
    stop = mask & (stay_on | ~stay_known)
    after = pd.Series(stop).groupby(day).cummax().to_numpy(bool)
    return pd.Series(mask & ~after).groupby(day).sum()


RULES = {"fixed": None, "wilson": "wilson", "wilson_bidir_42d": "wilson_bidir", "wilson_bidir_0ret": "wilson_bidir_0ret"}
ev_rows, chg_rows = [], []
for room, g in H24.groupby("room_id", sort=False):
    dates = g.local_date.to_numpy()
    hours = g.local_hour.to_numpy()
    stay_on = g.occ_15min.fillna(False).to_numpy(bool)
    stay_known = g.occ_15min.notna().to_numpy(bool)
    any_known = g.occ_any.notna().to_numpy(bool)
    any_on = g.occ_any.fillna(True).to_numpy(bool)
    day, uniq = pd.factorize(dates)
    day_index = pd.Index(uniq)
    used = pd.Series(stay_on & (hours >= 5)).groupby(day).transform("max").to_numpy(bool)
    for name, rule in RULES.items():
        mask, ev, chg = timeout_hours(room, name, dates, hours, used, any_known, any_on, stay_on, stay_known, 1, 17, rule)
        hs = hours_sb(mask, stay_on, stay_known, day).to_numpy()
        ev = pd.DataFrame(ev)
        ev["hours_set_back"] = hs[day_index.get_indexer(ev.local_date)]
        ev_rows.append(ev)
        chg_rows.extend(chg)
E24 = pd.concat(ev_rows, ignore_index=True)
E24["room_group"] = E24.room_id.map(GROUP)
C24 = pd.DataFrame(chg_rows, columns=["room_id", "setting", "monday", "k_from", "k_to", "fired_known_days", "return_rate_pct", "wilson_lower_pct"])
C24["room_group"] = C24.room_id.map(GROUP)


def sum_ev(e):
    fk = e[e.fired & ~e.unknown_after]
    return pd.Series({"fired_pct": 100 * e.fired.mean(), "return_rate_pct": 100 * fk.returned.mean() if len(fk) else np.nan,
                      "hours_set_back": e.hours_set_back.mean()})


S24 = E24[E24.room_group.isin(["confirmed", "unconfirmed"])].groupby(["room_group", "setting"]).apply(sum_ev, include_groups=False)
up = C24[C24.k_to > C24.k_from].groupby(["room_group", "setting"]).size().rename("raises")
dn = C24[C24.k_to < C24.k_from].groupby(["room_group", "setting"]).size().rename("lowers")
S24 = S24.join(up).join(dn).fillna({"raises": 0, "lowers": 0}).reset_index()
S24.round(2).to_csv(DIR / "s21_wilson_2024_25.csv", index=False)
print(S24.round(2).to_string(index=False))

# ================================================================ CHECK 2B & CHECK 3: 2025-26 hourly simulation
print("\n=== CHECK 2B & 3: 2025-26 simulation (Wilson step-down + Weather forecast buffer, 72 main rooms, central tau) ===", flush=True)
FLOOR_C, TOL_C, MIN_EMPTY_H, LONG_H = 16.0, 0.5, 2, 24
prm = pd.read_csv(OUT / "s08_room_params.csv").set_index("room_id")
con2 = duckdb.connect()
s0 = con2.execute(f"SELECT * FROM '{OUT / 's08_s0_hourly.parquet'}' ORDER BY room_id, hour_utc").df()
con2.close()
s0["local_date"] = pd.to_datetime(s0.local_date)
pred = pd.read_csv(OUT / "s06_day_predictions.csv", parse_dates=["local_date"])
pred = pred[pred.split == "test"].copy()
P18 = pd.read_csv(OUT / "s18/s18_test_predictions.csv", parse_dates=["local_date"])
pred = pred.merge(P18[["room_id", "local_date", "A_rule_90"]], on=["room_id", "local_date"], how="left")
pred["arr_A_rule_90"] = pred.A_rule_90.where(pred.A_rule_90.notna(), pred.C2_closure_blocks_arr)


def day_plans(rp):
    p3 = rp["P3_rolling_8wk_arr"]
    unknown = rp["C2_closure_blocks_used"].isna()
    arr = rp["arr_A_rule_90"].where(rp["arr_A_rule_90"].notna(), p3).where(~unknown, p3)
    used = rp["C2_closure_blocks_used"].where(~unknown, True).astype(bool)
    return pd.DataFrame({"used": used.to_numpy(bool), "arr": arr.to_numpy(float)}, index=rp.index)


def take(values, idx, missing):
    if len(values) == 0:
        return np.full(len(idx), missing)
    return np.where(idx >= 0, values[np.maximum(idx, 0)], missing)


def hourly_empty(dates, hours, plan):
    idx = plan.index.get_indexer(pd.DatetimeIndex(dates))
    has = idx >= 0
    used = take(plan.used.to_numpy(bool), idx, True)
    arr = take(plan.arr.to_numpy(float), idx, np.nan)
    sb = has & ~used
    early = has & used & np.isfinite(arr) & (hours < np.floor(np.where(np.isfinite(arr), arr, -1)))
    return sb | early, sb


def apply_safeguard(empty, dates, occ):
    day = pd.factorize(dates)[0]
    hit = empty & occ
    after = pd.Series(hit).groupby(day).cummax().to_numpy(bool)
    before = pd.Series(after).groupby(day).shift(fill_value=False).to_numpy(bool)
    return empty & ~after, after & ~before


def simulate_buf(S0, Tout, empty, tau_short, comfort, rate, triggered, forecast_err_c=0.0, safety_buf_c=0.0):
    """Exact s09/s20b plant (central tau), with forecast_Tout = Tout + forecast_err_c - safety_buf_c
    used ONLY inside the controller's lead_hours prediction (actual cooling always uses real Tout)."""
    n = len(S0)
    T1 = S0.copy()
    ok = np.isfinite(S0) & np.isfinite(Tout)
    e = empty & ok
    h = 0
    while h < n:
        if not e[h]:
            h += 1
            continue
        a = h
        while h < n and e[h]:
            h += 1
        b = h
        if b - a < MIN_EMPTY_H:
            continue
        t0 = T1[a - 1] if (a > 0 and np.isfinite(T1[a - 1])) else S0[a]
        tp = t0
        for k in range(a, b):
            tp = setback_step(tp, Tout[k] + forecast_err_c - safety_buf_c, tau_short, FLOOR_C)
        r = max(a, b - lead_hours(tp, comfort, rate, TOL_C))
        if triggered is not None and b < n and triggered[b]:
            r = b
        target = S0[b] if b < n and np.isfinite(S0[b]) else S0[b - 1]
        t = t0
        for k in range(a, r):
            t = min(setback_step(t, Tout[k], tau_short, FLOOR_C), S0[k])
            T1[k] = t
        for k in range(r, b):
            if t > target + 1e-9:
                t = min(setback_step(t, Tout[k], tau_short, FLOOR_C), S0[k])
                T1[k] = t
                continue
            t = recovery_step(t, rate, target)
            T1[k] = t
        k = b
        while k < n and ok[k] and not e[k] and t < S0[k] - 1e-9:
            t = recovery_step(t, rate, S0[k])
            T1[k] = t
            if t >= S0[k] - 1e-9:
                break
            k += 1
    return T1


def noshow_17k1(dates, hours, heat, arr_slots, any_known, any_on, stay_on):
    mask = np.zeros(len(dates), dtype=bool)
    day = pd.factorize(dates)[0]
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(dates)]
    for s, e in zip(starts, ends):
        if not heat[s]:
            continue
        lh, ak, ao, so = hours[s:e], any_known[s:e], any_on[s:e], stay_on[s:e]
        seen5 = np.cumsum(so & (lh >= 5)) > 0
        run = np.zeros(len(lh), int)
        for i in range(len(lh)):
            if ak[i] and not ao[i]:
                run[i] = (run[i - 1] if i else 0) + 1
        av = arr_slots[s]
        cutoff = max(17, int(np.floor(av)) + 1) if np.isfinite(av) else 17
        ok = (~seen5[:-1]) & (run[:-1] >= 1) & (lh[1:] >= cutoff)
        if ok.any():
            mask[s + int(np.argmax(ok)) + 1:e] = True
    return mask


# Scenarios: (label, adaptive_rule, unified, forecast_err_c, safety_buf_c)
SCENARIOS = [
    ("VT10_fixed (check)",                None,                False, 0.0, 0.0),
    ("VT10_wilson_up_only",               "wilson",            False, 0.0, 0.0),
    ("VT10_wilson_bidir_42d",             "wilson_bidir",      False, 0.0, 0.0),
    ("VT10_wilson_bidir_0ret",            "wilson_bidir_0ret", False, 0.0, 0.0),
    ("VT10_unified_fixed (check)",        None,                True,  0.0, 0.0),
    ("VT10_unified_wilson_up_only",       "wilson",            True,  0.0, 0.0),
    ("VT10_unified_wilson_bidir_42d",     "wilson_bidir",      True,  0.0, 0.0),
    ("VT10_unified_wilson_bidir_0ret",    "wilson_bidir_0ret", True,  0.0, 0.0),
    ("VT10_unified + buf -2C (exact Wx)", None,                True,  0.0, 2.0),
    ("VT10_unified + buf -3C (exact Wx)", None,                True,  0.0, 3.0),
    ("VT10_unified (Wx +2C too warm, no buf)", None,           True,  2.0, 0.0),
    ("VT10_unified (Wx +2C too warm, buf -2C)", None,          True,  2.0, 2.0),
    ("VT10_unified (Wx +4C too warm, no buf)", None,           True,  4.0, 0.0),
    ("VT10_unified (Wx +4C too warm, buf -2C)", None,          True,  4.0, 2.0),
]

flag_set = set(flags.loc[flags.flag_always_occupied, "room_id"])
sim_rows, chg25 = [], []
for room, g in s0.groupby("room_id", sort=False):
    if room not in prm.index or room in flag_set:
        continue
    pr = prm.loc[room]
    S0 = g.temp_s0_c.to_numpy(float)
    Tout = g.temp_out_c.to_numpy(float)
    meas = (g.s0_source == "measured").to_numpy()
    thr = pr.comfort_c - TOL_C
    dates = g.local_date.to_numpy()
    hours = g.local_hour.to_numpy()
    rp = pred[pred.room_id == room].set_index("local_date")
    ci = rp.index.get_indexer(pd.DatetimeIndex(dates))
    gap0 = np.where(meas, S0 - Tout, 0.0)
    occ15 = g.occ_15min.fillna(False).to_numpy(bool)
    occ15_known = g.occ_15min.notna().to_numpy(bool)
    any_known = g.occ_any.notna().to_numpy(bool)
    any_on = g.occ_any.fillna(True).to_numpy(bool)

    plan = day_plans(rp)
    base_empty, sb_day = hourly_empty(dates, hours, plan)
    base_empty, base_trig = apply_safeguard(base_empty, dates, occ15)
    heat = (ci >= 0) & ~sb_day
    arr_slots = take(plan.arr.to_numpy(float), ci, np.nan)
    ns_mask = noshow_17k1(dates, hours, heat, arr_slots, any_known, any_on, occ15)
    rearm_mask, _, _ = timeout_hours(room, "rearm", dates, hours, sb_day, any_known, any_on, occ15, occ15_known, 1, 17, None)

    vt_cache = {}
    for ad in (None, "wilson", "wilson_bidir", "wilson_bidir_0ret"):
        m, ev, ch = timeout_hours(room, str(ad), dates, hours, heat, any_known, any_on, occ15, occ15_known, 1, 17, ad)
        vt_cache[ad] = (m, ev, ch)
        for c in ch:
            c["rule"] = str(ad)
            chg25.append(c)

    for label, ad, uni, ferr, sbuf in SCENARIOS:
        vt_m, _, _ = vt_cache[ad]
        extra_m = (vt_m | ns_mask | rearm_mask) if uni else vt_m
        t_eff = extra_m & ~base_empty
        t_eff, trig2 = apply_safeguard(t_eff, dates, occ15)
        empty = base_empty | t_eff
        trig = base_trig | trig2
        T1 = simulate_buf(S0, Tout, empty, pr.tau_cons_h, pr.comfort_c, pr.rate_c_per_h, trig, ferr, sbuf)
        gap1 = np.where(meas, T1 - Tout, 0.0)
        occ = occ15 & meas
        extra = occ & (T1 < thr) & ~(S0 < thr)
        sim_rows.append({
            "scenario": label, "room_id": room, "gap_s0": gap0.sum(), "gap_s1": gap1.sum(),
            "cold_h": int(extra.sum()),
            "deg_h": float((np.maximum(0, thr - T1) - np.maximum(0, thr - S0))[occ].sum()),
        })

SR = pd.DataFrame(sim_rows).groupby("scenario", sort=False).agg(
    gap_s0=("gap_s0", "sum"), gap_s1=("gap_s1", "sum"), cold_h=("cold_h", "sum"), deg_h=("deg_h", "sum")
).reset_index()
SR["saving_pct"] = 100 * (1 - SR.gap_s1 / SR.gap_s0)

# Count k raises & lowers on 2025-26 main 72 rooms
C25 = pd.DataFrame(chg25)
if len(C25):
    k_stats = C25.groupby("rule").agg(
        raises=("k_to", lambda s: int((s > C25.loc[s.index, "k_from"]).sum())),
        lowers=("k_to", lambda s: int((s < C25.loc[s.index, "k_from"]).sum())),
        rooms_changed=("room_id", "nunique"),
    )
    print("\n2025-26 k changes (main 72 rooms):")
    print(k_stats.to_string())

# Guard check vs s20b
s20b = pd.read_csv(DIR20 / "s20b_summary_split.csv")
s20_uni = s20b[(s20b.group == "main_unflagged") & (s20b.planner == "C2+A_rule_90+VT10_unified_sg") & (s20b.tau_case == "central")].iloc[0]
my_uni = SR[SR.scenario == "VT10_unified_fixed (check)"].iloc[0]
print(f"\nG3 check vs s20b VT10_unified: saving {my_uni.saving_pct:.3f}% vs {s20_uni.saving_pct:.3f}%, cold_h {my_uni.cold_h} vs {s20_uni.occ_on_setback_h}")
if abs(my_uni.saving_pct - s20_uni.saving_pct) > 0.002 or my_uni.cold_h != s20_uni.occ_on_setback_h:
    raise SystemExit("STOP (G3): does not reproduce s20b")

SR[["scenario", "saving_pct", "cold_h", "deg_h"]].round(3).to_csv(DIR / "s21_sim_checks.csv", index=False)
print("\n=== 2025-26 SIMULATION CHECKS (72 main rooms, central tau, 16 C floor) ===")
print(SR[["scenario", "saving_pct", "cold_h", "deg_h"]].round(3).to_string(index=False))
sys.stdout.flush()
os._exit(0)

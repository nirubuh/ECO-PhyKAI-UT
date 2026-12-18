"""Vacancy-timeout rule (s19), shared by s19b_simulate_timeout.py and s19c_adaptive_check.py (2026-11-26).

timeout_day()   one heat day -> does the timeout fire, where, was there a return. Same logic as s19a's replay()
                (unit-checked equal on 300 random days x 15 settings).
timeout_hours() a room's hours -> timeout setback mask, per-day events and (adaptive) k changes.
Adaptive rules (checked every Monday on the fired days with known evenings in the last 28 days before that Monday,
only days under the room's CURRENT k; at least MIN_FIRED such days; k + 1 h up to K_MAX, never down):
    "share"   (s19b v1, fixed before the test run) raise if the return share > TARGET
    "wilson"  (post-hoc fix, 2026-11-26, after the s19b test showed "share" reacts to single returns) raise only if
              the one-sided 95 % Wilson lower bound of the return rate > TARGET (above target with confidence)
"""
import numpy as np
import pandas as pd

WINDOW_D, MIN_FIRED, TARGET, K_MAX = 28, 5, 0.10, 4
DOWN_WINDOW_D, DOWN_MIN_FIRED = 42, 10
Z_ONE_SIDED_95 = 1.645


def wilson_lower(returns, n, z=Z_ONE_SIDED_95):
    """Lower bound of the Wilson score interval for a share returns / n."""
    if n == 0:
        return 0.0
    p = returns / n
    centre = p + z * z / (2 * n)
    spread = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - spread) / (1 + z * z / n)


def wilson_upper(returns, n, z=Z_ONE_SIDED_95):
    """Upper bound of the Wilson score interval for a share returns / n."""
    if n == 0:
        return 1.0
    p = returns / n
    centre = p + z * z / (2 * n)
    spread = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre + spread) / (1 + z * z / n)


def should_raise(window_returns, rule):
    """window_returns: list of True / False (return on a fired day with a known evening)."""
    n = len(window_returns)
    if n < MIN_FIRED:
        return False
    if rule == "share":
        return np.mean(window_returns) > TARGET
    if rule in ("wilson", "wilson_bidir", "wilson_bidir_0ret"):
        return wilson_lower(sum(window_returns), n) > TARGET
    raise ValueError(f"unknown adaptive rule {rule}")


def should_lower(window_returns, rule):
    """Conservative step-down check when k > k0:
      - 'wilson_bidir'      : >= 10 fired days in last 42 days AND 95 % Wilson upper bound <= TARGET (10 %)
      - 'wilson_bidir_0ret' : >= 10 fired days in last 28 days AND 0 returns"""
    n = len(window_returns)
    if n < DOWN_MIN_FIRED:
        return False
    if rule == "wilson_bidir":
        return wilson_upper(sum(window_returns), n) <= TARGET
    if rule == "wilson_bidir_0ret":
        return sum(window_returns) == 0
    return False


def timeout_day(lh, any_known, any_on, stay_on, stay_known, k, h0):
    """One heat day (hours in UTC order) -> (fired, first setback position or -1, returned, unknown_after).
    Fires at the end of position i if a stay at or before i, >= k known empty hours ending at i, and the next hour's
    local hour >= h0."""
    n = len(lh)
    seen = np.cumsum(stay_on) > 0
    run = np.zeros(n, int)
    for i in range(n):
        if any_known[i] and not any_on[i]:
            run[i] = (run[i - 1] if i else 0) + 1
    ok = seen[:-1] & (run[:-1] >= k) & (lh[1:] >= h0)
    if not ok.any():
        return False, -1, False, False
    f = int(np.argmax(ok)) + 1
    ret_pos = np.flatnonzero(stay_on[f:])
    unk_pos = np.flatnonzero(~stay_known[f:])
    first_ret = ret_pos[0] if len(ret_pos) else np.inf
    first_unk = unk_pos[0] if len(unk_pos) else np.inf
    return True, f, bool(first_ret < first_unk), bool(first_unk < first_ret)


def timeout_hours(room, setting, dates, hours, heat, any_known, any_on, stay_on, stay_known, k0, h0, adaptive=None):
    """Per hour: True from the timeout's first setback hour to the end of that local day (heat days only).
    adaptive: None (fixed k), "share" or "wilson". Returns the mask, the day events and the k changes."""
    mask = np.zeros(len(dates), dtype=bool)
    day = pd.factorize(dates)[0]
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(dates)]
    k, hist, events, changes = k0, [], [], []
    for s, e in zip(starts, ends):
        d = pd.Timestamp(dates[s])
        if adaptive and d.weekday() == 0:          # Monday: look at strictly prior days under current k
            w = [rt for (dd, fk, rt) in hist if d - pd.Timedelta(days=WINDOW_D) <= dd < d and fk]
            if k < K_MAX and should_raise(w, adaptive):
                changes.append({"room_id": room, "setting": setting, "monday": d, "k_from": k, "k_to": k + 1,
                                "fired_known_days": len(w), "return_rate_pct": 100 * np.mean(w),
                                "wilson_lower_pct": 100 * wilson_lower(sum(w), len(w))})
                k += 1
                hist = []                          # only days under the room's CURRENT k count after a change
            elif k > k0 and adaptive in ("wilson_bidir", "wilson_bidir_0ret"):
                dw = DOWN_WINDOW_D if adaptive == "wilson_bidir" else WINDOW_D
                wd = [rt for (dd, fk, rt) in hist if d - pd.Timedelta(days=dw) <= dd < d and fk]
                if should_lower(wd, adaptive):
                    changes.append({"room_id": room, "setting": setting, "monday": d, "k_from": k, "k_to": k - 1,
                                    "fired_known_days": len(wd), "return_rate_pct": 100 * np.mean(wd),
                                    "wilson_lower_pct": 100 * wilson_lower(sum(wd), len(wd))})
                    k -= 1
                    hist = []
        if not heat[s]:
            continue
        fired, f, ret, unk = timeout_day(hours[s:e], any_known[s:e], any_on[s:e], stay_on[s:e], stay_known[s:e], k, h0)
        if fired:
            mask[s + f:e] = True
        hist.append((d, fired and not unk, ret))
        events.append({"room_id": room, "setting": setting, "local_date": d, "k": k, "H0": h0, "fired": fired,
                       "fire_hour": int(hours[s + f]) if fired else np.nan, "returned": ret, "unknown_after": unk})
    return mask, events, changes


def timeout_day_unified(lh, any_known, any_on, stay_on, stay_known, k, h0, is_heat_day, arr_h=np.nan):
    """v4 unified evening timeout (s20 + s21) on ANY currently heated room:
      - On a planned heat day (is_heat_day=True): fires at end of position i if >= k consecutive known-empty hours
        ending at i AND next hour >= max(h0, floor(arr_h)+1) (no prior stay required -> catches used days + no-shows).
      - On a planned setback day (is_heat_day=False): fires only after a 15-min stay triggered the safeguard earlier
        that day (seen=True), >= k known-empty hours ending at i, AND next hour >= h0 (rearm_VT).
    Returns (fired, first setback position or -1, returned, unknown_after, had_prior_stay)."""
    n = len(lh)
    seen = np.cumsum(stay_on) > 0
    run = np.zeros(n, int)
    for i in range(n):
        if any_known[i] and not any_on[i]:
            run[i] = (run[i - 1] if i else 0) + 1
    if is_heat_day:
        cutoff = max(h0, int(np.floor(arr_h)) + 1) if np.isfinite(arr_h) else h0
        ok = (run[:-1] >= k) & (lh[1:] >= cutoff)
    else:
        ok = seen[:-1] & (run[:-1] >= k) & (lh[1:] >= h0)
    if not ok.any():
        return False, -1, False, False, bool(seen[-1]) if n else False
    f = int(np.argmax(ok)) + 1
    ret_pos = np.flatnonzero(stay_on[f:])
    unk_pos = np.flatnonzero(~stay_known[f:])
    first_ret = ret_pos[0] if len(ret_pos) else np.inf
    first_unk = unk_pos[0] if len(unk_pos) else np.inf
    return True, f, bool(first_ret < first_unk), bool(first_unk < first_ret), bool(seen[f - 1])


def timeout_hours_unified(room, setting, dates, hours, has_plan, is_heat, arr_hour, any_known, any_on,
                          stay_on, stay_known, k0=1, h0=17, adaptive="wilson_bidir"):
    """v4 unified evening timeout across all planned days (heat + setback) with optional bidirectional Wilson k.
    Adaptive k updates on Mondays using fired used heat-days (matching s19c / s21 stability calibration),
    and applies the room's current k uniformly after h0 (17:00).
    Returns (mask, events, k_changes)."""
    mask = np.zeros(len(dates), dtype=bool)
    day = pd.factorize(dates)[0]
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    ends = np.r_[starts[1:], len(dates)]
    k, hist, events, changes = k0, [], [], []
    for s, e in zip(starts, ends):
        d = pd.Timestamp(dates[s])
        if adaptive and d.weekday() == 0:
            w = [rt for (dd, fk, rt) in hist if d - pd.Timedelta(days=WINDOW_D) <= dd < d and fk]
            if k < K_MAX and should_raise(w, adaptive):
                changes.append({"room_id": room, "setting": setting, "monday": d, "k_from": k, "k_to": k + 1,
                                "fired_known_days": len(w), "return_rate_pct": 100 * np.mean(w),
                                "wilson_lower_pct": 100 * wilson_lower(sum(w), len(w))})
                k += 1
                hist = []
            elif k > k0 and adaptive in ("wilson_bidir", "wilson_bidir_0ret"):
                dw = DOWN_WINDOW_D if adaptive == "wilson_bidir" else WINDOW_D
                wd = [rt for (dd, fk, rt) in hist if d - pd.Timedelta(days=dw) <= dd < d and fk]
                if should_lower(wd, adaptive):
                    changes.append({"room_id": room, "setting": setting, "monday": d, "k_from": k, "k_to": k - 1,
                                    "fired_known_days": len(wd), "return_rate_pct": 100 * np.mean(wd),
                                    "wilson_lower_pct": 100 * wilson_lower(sum(wd), len(wd))})
                    k -= 1
                    hist = []
        if not has_plan[s]:
            continue
        heat_day = bool(is_heat[s])
        fired, f, ret, unk, had_stay = timeout_day_unified(
            hours[s:e], any_known[s:e], any_on[s:e], stay_on[s:e], stay_known[s:e],
            k, h0, heat_day, float(arr_hour[s]),
        )
        if fired:
            mask[s + f:e] = True
        # Track adaptive return history on heat days with a prior stay (exact s19c / s21 rule)
        if heat_day and had_stay:
            hist.append((d, fired and not unk, ret))
        events.append({"room_id": room, "setting": setting, "local_date": d, "heat_day": heat_day, "k": k, "H0": h0,
                       "fired": fired, "fire_hour": int(hours[s + f]) if fired else np.nan,
                       "returned": ret, "unknown_after": unk, "had_prior_stay": had_stay})
    return mask, events, changes

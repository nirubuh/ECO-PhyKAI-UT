"""Step s19a (2026-11-25, user request): tune the vacancy timeout on the 2024-25 season (data only, no simulation).
Design: analysis/sim/DESIGN-vacancy-timeout.md (user decisions: timeout only; return-rate target; rule arrival).

The timeout (heat days, on-line, no look-ahead): at the end of local hour h it FIRES if
    - the room has had a 15-min stay earlier that day (occ_15min true in some hour <= h),
    - the next hour h+1 is at or after H0 (the earliest timeout hour),
    - the last k hours h-k+1 .. h are all KNOWN and have no occupied 5-min slot at all (occ_any false);
      an unknown hour resets the count (no data, no setback).
Then the hours from h+1 to midnight are set back. A 15-min stay after that is a RETURN: the safeguard re-heats from
that hour on (as in the plant). Hours are walked in UTC order per local day, so DST days (23 / 25 h) need no care.

1. Hourly occupancy, 2024-08 -> 2026-03: sections 1a-1c and day_table are COPIED UNCHANGED from
   s18a_departure_history.py (s18a does not save the hourly table). Saved to out/s19/s19a_hourly_occupancy.parquet
   for s19b.
   G1  day_table() on this table must give s18a_departure_history.csv exactly (departure_h, used_after_5,
       last_stay_h, n_hours_known) for every room-day; otherwise the run stops.
   Also reported (not changed): hours with occ_15min true but occ_any false (should be 0).
2. Tuning days: used days (used_after_5, as s18) in the heating months 2024-10-01 .. 2025-03-31.
   Choice on the CONFIRMED rooms only (D3: main rooms with light verdict lit / too_few; grouping copied from s18).
   Unconfirmed, flagged and no-light-check rooms are printed for information only.
3. Grid k = 1, 2, 3 empty hours x H0 = 12, 14, 16, 17, 18 h. Per setting and room group:
    fired_pct          share of used days on which the timeout fires
    return_rate_pct    share of fired days with a 15-min stay after the timeout, among fired days whose hours after
                       the timeout are all known (fired days with an unknown hour after it: counted, reported apart)
    hours_set_back     mean hours set back per used day (0 on days without firing): from the first setback hour up to
                       the return hour (the safeguard re-heats there), or to the first unknown hour, or to midnight
    fire_hour_median   median first setback hour on fired days
   For scale: the oracle evening = 23 - departure_h per used day with a known departure (hours after the true last
   stay; what s17's oracle departure sets back).
4. Choice (fixed before the result; stability rule added by the user 2026-11-25 before any run):
   a setting is ELIGIBLE for a target if its return_rate_pct <= TARGET on the whole season AND in each half
   (H1 = 2024-10-01 .. 2024-12-31, H2 = 2025-01-01 .. 2025-03-31), so a setting that is only good on average is
   rejected. Among eligible settings: the most hours_set_back (whole season); ties: larger k, then later H0.
   TARGET 10 % (main, VT10) and 5 % (second, VT05). If no setting is eligible, the setting with the lowest WORSE-half
   return rate is taken and marked 'target not reached in both halves'.
5. Spread over rooms (report only, does not change the choice): for each chosen setting, the per-room return rate
   on the confirmed rooms with >= MIN_ROOM_FIRED fired days (known evenings), and the share of those rooms above
   20 %.
Outputs (out/s19/): s19a_hourly_occupancy.parquet, s19a_grid.csv (whole season + halves), s19a_choice.csv,
                    s19a_room_spread.csv
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR18 = OUT / "s18"
DIR = OUT / "s19"
DIR.mkdir(exist_ok=True)
START, END = "2024-08-01", "2026-03-04"          # local dates (as s18a)
TUNE_FROM, TUNE_TO = "2024-10-01", "2025-03-31"  # 2024-25 heating months (train season only)
MIN_STAY_SLOTS = 3
FAMILIES = "('Elsys', 'RN2483')"
K_GRID = [1, 2, 3]
H0_GRID = [12, 14, 16, 17, 18]
TARGETS = {"VT10": 10.0, "VT05": 5.0}
HALVES = {"H1": ("2024-10-01", "2024-12-31"), "H2": ("2025-01-01", "2025-03-31")}
MIN_ROOM_FIRED = 10
ROOM_HIGH_PCT = 20.0

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
smap = pd.read_csv("data/derived/sensor_map.csv", usecols=["sensor", "room_id"])
con.register("smap", smap)
rooms = pd.read_csv(OUT / "s08_room_params.csv", usecols=["room_id", "family"])

# ================================================================ 1. copied unchanged from s18a (1a, 1b, 1c)
# ---------------------------------------------------------------- 1a. occ_any per room-hour (as s08)
h = con.execute(f"""
    SELECT COALESCE(m.room_id, h.sensor) AS room_id, h.hour_utc, o.any_occupied
    FROM 'data/clean/sensor_hourly.parquet' h
    LEFT JOIN 'data/derived/occupancy_hourly.parquet' o USING (sensor, hour_utc)
    LEFT JOIN smap m ON m.sensor = h.sensor
    WHERE h.family IN {FAMILIES}
""").df()
h["hour_utc"] = pd.to_datetime(h.hour_utc, utc=True)
if h.duplicated(["room_id", "hour_utc"]).any():
    raise SystemExit("STOP: more than one sensor row per room-hour (s08 assumes one sensor per room)")

# ---------------------------------------------------------------- 1b. 15-min stays from the 5-min occupancy (as s08)
stay = con.execute(f"""
    WITH o AS (
        SELECT o.sensor, COALESCE(m.room_id, o.sensor) AS room_id, o.slot_utc,
               COALESCE(o.occupied, FALSE) AS on_
        FROM 'data/derived/occupancy_5min.parquet' o
        LEFT JOIN smap m ON m.sensor = o.sensor
        WHERE o.family IN {FAMILIES}
    ), r AS (
        SELECT *, CASE WHEN lag(on_) OVER w IS NULL OR lag(on_) OVER w <> on_
                         OR epoch(slot_utc - lag(slot_utc) OVER w) <> 300 THEN 1 ELSE 0 END AS new_run
        FROM o WINDOW w AS (PARTITION BY sensor ORDER BY slot_utc)
    ), g AS (
        SELECT *, sum(new_run) OVER (PARTITION BY sensor ORDER BY slot_utc ROWS UNBOUNDED PRECEDING) AS run_id FROM r
    ), l AS (
        SELECT *, count(*) OVER (PARTITION BY sensor, run_id) AS run_len FROM g
    )
    SELECT room_id, date_trunc('hour', slot_utc) AS hour_utc, bool_or(on_ AND run_len >= {MIN_STAY_SLOTS}) AS occ_15min
    FROM l GROUP BY room_id, date_trunc('hour', slot_utc)
""").df()
stay["hour_utc"] = pd.to_datetime(stay.hour_utc, utc=True)

# ---------------------------------------------------------------- 1c. full hourly grid per room, local calendar
utc = pd.date_range(pd.Timestamp(START, tz="Europe/Amsterdam").tz_convert("UTC"),
                    pd.Timestamp(END, tz="Europe/Amsterdam").tz_convert("UTC") + pd.Timedelta(hours=23), freq="h")
grid = pd.DataFrame({"hour_utc": utc})
loc = grid.hour_utc.dt.tz_convert("Europe/Amsterdam")
grid["local_date"] = pd.to_datetime(loc.dt.date)
grid["local_hour"] = loc.dt.hour
grid = grid[grid.local_date.between(START, END)]
H = rooms.merge(grid, how="cross")
H = H.merge(h, on=["room_id", "hour_utc"], how="left").merge(stay, on=["room_id", "hour_utc"], how="left")
H["occ_any"] = H.any_occupied.astype("boolean")
H["occ_15min"] = H.occ_15min.astype("boolean")
H.loc[H.occ_any.isna(), "occ_15min"] = pd.NA
H = H.sort_values(["room_id", "hour_utc"]).reset_index(drop=True)
print(f"hourly grid: {H.room_id.nunique()} rooms x {H.hour_utc.nunique():,} hours = {len(H):,} rows; "
      f"occ_15min known {H.occ_15min.notna().mean():.1%}, true {int(H.occ_15min.sum()):,} h")


def day_table(df):
    """Copied unchanged from s18a. df: one room's hours -> one row per day."""
    known = df.occ_15min.notna().to_numpy(bool)
    occ = df.occ_15min.fillna(False).to_numpy(bool)
    hours = df.local_hour.to_numpy()
    d = pd.Series(pd.factorize(df.local_date)[0], index=df.index)
    last = pd.Series(np.where(occ, hours, -1), index=df.index).groupby(d).transform("max").to_numpy()
    unknown_after = pd.Series((last >= 0) & (hours > last) & ~known, index=df.index).groupby(d).transform("max")
    out = pd.DataFrame({"room_id": df.room_id, "local_date": df.local_date, "last": last,
                        "unknown_after": unknown_after.to_numpy(bool), "known": known,
                        "stay_after_5": occ & (hours >= 5)})
    t = out.groupby(["room_id", "local_date"], sort=False).agg(
        n_hours_known=("known", "sum"), last_stay_h=("last", "max"), unknown_after=("unknown_after", "max"),
        used_after_5=("stay_after_5", "max")).reset_index()
    t["last_stay_h"] = t.last_stay_h.where(t.last_stay_h >= 0)
    t["evening_known"] = t.last_stay_h.notna() & ~t.unknown_after
    t["departure_h"] = t.last_stay_h.where(t.evening_known)
    return t.drop(columns="unknown_after")


# ---------------------------------------------------------------- G1: equal to s18a for every room-day
D = pd.concat([day_table(g) for _, g in H.groupby("room_id", sort=False)], ignore_index=True)
ref = pd.read_csv(DIR18 / "s18a_departure_history.csv", parse_dates=["local_date"])
c = ref.merge(D, on=["room_id", "local_date"], how="outer", suffixes=("_s18a", ""), indicator=True)
bad = c._merge != "both"
for col in ["departure_h", "last_stay_h", "n_hours_known"]:
    a, b = c[f"{col}_s18a"], c[col]
    bad |= ~((a.isna() & b.isna()) | (a == b))
bad |= c.used_after_5_s18a.astype(bool) != c.used_after_5.fillna(False).astype(bool)
print(f"\nG1 vs s18a_departure_history ({len(ref):,} room-days): differences {int(bad.sum())}")
if bad.any():
    print(c[bad].head(10).to_string())
    raise SystemExit("STOP (G1): the rebuilt hourly occupancy does not reproduce s18a")
print("G1 passed")
odd = int((H.occ_15min.fillna(False) & ~H.occ_any.fillna(True)).sum())
print(f"hours with a 15-min stay but occ_any false (reported, not changed): {odd}")

H[["room_id", "family", "hour_utc", "local_date", "local_hour", "occ_any", "occ_15min"]].to_parquet(
    DIR / "s19a_hourly_occupancy.parquet", index=False)

# ================================================================ 2. tuning days and room groups (as s18)
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
light = pd.read_csv(DIR18 / "s18a_check_light_rooms.csv")[["room_id", "verdict"]]
G = rooms[["room_id"]].merge(flags, on="room_id", how="left").merge(light, on="room_id", how="left")
G["flag_always_occupied"] = G.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
G["room_group"] = np.select([G.flag_always_occupied, G.verdict.isin(["lit", "too_few"]), G.verdict.notna()],
                            ["flagged", "confirmed", "unconfirmed"], default="no_light_check")
print(f"\nrooms: {G.room_group.value_counts().to_dict()}")

days = D[D.used_after_5 & D.local_date.between(TUNE_FROM, TUNE_TO)][["room_id", "local_date", "departure_h"]]
days = days.merge(G[["room_id", "room_group"]], on="room_id")
T = H[H.local_date.between(TUNE_FROM, TUNE_TO)].merge(days[["room_id", "local_date"]], on=["room_id", "local_date"])
print(f"tuning days (used, {TUNE_FROM} .. {TUNE_TO}): {len(days):,}; by group "
      f"{days.room_group.value_counts().to_dict()}")


# ================================================================ 3. replay the timeout per day
def replay(g):
    """One room-day (hours in UTC order) -> per setting: (fired, first setback hour, returned, unknown, hours)."""
    lh = g.local_hour.to_numpy()
    any_known = g.occ_any.notna().to_numpy(bool)
    any_on = g.occ_any.fillna(True).to_numpy(bool)          # unknown -> not 'empty' (it only resets the count)
    stay_on = g.occ_15min.fillna(False).to_numpy(bool)
    stay_known = g.occ_15min.notna().to_numpy(bool)
    n = len(lh)
    seen = np.cumsum(stay_on) > 0                            # a 15-min stay at or before this hour
    run = np.zeros(n, int)                                   # consecutive known empty hours ending here
    for i in range(n):
        if any_known[i] and not any_on[i]:
            run[i] = (run[i - 1] if i else 0) + 1
    res = {}
    for k in K_GRID:
        for h0 in H0_GRID:
            ok = seen[:-1] & (run[:-1] >= k) & (lh[1:] >= h0)
            if not ok.any():
                res[(k, h0)] = (False, np.nan, False, False, 0)
                continue
            f = int(np.argmax(ok)) + 1                       # first setback position
            after_stay = stay_on[f:]
            after_known = stay_known[f:]
            ret_pos = np.flatnonzero(after_stay)
            unk_pos = np.flatnonzero(~after_known)
            first_ret = ret_pos[0] if len(ret_pos) else np.inf
            first_unk = unk_pos[0] if len(unk_pos) else np.inf
            end = min(first_ret, first_unk, n - f)
            returned = bool(first_ret < first_unk)           # a return seen before any unknown hour
            unknown = bool(first_unk < first_ret)            # an unknown hour before any return: outcome unclear
            res[(k, h0)] = (True, lh[f], returned, unknown, int(end))
    return res


rows = []
for (room, date), g in T.groupby(["room_id", "local_date"], sort=False):
    for (k, h0), (fired, fh, ret, unk, hrs) in replay(g).items():
        rows.append((room, date, k, h0, fired, fh, ret, unk, hrs))
E = pd.DataFrame(rows, columns=["room_id", "local_date", "k", "H0", "fired", "fire_hour", "returned", "unknown_after",
                                "hours_set_back"])
E = E.merge(days, on=["room_id", "local_date"])


def summarise(e):
    f = e[e.fired]
    fk = f[~f.unknown_after]
    return pd.Series({"used_days": len(e) // 1, "fired_pct": 100 * e.fired.mean(),
                      "return_rate_pct": 100 * fk.returned.mean() if len(fk) else np.nan,
                      "fired_unknown_after": int(f.unknown_after.sum()),
                      "hours_set_back": e.hours_set_back.mean(),
                      "fire_hour_median": f.fire_hour.median()})


E["half"] = pd.NA
for name, (a, b) in HALVES.items():
    E.loc[E.local_date.between(a, b), "half"] = name
parts = [E.assign(period="all")] + [E[E.half == name].assign(period=name) for name in HALVES]
SP = (pd.concat(parts).groupby(["period", "room_group", "k", "H0"])
      .apply(summarise, include_groups=False).reset_index())
SP.round(2).to_csv(DIR / "s19a_grid.csv", index=False)
S = SP[SP.period == "all"].drop(columns="period")

orc = days.assign(oracle_evening_h=23 - days.departure_h).groupby("room_group").agg(
    used_days=("room_id", "size"), departure_known=("departure_h", "count"),
    oracle_evening_h=("oracle_evening_h", "mean"))
print("\n=== for scale: oracle evening (23 - true departure hour) per used day with a known departure ===")
print(orc.round(2).to_string())

for grp in ["confirmed", "unconfirmed", "flagged", "no_light_check"]:
    s = S[S.room_group == grp]
    if len(s):
        print(f"\n=== grid, {grp} rooms ({'CHOICE IS MADE HERE' if grp == 'confirmed' else 'information only'}) ===")
        print(s.drop(columns="room_group").round(2).to_string(index=False))

# ================================================================ 4. choice on the confirmed rooms (with halves)
Cw = SP[SP.room_group == "confirmed"].pivot_table(index=["k", "H0"], columns="period",
                                                   values=["return_rate_pct", "hours_set_back"])
C = pd.DataFrame({"return_all": Cw[("return_rate_pct", "all")], "return_H1": Cw[("return_rate_pct", "H1")],
                  "return_H2": Cw[("return_rate_pct", "H2")], "hours_set_back": Cw[("hours_set_back", "all")],
                  "hours_H1": Cw[("hours_set_back", "H1")], "hours_H2": Cw[("hours_set_back", "H2")]}).reset_index()
C["return_worse_half"] = C[["return_H1", "return_H2"]].max(axis=1)
print("\n=== confirmed rooms: whole season vs halves (H1 Oct-Dec 2024, H2 Jan-Mar 2025) ===")
print(C.round(2).to_string(index=False))
Sc = S[S.room_group == "confirmed"].set_index(["k", "H0"])
choice = []
for name, tgt in TARGETS.items():
    ok = C[(C.return_all <= tgt) & (C.return_H1 <= tgt) & (C.return_H2 <= tgt)]
    if len(ok):
        best = ok.sort_values(["hours_set_back", "k", "H0"], ascending=False).iloc[0]
        note = "target reached in the season and both halves"
    else:
        best = C.sort_values(["return_worse_half", "hours_set_back", "k", "H0"],
                             ascending=[True, False, False, False]).iloc[0]
        note = "target not reached in both halves (lowest worse-half return rate taken)"
    s = Sc.loc[(best.k, best.H0)]
    choice.append({"setting": name, "target_return_pct": tgt, "k": int(best.k), "H0": int(best.H0),
                   "return_rate_pct": best.return_all, "return_H1_pct": best.return_H1,
                   "return_H2_pct": best.return_H2, "fired_pct": s.fired_pct, "hours_set_back": best.hours_set_back,
                   "fire_hour_median": s.fire_hour_median, "note": note})
CH = pd.DataFrame(choice)
CH.round(2).to_csv(DIR / "s19a_choice.csv", index=False)
print("\n=== CHOICE (confirmed rooms, 2024-25 heating months, stable in both halves) ===")
print(CH.round(2).to_string(index=False))

# ================================================================ 5. spread over rooms (report only)
spread = []
for _, ch in CH.iterrows():
    e = E[(E.room_group == "confirmed") & (E.k == ch.k) & (E.H0 == ch.H0) & E.fired & ~E.unknown_after]
    per = e.groupby("room_id").agg(fired_days=("returned", "size"), return_rate_pct=("returned", "mean"))
    per["return_rate_pct"] *= 100
    per = per[per.fired_days >= MIN_ROOM_FIRED].assign(setting=ch.setting, k=ch.k, H0=ch.H0)
    spread.append(per.reset_index())
    print(f"\n{ch.setting} (k {ch.k}, H0 {ch.H0}): confirmed rooms with >= {MIN_ROOM_FIRED} fired days: {len(per)}; "
          f"per-room return rate median {per.return_rate_pct.median():.1f} %, 90th pct "
          f"{per.return_rate_pct.quantile(0.9):.1f} %, rooms above {ROOM_HIGH_PCT:.0f} %: "
          f"{int((per.return_rate_pct > ROOM_HIGH_PCT).sum())} ({(per.return_rate_pct > ROOM_HIGH_PCT).mean():.0%})")
pd.concat(spread, ignore_index=True).round(2).to_csv(DIR / "s19a_room_spread.csv", index=False)
print(f"\nwritten: {DIR / 's19a_hourly_occupancy.parquet'}, {DIR / 's19a_grid.csv'}, {DIR / 's19a_choice.csv'}, "
      f"{DIR / 's19a_room_spread.csv'}")

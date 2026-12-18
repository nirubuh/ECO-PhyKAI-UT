"""Step s19c (2026-11-26, user request "fix the adaptive rule"): check the adaptive timeout rules on 2024-25 ONLY.
Context: the s19b test showed that the v1 adaptive rule ("share": raise k when > 10 % of >= 5 fired days in the last
28 days had a return) raised k 135 times in 61 rooms and lowered the saving. The proposed fix ("wilson") raises k
only when the one-sided 95 % Wilson lower bound of the return rate is above 10 %. Because the fix was chosen AFTER
seeing the test, it is first replayed here on the 2024-25 heating months (no test-season data is read); its s19b row
is labelled post-hoc. Both rules come from timeout_rule.py (the code s19b uses).

Replay (no simulation, as s19a): hourly occupancy out/s19/s19a_hourly_occupancy.parquet, 2024-10-01 .. 2025-03-31;
    'heat' days = used days (a 15-min stay at or after 05 h, as s19a); timeout k 1 h / H0 17 h (VT10 from s19a).
    Rules: fixed (no adaptation), share (v1), wilson (fix). Adaptive history starts empty on 2024-10-01.
Per rule and room group:
    fired_pct, return_rate_pct (fired days with all later hours known), hours_set_back per used day (from the first
    setback hour to the return, the first unknown hour or midnight, as s19a), raises, rooms raised, final k.
Guard G1: the fixed rule must give s19a's VT10 numbers for the confirmed rooms exactly (fired %, return rate,
    hours set back, to 2 decimals); otherwise the run stops.
Outputs (out/s19/): s19c_adaptive_check.csv, s19c_k_changes.csv
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from timeout_rule import timeout_hours  # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
DIR = OUT / "s19"
FROM, TO = "2024-10-01", "2025-03-31"
RULES = {"fixed": None, "share": "share", "wilson": "wilson"}

CH = pd.read_csv(DIR / "s19a_choice.csv").set_index("setting")
K10, H10 = int(CH.loc["VT10", "k"]), int(CH.loc["VT10", "H0"])
H = pd.read_parquet(DIR / "s19a_hourly_occupancy.parquet")
H["local_date"] = pd.to_datetime(H.local_date)
H = H[H.local_date.between(FROM, TO)].sort_values(["room_id", "hour_utc"]).reset_index(drop=True)

# room groups, copied from s18 / s19a
flags = pd.read_csv(OUT / "room_flags.csv")[["room_id", "flag_always_occupied"]]
light = pd.read_csv(OUT / "s18" / "s18a_check_light_rooms.csv")[["room_id", "verdict"]]
G = pd.DataFrame({"room_id": H.room_id.unique()}).merge(flags, on="room_id", how="left").merge(light, on="room_id",
                                                                                                 how="left")
G["flag_always_occupied"] = G.flag_always_occupied.astype("boolean").fillna(False).astype(bool)
G["room_group"] = np.select([G.flag_always_occupied, G.verdict.isin(["lit", "too_few"]), G.verdict.notna()],
                            ["flagged", "confirmed", "unconfirmed"], default="no_light_check")
GROUP = G.set_index("room_id").room_group
print(f"timeout k {K10} h / H0 {H10} h; period {FROM} .. {TO}; rooms {GROUP.value_counts().to_dict()}")


def hours_set_back(mask, stay_on, stay_known, day):
    """Per day: setback hours from the first timeout hour to the first return / unknown hour / midnight (s19a)."""
    stop = mask & (stay_on | ~stay_known)
    after = pd.Series(stop).groupby(day).cummax().to_numpy(bool)
    return pd.Series(mask & ~after).groupby(day).sum()


rows, changes = [], []
for room, g in H.groupby("room_id", sort=False):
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
        mask, ev, chg = timeout_hours(room, name, dates, hours, used, any_known, any_on, stay_on, stay_known,
                                      K10, H10, rule)
        hs = hours_set_back(mask, stay_on, stay_known, day).to_numpy()     # indexed by day number
        ev = pd.DataFrame(ev)
        ev["hours_set_back"] = hs[day_index.get_indexer(ev.local_date)]
        rows.append(ev)
        changes.extend(chg)
E = pd.concat(rows, ignore_index=True)
E["room_group"] = E.room_id.map(GROUP)
C = pd.DataFrame(changes, columns=["room_id", "setting", "monday", "k_from", "k_to", "fired_known_days",
                                   "return_rate_pct", "wilson_lower_pct"])


def summarise(e):
    fk = e[e.fired & ~e.unknown_after]
    return pd.Series({"used_days": len(e), "fired_pct": 100 * e.fired.mean(),
                      "return_rate_pct": 100 * fk.returned.mean() if len(fk) else np.nan,
                      "hours_set_back": e.hours_set_back.mean()})


S = E.groupby(["setting", "room_group"]).apply(summarise, include_groups=False)
C["room_group"] = C.room_id.map(GROUP)
raised = C.groupby(["setting", "room_group"]).agg(raises=("k_to", "size"), rooms_raised=("room_id", "nunique"))
S = S.join(raised).fillna({"raises": 0, "rooms_raised": 0}).reset_index()

# ---------------------------------------------------------------- G1: fixed rule = s19a VT10 (confirmed rooms)
ref = CH.loc["VT10"]
fx = S[(S.setting == "fixed") & (S.room_group == "confirmed")].iloc[0]
diffs = {c: (round(fx[c], 2), round(ref[c], 2)) for c in ["fired_pct", "return_rate_pct", "hours_set_back"]}
print(f"\nG1 fixed rule vs s19a VT10 (confirmed): {diffs}")
if any(a != b for a, b in diffs.values()):
    raise SystemExit("STOP (G1): the shared timeout rule does not reproduce s19a")
print("G1 passed")

S.round(2).to_csv(DIR / "s19c_adaptive_check.csv", index=False)
C.round({"return_rate_pct": 1, "wilson_lower_pct": 1}).to_csv(DIR / "s19c_k_changes.csv", index=False)
print("\n=== 2024-25 replay: fixed vs v1 adaptive (share) vs fix (wilson), k 1 h / H0 17 h ===")
print(S.round(2).to_string(index=False))
print("\nfinal k per room (confirmed rooms):")
fin = E[E.room_group == "confirmed"].groupby(["setting", "room_id"]).k.max()
print(fin.groupby("setting").value_counts().unstack(fill_value=0).to_string())
print("\nat each raise: fired days in the window and return rate (median / min), per rule:")
print(C.groupby("setting").agg(raises=("k_to", "size"), fired_days_median=("fired_known_days", "median"),
                               return_rate_min_pct=("return_rate_pct", "min"),
                               return_rate_median_pct=("return_rate_pct", "median")).round(1).to_string())
print(f"\nwritten: {DIR / 's19c_adaptive_check.csv'}, {DIR / 's19c_k_changes.csv'}")

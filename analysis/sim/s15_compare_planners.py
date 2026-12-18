"""Step s15 (2026-11-24): one comparison table of every simulated planner (hourly saving and comfort).

Reads only finished simulation summaries; computes nothing new except the differences to the main reference.
    s09c   P0_start_only, P3_no_calendar, C2_rule, C2_safeguard (MAIN REFERENCE), oracle   (out/s09c_summary_split.csv)
    s12b   logistic planners (pre-registered; 'posthoc' ones labelled)                    (out/s12/s12b_summary_split.csv)
    s13b   time-series v2 + hybrids C2+<v>_arr                                            (out/s13v2/s13b_summary_split.csv)
    s10b   LLM planners                                                                   (out/s10/s10b_summary_split.csv)
A missing summary (step not run yet) is reported and skipped. The C2_rule / C2_safeguard / oracle rows that s12b,
s13b and s10b re-simulate as their check are not repeated (they equal s09c exactly, which those steps verify).
Status labels (how much the planner was shaped after seeing test-season results):
    reference / baseline      fixed before any result
    pre-registered            fixed before its own results
    post-hoc                  added after seeing its own results (s12 LR + closure rule)
    revision                  s13 v2: changes chosen after the s13 v1 test-season results (one setting + calibration)
    hybrid                    C2 + time-series arrival, defined before the s13 v2 results
    sensitivity               s16 (2026-11-25): C2 with its own arrival shifted -1 / +1 / +2 h (added after s13b, to
                              check whether the hybrid gain is only a later warm-up start)
    upper bound               s17 (2026-11-25): true departure (knowledge of the future), size of the evening saving
    tuned 2024-25             s18b / s19b: settings chosen on the 2024-25 season, tested once (s19b's re-run of the
                              s18b comparison row is not repeated; s19b checks it equals s18b)
Main group = 72 unflagged rooms; saving % per tau case, extra cold occupied hours (central) split plan miss / late,
and the difference to C2_safeguard (2.70 % / 773 h). Output: out/s15_planner_comparison.csv
"""
from pathlib import Path

import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
OUT = Path("analysis/sim/out")
SOURCES = [("s09c", OUT / "s09c_summary_split.csv"), ("s12b", OUT / "s12" / "s12b_summary_split.csv"),
           ("s13b", OUT / "s13v2" / "s13b_summary_split.csv"), ("s10b", OUT / "s10" / "s10b_summary_split.csv"),
           ("s16", OUT / "s16" / "s16_summary_split.csv"), ("s17", OUT / "s17" / "s17_summary_split.csv"),
           ("s18b", OUT / "s18" / "s18b_summary_split.csv"), ("s19b", OUT / "s19" / "s19b_summary_split.csv")]
CHECK = {"C2_rule", "C2_safeguard", "oracle"}
REPEATS = {"s19b": {"C2+A_rule_90+D_rule_90", "C2+A_rule_90+D_rule_90_sg"}}   # s19b re-simulates an s18b row
REF = "C2_safeguard"


def status(step, planner):
    if step == "s09c":
        return "reference" if planner == REF else "baseline"
    if step == "s12b":
        return "post-hoc" if "posthoc" in planner else "pre-registered"
    if step == "s13b":
        return "hybrid" if planner.startswith("C2+") else "revision"
    if step == "s16":
        return "sensitivity"
    if step == "s17":
        return "upper bound"
    if step == "s19b" and "VT10adw" in planner:
        return "post-hoc"               # adaptive rule fixed after seeing the s19b test (checked on 2024-25 first)
    if step in ("s18b", "s19b"):
        return "tuned 2024-25"          # settings chosen on the 2024-25 season, tested once
    return "pre-registered"


parts = []
for step, path in SOURCES:
    if not path.exists():
        print(f"{step}: not run yet ({path}), skipped")
        continue
    s = pd.read_csv(path)
    s = s[s.group == "main_unflagged"]
    if step != "s09c":
        s = s[~s.planner.isin(CHECK | REPEATS.get(step, set()))]
    s.insert(0, "step", step)
    parts.append(s)
A = pd.concat(parts, ignore_index=True)
A["status"] = [status(st, p) for st, p in zip(A.step, A.planner)]
A["safeguard"] = A.planner.str.endswith("_sg") | (A.planner == REF)

sav = A.pivot_table(index=["step", "planner"], columns="tau_case", values="saving_pct", sort=False)
cen = A[A.tau_case == "central"].set_index(["step", "planner"])
T = pd.DataFrame({"status": cen.status, "safeguard": cen.safeguard,
                  "saving_opt": sav.optimistic, "saving_central": sav.central, "saving_pess": sav.pessimistic,
                  "christmas_closure_saving": cen.saving_closure_pct, "cold_h": cen.occ_on_setback_h,
                  "cold_plan_miss_h": cen.occ_on_setback_plan_miss_h, "cold_late_h": cen.occ_on_setback_late_h,
                  "cold_share_pct": cen.occ_on_setback_share_pct}).reset_index()
ref = T[(T.step == "s09c") & (T.planner == REF)].iloc[0]
T["d_saving_vs_ref_pp"] = T.saving_central - ref.saving_central
T["d_cold_h_vs_ref"] = T.cold_h - ref.cold_h
T.round(2).to_csv(OUT / "s15_planner_comparison.csv", index=False)

print(f"=== all planners, main = 72 unflagged rooms; reference {REF}: {ref.saving_central:.2f} % central, "
      f"{int(ref.cold_h)} extra cold h ===")
cols = ["step", "planner", "status", "saving_central", "saving_opt", "saving_pess", "cold_h", "cold_plan_miss_h",
        "cold_late_h", "d_saving_vs_ref_pp", "d_cold_h_vs_ref"]
print("\n--- with the presence safeguard (the design; compare these with the reference) ---")
print(T[T.safeguard][cols].sort_values("saving_central", ascending=False).round(2).to_string(index=False))
print("\n--- without the safeguard (planner quality on its own) ---")
print(T[~T.safeguard][cols].sort_values("saving_central", ascending=False).round(2).to_string(index=False))
print(f"\nwritten: {OUT / 's15_planner_comparison.csv'}")

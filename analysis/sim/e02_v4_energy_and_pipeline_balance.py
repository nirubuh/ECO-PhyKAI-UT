"""Step e02 (2026-11-30): Final end-to-end energy balance using REAL MEASURED Pi 5 default-setting power
(vcgencmd pmic_read_adc), 79-sensor campus pipeline counts, and 7-building e01 heat savings.

Reads only existing verified files (no re-simulation):
  - pi-setup/pi5_idle.csv                         real measured Pi 5 idle (default settings)
  - pi-setup/pi5_v4_ctrl_200.csv                  real measured Pi 5 v4 controller energy (200 seasons)
  - analysis/sim/out/f01/f01_comparison_2026-01-12_v3.csv   Module F Qwen3-1.7B weekly CPU estimate
  - analysis/baseline/out/b01_summary.csv, b02_summary.csv  B0, B2, B4-algo counts
  - analysis/sim/out/s21/s21_heartbeat_tradeoff.csv         B4-reactive (1 h HB) counts
  - analysis/sim/out/e01/e01_signature.csv                  7-building weather-dependent heat base (155 days)
  - analysis/sim/out/s22/s22_v4_summary_split.csv           v3 & v4_combined saving %
  - analysis/sim/out/s23/s23_summary_split.csv              tiered 15 C floor + skip_holidays saving %

Outputs (analysis/sim/out/e02/):
  e02_pi5_measured_summary.csv
  e02_pipeline_energy_joules.csv    (answers the >= 30 % pipeline energy target across sleep/radio profiles)
  e02_building_kwh_payback.csv      (building MWh saved vs real measured Pi 5 + LLM electricity)
"""
import os
import sys
from pathlib import Path

import pandas as pd

pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 30)

ROOT = Path(r"C:\InternshipUT")
OUT = ROOT / "analysis/sim/out"
DIR = OUT / "e02"
DIR.mkdir(exist_ok=True)

# ================================================================ 1. Real measured Pi 5 power (default settings)
idle_df = pd.read_csv(ROOT / "pi-setup/pi5_idle.csv")
ctrl_df = pd.read_csv(ROOT / "pi-setup/pi5_v4_ctrl_200.csv")

p_idle_w = float(idle_df.loc[idle_df.phase == "idle", "total_w"].mean())
p_idle_min = float(idle_df.loc[idle_df.phase == "idle", "total_w"].min())
p_idle_max = float(idle_df.loc[idle_df.phase == "idle", "total_w"].max())

ctrl_idle_w = float(ctrl_df.loc[ctrl_df.phase == "idle", "total_w"].mean())
ctrl_run_w = float(ctrl_df.loc[ctrl_df.phase == "run", "total_w"].mean())
ctrl_delta_w = max(0.0, ctrl_run_w - ctrl_idle_w)
# 200 seasons = 2,318,400 room-days in 21.75 s wall time
CTRL_WALL_S = 21.75
CTRL_ROOM_DAYS = 200 * 72 * 23 * 7
e_ctrl_j_per_rd = (ctrl_delta_w * CTRL_WALL_S) / CTRL_ROOM_DAYS  # Joules above idle per room-day
e_ctrl_j_per_winter = (ctrl_delta_w * CTRL_WALL_S) / 200.0       # Joules above idle per 72-room winter

# Module F (f01 v3 Qwen3-1.7B, 1 weekly call per building on CPU)
f01 = pd.read_csv(OUT / "f01/f01_comparison_2026-01-12_v3.csv").set_index("model")
llm_wh_week = float(f01.loc["qwen3", "est_pi5_wh_per_week"])
llm_wh_winter = float(f01.loc["qwen3", "est_pi5_wh_23wk_season"])
llm_j_per_rd = (llm_wh_week * 3600.0) / (72.0 * 7.0)  # shared across 72 rooms x 7 days

# Conservative wall-plug multiplier (1.5x covers ~80% AC/DC PSU efficiency + minor 5 V rail losses; Hailo off)
WALL_MULT = 1.5
p_wall_est_w = p_idle_w * WALL_MULT

pi_summary = pd.DataFrame([
    {"metric": "Pi 5 idle power (PMIC regulated rails, measured)", "value": round(p_idle_w, 3), "unit": "W",
     "notes": f"176 samples, min {p_idle_min:.3f} W, max {p_idle_max:.3f} W (default OS)"},
    {"metric": "Pi 5 idle energy (PMIC rails, per building)", "value": round(p_idle_w * 8760 / 1000, 2), "unit": "kWh/year",
     "notes": f"{p_idle_w * 155 * 24 / 1000:.2f} kWh over 155-day winter window"},
    {"metric": "Pi 5 conservative wall-plug power (1.5x PMIC, est)", "value": round(p_wall_est_w, 2), "unit": "W",
     "notes": f"{p_wall_est_w * 8760 / 1000:.2f} kWh/year per building (Hailo off)"},
    {"metric": "v4 controller CPU energy above idle (measured)", "value": round(e_ctrl_j_per_winter, 4), "unit": "J / 72-room winter",
     "notes": f"{e_ctrl_j_per_rd * 1e6:.1f} uJ/room-day ({ctrl_delta_w:.2f} W x 0.109 s)"},
    {"metric": "Module F Qwen3-1.7B weekly brief (est Pi CPU)", "value": round(llm_wh_winter, 3), "unit": "Wh / 23-wk winter",
     "notes": f"{llm_wh_week:.4f} Wh/week = {llm_j_per_rd:.3f} J/room-day across 72 rooms"},
])
pi_summary.to_csv(DIR / "e02_pi5_measured_summary.csv", index=False)
print("=== 1. REAL MEASURED PI 5 POWER & COMPUTE SUMMARY (DEFAULT SETTINGS) ===")
print(pi_summary.to_string(index=False))

# ================================================================ 2. Pipeline energy table (J/room-day -> >= 30 % target)
b01 = pd.read_csv(ROOT / "analysis/baseline/out/b01_summary.csv")
b02 = pd.read_csv(ROOT / "analysis/baseline/out/b02_summary.csv")
s21_hb = pd.read_csv(OUT / "s21/s21_heartbeat_tradeoff.csv")

b0_r = float(b01[(b01.family == "all") & (b01.policy == "B0")].reads_per_room_day.iloc[0])
b0_m = float(b01[(b01.family == "all") & (b01.policy == "B0")].msgs_per_room_day.iloc[0])
b2_r = float(b01[(b01.family == "all") & (b01.policy == "B2")].reads_per_room_day.iloc[0])
b2_m = float(b01[(b01.family == "all") & (b01.policy == "B2")].msgs_per_room_day.iloc[0])
b4a_r = float(b02[(b02.family == "all") & (b02.config == "B4-algo")].reads_per_room_day.iloc[0])
b4a_m = float(b02[(b02.family == "all") & (b02.config == "B4-algo")].msgs_per_room_day.iloc[0])
b4r_r = float(s21_hb[s21_hb.hb_quiet_h == 1].reads_per_day.iloc[0])
b4r_m = float(s21_hb[s21_hb.hb_quiet_h == 1].msgs_per_day.iloc[0])

# Gateway per-message ingest/rule energy above idle (tiny, scaled from measured v4 controller)
# Even conservatively assuming 0.2 ms CPU per received message at +1.26 W = 0.25 mJ/msg
E_GW_PER_MSG_J = 0.00025

# Hardware profiles (datasheet / Nordic Online Power Profiler estimates; V = 3.7 V, 86,400 s/day):
#  - Thingy:53 BLE (L1 standing 100 ms connection in B0 = 100 uA = 31.97 J/day; advertise-on-demand in B2/B4 = 0 J)
#  - Campus LoRaWAN (Elsys/RN2483): no standing connection, E_tx = 20 mJ/uplink (SF7-SF9 @ +14 dBm), sleep 10 uA or 30 uA
PROFILES = [
    ("Thingy53_BLE_sleep30uA",   30e-6 * 3.7 * 86400, 100e-6 * 3.7 * 86400, 0.00020, 0.00010),
    ("Thingy53_BLE_sleep80uA",   80e-6 * 3.7 * 86400, 100e-6 * 3.7 * 86400, 0.00020, 0.00010),
    ("Campus_LoRa_sleep10uA",    10e-6 * 3.7 * 86400, 0.0,                  0.00020, 0.02000),
    ("Campus_LoRa_sleep30uA",    30e-6 * 3.7 * 86400, 0.0,                  0.00020, 0.02000),
]

POLICIES = [
    ("B0_always_on",           b0_r,  b0_m,  True,  0.0),
    ("B2_P3h",                 b2_r,  b2_m,  False, 0.0),
    ("B4_algo_schedule",       b4a_r, b4a_m, False, 0.0),
    ("B4_reactive_1hHB",       b4r_r, b4r_m, False, 0.0),
    ("B4_reactive_1hHB+LLM_F", b4r_r, b4r_m, False, llm_j_per_rd),
]

pipe_rows = []
for pname, e_sleep, e_ble_conn, e_read, e_tx in PROFILES:
    b0_e = None
    for pol, r_d, m_d, has_conn, e_llm in POLICIES:
        e_node_reads = r_d * e_read
        e_node_tx = m_d * e_tx + (e_ble_conn if has_conn else 0.0)
        e_gw = m_d * E_GW_PER_MSG_J + e_ctrl_j_per_rd + e_llm
        e_tot = e_sleep + e_node_reads + e_node_tx + e_gw
        if pol == "B0_always_on":
            b0_e = e_tot
        cut_pct = 100.0 * (1.0 - e_tot / b0_e)
        pipe_rows.append({
            "profile": pname, "policy": pol,
            "reads_d": r_d, "msgs_d": m_d,
            "sleep_J": round(e_sleep, 3), "reads_J": round(e_node_reads, 4),
            "radio_J": round(e_node_tx, 3), "gw_above_idle_J": round(e_gw, 4),
            "E_pipeline_J_rd": round(e_tot, 3), "saving_vs_B0_%": round(cut_pct, 1),
            "meets_30pct": cut_pct >= 30.0,
        })

PIPE = pd.DataFrame(pipe_rows)
PIPE.to_csv(DIR / "e02_pipeline_energy_joules.csv", index=False)
print("\n=== 2. PIPELINE ENERGY BALANCE (J / room-day, Pi idle reported separately: 1.95 kJ/room-day across 72 rooms) ===")
print(PIPE.to_string(index=False))

# ================================================================ 3. Building heat saved vs Pi 5 + LLM electricity (7 buildings, 155 days)
sig = pd.read_csv(OUT / "e01/e01_signature.csv")
ok_b = sig[sig.status != "no heat data"]
n_bldg = len(ok_b)  # 7 metered buildings
win_days = int(ok_b.window_days.iloc[0])  # 155 days (Oct 1 .. Mar 4)
base_heat_kwh = float(ok_b.heat_weather_kwh.sum())

s22 = pd.read_csv(OUT / "s22/s22_v4_summary_split.csv")
s23 = pd.read_csv(OUT / "s23/s23_summary_split.csv")


def get_pcts(df, planner):
    sub = df[(df.planner == planner)]
    if "group" in sub.columns:
        sub = sub[sub.group == "main_unflagged"]
    d = sub.set_index("tau_case")["saving_pct"].to_dict()
    c_col = "occ_on_setback_h" if "occ_on_setback_h" in sub.columns else "cold_h"
    ch = int(sub[sub.tau_case == "central"][c_col].iloc[0])
    return d["optimistic"], d["central"], d["pessimistic"], ch


MODELS_B = [
    ("C2_safeguard (old rule)",           *get_pcts(s22, "C2_safeguard")),
    ("v3_predeclared (VT10)",             *get_pcts(s22, "C2+A_rule_90+VT10_sg")),
    ("v4_combined (16 C flat)",           *get_pcts(s22, "v4_combined_exact_wx")),
    ("v4 + 15C closures + skip_hol",      *get_pcts(s23, "v4 + floor15_closures + skip_hol")),
    ("v4 + 15C long24h + skip_hol",       *get_pcts(s23, "v4 + floor15_long24h + skip_hol")),
]

# Total 7-building system electricity (Pi 5 default settings + controller + optional Qwen3-1.7B)
sys_pmic_win_kwh = n_bldg * (p_idle_w * win_days * 24 / 1000.0 + (e_ctrl_j_per_winter / 3.6e6) + (llm_wh_winter / 1000.0))
sys_pmic_yr_kwh = n_bldg * (p_idle_w * 8760 / 1000.0 + (e_ctrl_j_per_winter / 3.6e6) + (llm_wh_winter / 1000.0))
sys_wall_yr_kwh = n_bldg * (p_wall_est_w * 8760 / 1000.0 + (e_ctrl_j_per_winter / 3.6e6) + (llm_wh_winter / 1000.0))

bldg_rows = []
for name, p_opt, p_cen, p_pess, cold_h in MODELS_B:
    mwh_cen = base_heat_kwh * (p_cen / 100.0) / 1000.0
    mwh_pess = base_heat_kwh * (p_pess / 100.0) / 1000.0
    mwh_opt = base_heat_kwh * (p_opt / 100.0) / 1000.0
    kwh_cen = mwh_cen * 1000.0
    payback_pmic_h = (sys_pmic_yr_kwh / kwh_cen) * (win_days * 24.0)
    payback_wall_h = (sys_wall_yr_kwh / kwh_cen) * (win_days * 24.0)
    bldg_rows.append({
        "model": name,
        "saving_cen_%": round(p_cen, 2),
        "cold_h": cold_h,
        "heat_saved_MWh_cen": round(mwh_cen, 1),
        "heat_saved_MWh_range": f"{mwh_pess:.1f} - {mwh_opt:.1f}",
        "sys_elec_yr_PMIC_kWh": round(sys_pmic_yr_kwh, 1),
        "sys_elec_yr_wall1.5x_kWh": round(sys_wall_yr_kwh, 1),
        "EROI_vs_yr_PMIC": round(kwh_cen / sys_pmic_yr_kwh, 0),
        "payback_yr_PMIC_h": round(payback_pmic_h, 1),
        "payback_yr_wall_h": round(payback_wall_h, 1),
    })

BLDG = pd.DataFrame(bldg_rows)
BLDG.to_csv(DIR / "e02_building_kwh_payback.csv", index=False)
print(f"\n=== 3. BUILDING HEAT SAVED vs. MEASURED PI 5 + LLM ELECTRICITY ({n_bldg} buildings, {win_days} winter days, weather-heat base = {base_heat_kwh/1000:.1f} MWh) ===")
print(f"7-building system electricity (155-day winter, PMIC measured): {sys_pmic_win_kwh:.2f} kWh "
      f"(full year PMIC: {sys_pmic_yr_kwh:.1f} kWh; conservative 1.5x wall-plug year: {sys_wall_yr_kwh:.1f} kWh)")
print(BLDG.to_string(index=False))

sys.stdout.flush()
os._exit(0)

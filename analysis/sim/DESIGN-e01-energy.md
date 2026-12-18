# Design: e01, simulated saving → kWh and energy payback (draft 2026-11-26)

**Status:** design only, nothing run. **Decided by the user 2026-11-26:**
- convert with the **building heat meters**;
- convert the **key three planners**;
- payback counts **only what the system adds** (the Pi 5 gateway, no Hailo);
- **no money**, energy only.

## The idea
- The simulation gives a **saving %** = how much the indoor–outdoor temperature gap, summed over the heating hours, shrinks.
- At steady state, a building's space-heating energy is proportional to that same gap (heat loss = loss coefficient × gap). So the same % can be applied to the building's measured heating energy.
- **There is no map of which rooms are in which building.** So each building's result is a **what-if**: "if this building's rooms behaved like our 72 main rooms". It is not a claim about specific rooms. The figures are reported per building, plus an "all 7 buildings" total.

## Inputs
- **Saving % (72 main rooms, test season, with the safeguard)** from `out/s15_planner_comparison.csv`, in three τ cases (optimistic / central / pessimistic):
  - current rule `C2_safeguard`: 3.08 / 2.70 / 2.06 %;
  - new method `C2+A_rule_90+VT10_sg`: 3.35 / 2.92 / 2.25 %;
  - new method, energy-focused `C2+VT10_sg`: 3.54 / 3.08 / 2.40 %.
- **Building heat:** `data/clean/building_energy_hourly.parquet`, `energy_type = heat`, `value_kwh`. Window: the simulation window, **2025-10-01 → 2026-03-04** (the data ends on 4 March).
  - Negative hours are kept, as in the clean layer, and their count is reported.
  - Hours added at the DST change are empty and add nothing.
  - **Cubicus** heat is all zeros: reported as "no heat data", left out of the totals.
- **Outdoor temperature:** `data/external/knmi/knmi_290_hourly.parquet`. Heating degree-days = max(0, 18 − daily mean), as in s03.

## Two bases for the kWh (a range, both reported)
1. **All heat (upper):** saving % × all metered heat in the window.
2. **Weather-dependent heat (main):** only the part of the heat that rises with cold weather is space heating, which is what a setback reduces. The base part (hot water, distribution losses, process heat) is not affected.
   - **Energy signature** per building: daily heat kWh = a + b × degree-days, fitted by least squares on the **2024-25 heating months** (Oct 2024 – Mar 2025, train only).
   - Weather-dependent heat in the test window = b × the window's degree-days (at most the metered total).
   - The fit's R² is reported; a building with a poor fit (R² < 0.5) is flagged, not dropped.

## Outputs per building and planner
- **kWh saved over the window,** 3 τ cases × 2 bases;
- the **extra kWh of the new methods vs the current rule** (same bases);
- the share of the building's metered heat that is saved.

## Energy payback (no money)
- **System energy added:** one Raspberry Pi 5 running the planner all the time. The chosen method has no LLM, so no Hailo.
  - Power **2.0–3.6 W** (the project's existing idle estimate in `study-guide/architecture-and-baseline-plan.md`; the planner's few comparisons per hour add nothing measurable). It is to be measured later with `vcgencmd pmic_read_adc`.
  - The room sensors already run today and are not counted.
- **Assumption:** one Pi per building.
- **Payback:**
  - **Pi kWh over the same window ÷ kWh saved over the window**, as a %;
  - **payback days** = Pi energy for a whole year ÷ (kWh saved per day in the window).
- Payback is computed against the main (weather-dependent) base and against the **extra** saving of the new method over the current rule.

## Caveats to state with the numbers
- The saving % comes from a simulated room model on **measured hours only**, pooled over 72 rooms; the rooms are not known to be in these buildings.
- The heat meters cover whole buildings (corridors, halls, ventilation), so applying a room-level % to them is a scale estimate, not a prediction.
- The window is Oct – 4 Mar, not the full heating season (the data ends on 4 March).
- Heat meters count whole GJ per hour (277.8 kWh steps), so only sums over the window are used.

## Script
`analysis/sim/e01_energy_kwh.py` (read-only). Outputs in `out/e01/`: `e01_signature.csv` (fit per building), `e01_building_kwh.csv` (per building × planner × τ × base), `e01_payback.csv`.

## Change 2026-11-26 (v2, user request after the first run): base-load split
- **Problem in v1:** the straight line daily kWh = a + b × HDD18 had a negative intercept in 6 of 7 buildings (heating switches off on mild days), so b × window HDD exceeded the metered heat and the cap made the weather part 100 %.
- **v2 main base:** change-point signature daily kWh = base + b × max(0, Tb − T_out), Tb chosen from 8–20 °C in 0.5 °C steps by least squares on Oct 2024 – Mar 2025. Weather-dependent heat = window heat − base × window days (at least 0). A negative base is set to 0 and flagged; Tb at the grid edge is flagged.
- **Check base:** the same subtraction with the mean daily heat of Jun–Aug 2025 (before the window) as base load.
- v1 script, outputs and this file before the change: `out/e01/v1_linear_split/`.


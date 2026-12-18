# Week plan: from cleaned data to a building-energy simulation (23–27 Nov 2026)

**Goal (user, 2026-11-23):**
1. Clean the data.
2. Design the system.
3. Produce initial results.
4. Run a **simulation that shows we can save energy in our buildings**, within this week.

If the data is not enough, check the existing devices. List devices to order **only if** they're truly needed.

Planning only: no code run yet. Every script is explained and approved before it runs.

---

## 1. Where we stand

| Part | Status | Where |
|---|---|---|
| Clean data | ✅ done | `data/clean/`, `data/derived/` (+ READMEs), `study-guide/cleaned-data-overview.md` |
| System design | ✅ v2 (no LLM in the baseline; every AI part must save more than it costs) | `study-guide/architecture-and-baseline-plan.md` |
| Initial results, pipeline | ✅ counts | `analysis/baseline/README.md`: rule P3h sends 13.6 % of the status quo's messages; the no-LLM tuner cuts sensor reads by a further 21 %; quiet-hour diagnostic |
| Pipeline energy in joules | ❌ | needs energy per action (datasheets now, measurements later) |
| **Building-energy simulation** | ❌ | this plan |

## 2. Two kinds of saving, and why we show both

| | A. Pipeline energy (proposal, ≥ 30 %) | B. Building energy (heating, lighting) |
|---|---|---|
| What | Energy the sensing / AI system itself uses | Energy the building uses for rooms nobody is in |
| Size | joules per room-day | **kWh** per room-day |
| Our lever | send / read / compute less (P3h, adaptive sensing, event-triggered models) | turn heating down and lights off in empty rooms, and pre-heat before people arrive, based on occupancy and its forecast |
| Data we have | ✅ message timing, counts | ✅ room temperature, light, occupancy; ❌ heating power, room size, room → building map |

**The headline we're after:**
- the AI system saves building energy (B);
- it does so while using less energy itself than today's always-on sensing (A);
- its own cost is tiny compared with what it saves.

That last point is the "the LLM must pay for itself" rule applied at building scale.

## 3. Is the data enough for a building simulation?

**What we have per room:**
- indoor temperature and humidity every ~5 min;
- light level;
- occupancy (agreed rules, test months);
- the room's own cool-down curves (temperature falling at night and at weekends).

**What we don't have:**

| Missing | Effect | Work-around this week |
|---|---|---|
| Heating power / energy per room | no direct kWh per room | **relative** saving from a physics model (below). kWh only as a range under stated assumptions |
| Outdoor temperature | needed for any heat-loss model | **free public data**: KNMI hourly data, station 290 Twenthe (needs your OK to download) |
| Room size, heating type, setpoints, whether rooms can be controlled individually | the size of the absolute saving | typical values as clearly labelled assumptions, with a sensitivity range |
| Sensor → room / building map | can't add up per building | report per room and as a fleet total; **no link to building meters** (agreed rule) |
| Lighting power per room | no lighting kWh | lit-while-empty hours × an assumed W per room, as a range |

**Conclusion:**
- The data is enough for a **credible relative simulation**: "x % less heating energy in these rooms, with no loss of comfort".
- It's enough for a **kWh range** under stated assumptions.
- It is **not** enough for a validated absolute building saving. That needs facility (CFM) data, not new hardware.

## 4. The building-energy simulation (method)

**Per room, heating season of the test months (Sep 2025 – Mar 2026):**

1. **Room thermal model (physics prior, proposal T2).**
   - A 1R1C model: `dT/dt = (T_out − T)/τ + heating`.
   - Fit each room's time constant **τ** from its own cool-down periods: long empty stretches where the temperature falls towards outside.
   - This uses only our data plus outdoor temperature.
2. **Scenario S0, today.** The room follows its **observed** indoor temperature, i.e. what the building actually did.
3. **Scenario S1, occupancy-based control.**
   - When the room is empty and forecast to stay empty for ≥ X h, heating is set back (e.g. to 16 °C). The room cools along its own fitted curve.
   - Before the next forecast arrival, it pre-heats so it's back at comfort temperature (e.g. 20 °C) on arrival.
   - Forecast: the efficient occupancy model (the profile from step 2, or a small logistic model), fitted on the train months only.
4. **Heating energy ∝ heat loss ∝ Σ (T_in − T_out) over time.**
   - The room's heat-loss coefficient cancels in the **ratio** S1 / S0, so the relative saving needs no room size or power data.
   - Absolute kWh = relative saving × an assumed heat-loss coefficient (a range from typical Dutch office values, clearly marked).
5. **Comfort check, which must not get worse:**
   - occupied minutes below comfort temperature in S1 vs S0;
   - pre-heat misses, i.e. arrivals the forecast didn't predict.
6. **Lighting.**
   - S0: observed hours with lights on while empty (family-specific lux thresholds).
   - S1: lights off N minutes after the room goes empty.
   - The saving is in hours; kWh comes from an assumed W per room (a range).
7. **Sensitivity:** setback temperature, minimum empty time, pre-heat margin, forecast model (none / profile / logistic).
8. **Net result:**
   - building saving (kWh) minus the sensing / AI pipeline's own energy (from part A);
   - the pipeline itself compared with always-on (the 30 % target).

**Honest caveats, stated in the results:**
- The model assumes heating can be set per room.
- S0 is "what happened", so if a room's heating was already scheduled, we only claim the extra saving.
- τ fitted from cool-down includes internal gains and solar.
- The results are potential savings, not measured ones.

## 5. Pipeline energy (part A) this week, without hardware

- Multiply the replay counts (steps 1–2) by **energy per action from datasheets and Nordic's Online Power Profiler**:
  - nRF5340 BLE advertising and connection events;
  - BME688 / BH1749 sensor reads;
  - sleep current;
  - Pi CPU per message, from published figures.
- Output: an energy table B0 → B2 → B4-algo with a first **30 % answer (estimate)**, plus the share each lever contributes.
- Step 2c (reactive "quiet after N min empty" rule) goes into the same table if time allows.
- Measured numbers replace the estimates once the Pi and Thingy are back in use ("full analysis soon").

## 6. Day plan

| Day | Work | Output |
|---|---|---|
| Mon 23 | This plan; download outdoor temperature (with your OK); write the thermal-model fit | `data/external/knmi_290_hourly.parquet`, script s01 |
| Tue 24 | Run the τ fit per room + quality check; write the energy-per-action table (datasheets) | τ per room; `analysis/energy/unit_costs.md` |
| Wed 25 | Heating simulation S0 vs S1 (+ sensitivity); pipeline energy table B0/B2/B4 | first building-saving % and pipeline 30 % estimate |
| Thu 26 | Occupancy forecast for pre-heat (profile vs small logistic); lighting simulation; comfort checks | final simulation numbers |
| Fri 27 | Write-up: system design + results (one report, figures) | `study-guide/results-week1.md` (+ slides if wanted) |

The LLM's place in this week's results:
- it's not needed for the simulation numbers, and is no longer in the baseline;
- its roles (weekly planner, exception handling, weekly building-energy report) are shown as part of the design;
- its energy cost is counted in the net-saving table, using the estimated cost per call and the agreed weekly call frequency.

## 7. Devices: order only if needed

**For this week's simulation: nothing needs to be ordered.** The building simulation runs on data plus public weather data. The pipeline energy can use datasheet estimates.

**For the "full analysis soon" with measured energy:**

| Priority | Item (from the BOM) | Why it's needed | Without it |
|---|---|---|---|
| **Needed** | Nordic **Power Profiler Kit II (PPK2)**, 1× (~€95) | The only way to *measure* the Thingy:53's energy per read, per inference and per BLE packet. The node is where most levers act | Thingy numbers stay datasheet / Online Power Profiler estimates |
| Useful, cheap | **USB-C power meter with logging** (e.g. FNIRSI FNB58), 1× (~€40) | Cross-checks the Pi 5's own power readings, and is the only way to see the AI HAT's draw if it doesn't show in those readings | Rely on the Pi's readings, which may not include the HAT |
| Not needed now | SCD41 CO₂, PIR, nRF5340 DK, extra Thingy:53s, SHT45, enclosures, Otii, bench supply, second gateway | These are for the **room pilot deployment** (consensus sensing, true CO₂). That's a later phase, not this week's simulation or the energy measurements | – |

Note from the BOM: all invoices must be in before **31 Dec 2026**. If the PPK2 is wanted for the measurement phase, order it soon.

**What would help most is not a device but data from the facility manager (CFM):**
- the sensor → room → building map;
- room areas;
- the heating type and control per room (individual setpoint or not);
- the current heating schedules / setpoints.

That would turn the relative simulation into absolute kWh per building.

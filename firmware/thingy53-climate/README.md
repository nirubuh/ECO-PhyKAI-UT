# Thingy:53 Climate Node (`firmware/thingy53-climate`)

ECO-PhyKAI Use Case 1 real-hardware MCU firmware for the **Nordic Thingy:53 (`thingy53/nrf5340/cpuapp`)**, built on nRF Connect SDK v3.4.2 / Zephyr.

## Active Testing Sensors (Default)
- **BME688** (`temp_c`, `rh_pct`) — **ON** by default
- **ADXL362** (ultra-low-power motion trigger) — **ON** by default
- All other sensors (`GAS`, `LIGHT`, `IMU`, `MAG`, `MIC`, `BATT`) are registered in the modular `g_sensors[]` table and **OFF** by default so current testing stays strictly on the 2 baseline sensors with zero extra power overhead.

## Live BLE NUS Commands (Pi 5 → Thingy:53)
| Command | Effect |
|---|---|
| `MODE B0` / `MODE B4` / `MODE LOW` / `MODE DEFER` | Switch sensing & radio policy without reflashing |
| `TICK <ms>` | Set tick interval (`300000` real 5-min, `300` accelerated bench) |
| `OCC AUTO` / `OCC 1` / `OCC 0` | Use real ADXL362 motion or trace-replayed occupancy |
| `SENSOR LIST` | Report all registered sensors, states (`ON`/`OFF`/`STUB`), and read counts |
| `SENSOR <NAME> ON` / `SENSOR <NAME> OFF` | Enable or disable an individual sensor at runtime (e.g. `SENSOR BME688 OFF`, `SENSOR GAS ON`) |
| `SENSOR ALL DEFAULT` | Restore default 2-sensor testing baseline (`BME688` + `ADXL362` ON, all others OFF) |
| `STATS` / `FLUSH` / `RESET` | Query hardware counters (`bme`, `acc`, `tx`, `bytes`, `smask`, `act_us`), flush deferred batch, or reset counters |

## How to Activate Additional Thingy:53 Sensors Later (3 Minor Steps)
Because every sensor lives in `g_sensors[]` in [src/main.c](src/main.c), activating `LIGHT` (BH1749), `IMU` (BMI270), `MAG` (BMM150), `MIC` (VM3011), or `BATT` (`vbatt`) only takes 3 tiny edits — **zero changes** to BLE parsing, telemetry, or scheduling:
1. Enable its Kconfig driver in `prj.conf` (e.g., `CONFIG_BH1749=y` for light, or `CONFIG_ADC=y` for battery).
2. Write a ~10-line `read_<name>()` function in `src/main.c`.
3. Set `.implemented = true` and point `.read_fn` to `read_<name>` in `g_sensors[]`.

## Flash over USB (No Debugger Required)
1. Switch the Thingy:53 **OFF**.
2. **Hold SW2** (small button under the top rubber cover) and switch **ON** to enter MCUboot DFU mode.
3. Open **nRF Connect for Desktop → Programmer**, select the Thingy:53, add `build/dfu_application.zip`, and click **Write**.
4. Power-cycle the Thingy:53. It advertises over BLE as **`EcoPhyKAI`**.

## Run the Live Thingy:53 ↔ Pi 5 T1 Benchmark
On the Raspberry Pi 5 (`~/edge-venv` already has `bleak`):
```bash
~/edge-venv/bin/python ~/pi-setup/t1_benchmark_harness.py --live-thingy --slots 96 --tick-ms 300
```
Or send a one-off per-sensor command from the Pi 5:
```bash
~/edge-venv/bin/python ~/pi-setup/t1_benchmark_harness.py --sensor-cmd "SENSOR LIST"
~/edge-venv/bin/python ~/pi-setup/t1_benchmark_harness.py --sensor-cmd "SENSOR BME688 OFF"
~/edge-venv/bin/python ~/pi-setup/t1_benchmark_harness.py --sensor-cmd "SENSOR ALL DEFAULT"
```

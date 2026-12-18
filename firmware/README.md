# `firmware/` — Nordic Thingy:53 Zephyr Firmware

Embedded firmware projects built with the nRF Connect SDK (Zephyr RTOS) for the Nordic Thingy:53 (nRF5340 dual-core MCU).

## Subfolders
- **`thingy53-climate/`** — Production ECO-PhyKAI climate node firmware implementing real BME688 + ADXL362 sensing, BLE Nordic UART Service (NUS) live mode switching (`B0`, `B4`, `LOW`, `DEFER`), modular per-sensor enable/disable commands (`SENSOR LIST`, `SENSOR <NAME> ON|OFF`), deferred batch flushing, and hardware cycle counters. Includes a verified flashable image in `release/dfu_application.zip`. See `thingy53-climate/README.md`.
- **`thingy53-gyro/`** — Earlier BMI270 gyroscope streaming firmware (`500 dps` and `1000 dps` builds) used during initial Thingy:53 hardware onboarding and calibration.

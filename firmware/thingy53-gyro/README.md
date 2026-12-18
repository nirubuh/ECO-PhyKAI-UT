# `firmware/thingy53-gyro/` — Thingy:53 BMI270 Gyroscope Firmware

Early Zephyr / nRF Connect SDK firmware built to stream BMI270 gyroscope readings over USB serial for Thingy:53 onboarding and range-clipping tests.

## Contents
- `src/` — C source code for BMI270 sampling and serial output.
- `CMakeLists.txt`, `prj.conf`, `app.overlay` — Zephyr build configuration and devicetree overlay.
- `gyro_live.py` — Host Python viewer/logger for live USB serial gyro streams.
- `thingy53-gyro_500dps_app_only.zip` / `thingy53-gyro-1000dps_app_only.zip` *(Git LFS)* — Prebuilt MCUboot DFU images for ±500 dps and ±1000 dps ranges.
- `build.log` — Reference build log.

# Thingy:53 + Raspberry Pi 5 — TinyML and camera AI

```
Thingy:53 (TinyML on accelerometer)  --BLE "MOTION 1.42"-->  Raspberry Pi 5
                                                               |- camera captures a frame
                                                               |- YOLO object detection (CPU, NCNN)
                                                               '- saves annotated image to captures/
```

| Folder | Runs on | What it does |
|---|---|---|
| `thingy53/` | Thingy:53 | Zephyr/nRF Connect SDK firmware: accelerometer -> motion threshold or Edge Impulse model -> Bluetooth (NUS) |
| `pi/` | Raspberry Pi 5 | Camera + YOLO detection, and the Bluetooth bridge that reacts to Thingy events |

---

## Part A — Raspberry Pi 5

1. Flash **Raspberry Pi OS (64-bit, Bookworm)** with Raspberry Pi Imager. In its settings, enable SSH and set Wi-Fi.
2. With the Pi **powered off**, check the camera ribbon is seated in a CAM port (contacts facing the right way, latch closed).
3. Copy the `pi/` folder to the Pi (e.g. `scp -r pi <user>@raspberrypi.local:~/thingy-ai`) and run:
   ```bash
   cd ~/thingy-ai && bash setup.sh
   ```
4. Test the camera AI on its own:
   ```bash
   source ~/ai-env/bin/activate
   python camera_detect.py --once   # one photo -> captures/
   python camera_detect.py          # continuous, prints FPS + objects
   ```

## Part B — Thingy:53 firmware (on this Windows PC)

### Install the tools
1. **VS Code** — https://code.visualstudio.com
2. In VS Code, install the **nRF Connect for VS Code Extension Pack**.
3. In the nRF Connect sidebar: **Install Toolchain** and **Install SDK** (pick the latest stable, v3.x).
4. **nRF Connect for Desktop** -> install the **Programmer** app (for USB flashing).

### Build
In the nRF Connect sidebar: **Open an existing application** -> select `thingy53/`, then
**Add build configuration** with board target `thingy53/nrf5340/cpuapp` and click **Build**.

### Flash over USB (no debugger needed)
1. Switch the Thingy off, **hold SW2** (the button under the top cover) and switch on — it enters the bootloader.
2. Open **Programmer**, select the Thingy, add `build/dfu_application.zip`, click **Write**.

The Thingy now advertises as **ThingyAI** and sends `MOTION x.xx` when shaken.

## Part C — Connect them

On the Pi:
```bash
source ~/ai-env/bin/activate
python thingy_bridge.py
```
Shake the Thingy -> the Pi takes a picture, runs detection and saves it in `captures/`.

## Part D — Replace the threshold with a real TinyML model (Edge Impulse)

1. Create a free project at https://studio.edgeimpulse.com.
2. Install the **nRF Edge Impulse** phone app, log in, and connect to the Thingy:53
   (if it doesn't show up, flash the official Edge Impulse firmware for Thingy:53 from the app first).
3. Record accelerometer data for each gesture (e.g. `idle`, `shake`, `wave`) at **100 Hz** — a few minutes each.
4. In Studio: create an impulse (Spectral Analysis + Classification), train, and check accuracy.
5. **Deployment -> C++ library** -> download the zip.
6. Put the zip path in `thingy53/edge_impulse.conf` (`CONFIG_EDGE_IMPULSE_URI`) and add
   `edge_impulse.conf` as an **extra Kconfig fragment** in the VS Code build configuration
   (or `west build -b thingy53/nrf5340/cpuapp -- -DEXTRA_CONF_FILE=edge_impulse.conf`).
7. Rebuild and flash. The Thingy now sends the gesture label (e.g. `wave 0.91`) instead of `MOTION`.
   Keep a class called `idle` — it is ignored so normal stillness doesn't trigger the camera.

## Tuning

| Setting | Where | Default |
|---|---|---|
| Motion sensitivity | `MOTION_THRESHOLD` in `thingy53/src/main.c` | 4.0 m/s² |
| Min time between events | `MIN_EVENT_INTERVAL_MS` | 2000 ms |
| Detection confidence | `--conf` in `camera_detect.py` | 0.4 |
| Model | `--model` (any Ultralytics/NCNN model) | `yolo11n` at 320 px |

## Troubleshooting

- **`rpicam-hello --list-cameras` shows nothing** — reseat the ribbon with the Pi off; the Pi 5 needs the 22-pin "mini" end in the board.
- **Pi can't find ThingyAI** — run `bluetoothctl scan on`; make sure the phone app isn't still connected to the Thingy.
- **Thingy not seen by Programmer** — repeat the SW2 bootloader step; use a data-capable USB-C cable.
- **Low FPS** — the Pi 5 CPU gives roughly a few to ~10 FPS for `yolo11n` at 320 px; an AI HAT+ would make this much faster.

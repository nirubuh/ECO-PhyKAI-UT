"""Live gyroscope viewer + recorder for the thingy53-gyro firmware.

Reads CSV lines  t_ms,gx,gy,gz,ax,ay,az  (deg/s and m/s^2) from the Thingy's
USB serial port, shows the last 10 s of gyro X/Y/Z live, and saves every line
to data/gyro/<label>_<timestamp>.csv.

Usage:
    python gyro_live.py [label]          e.g.  python gyro_live.py still
Close the plot window (or Ctrl+C) to stop recording.
"""
import collections
import datetime
import pathlib
import sys
import threading
import time

import matplotlib.pyplot as plt
import serial
from matplotlib.animation import FuncAnimation
from serial.tools import list_ports

NORDIC_VID = 0x1915   # Nordic Semiconductor (factory / Edge Impulse firmware)
ZEPHYR_VID = 0x2FE3   # Zephyr Project default USB ID (our gyro firmware)
BOOTLOADER_PID = 0x5300
WINDOW_S = 10
RATE_HZ = 100
GYRO_RANGE_DPS = 1000   # must match GYRO_RANGE_DPS in src/main.c
DATA_DIR = pathlib.Path(__file__).resolve().parents[2] / "data" / "gyro" / f"range{GYRO_RANGE_DPS}"
HEADER = "t_ms,gx_dps,gy_dps,gz_dps,ax_ms2,ay_ms2,az_ms2"


def find_thingy_port() -> str:
    for port in list_ports.comports():
        if port.vid == ZEPHYR_VID or (port.vid == NORDIC_VID and port.pid != BOOTLOADER_PID):
            return port.device
    sys.exit("Thingy not found. Is it switched on, plugged in and NOT in bootloader mode?")


def parse(line: str):
    parts = line.split(",")
    if len(parts) != 7 or line.startswith("#"):
        return None
    try:
        return [float(p) for p in parts]
    except ValueError:
        return None


def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else "session"
    port = find_thingy_port()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = DATA_DIR / f"{label}_{stamp}.csv"
    out = open(out_path, "w", encoding="utf-8")
    out.write(HEADER + "\n")

    ser = serial.Serial(port, 115200, timeout=0)
    ser.dtr = True  # tell the Thingy a terminal is listening
    ser.reset_input_buffer()  # throw away old lines queued before this run
    print(f"Reading {port} -> {out_path}")

    n = WINDOW_S * RATE_HZ
    t = collections.deque(maxlen=n)
    g = [collections.deque(maxlen=n) for _ in range(3)]
    t0 = [None]   # Thingy time (ms since boot) of the first sample
    lock = threading.Lock()
    stop = threading.Event()

    def reader():
        """Runs in the background: reads and saves EVERY line, even while the
        plot window is busy (opening, being dragged), so no data is lost."""
        # The Thingy queues lines while nobody reads; those stale lines arrive
        # first. Drain everything for 0.5 s, then start recording fresh data.
        drain_until = time.monotonic() + 0.5
        while time.monotonic() < drain_until:
            ser.read(ser.in_waiting or 1)
        buf = b""
        first_partial = True   # reading starts mid-line: drop that fragment
        while not stop.is_set():
            buf += ser.read(ser.in_waiting or 1)
            *complete, buf = buf.split(b"\n")
            if first_partial and complete:
                complete = complete[1:]
                first_partial = False
            for raw in complete:
                line = raw.decode(errors="replace").strip()
                row = parse(line)
                if row is None:
                    if line:
                        print("device:", line)
                    continue
                out.write(line + "\n")
                if t0[0] is None:
                    t0[0] = row[0]          # first sample = 0 s on the graph
                with lock:
                    t.append((row[0] - t0[0]) / 1000)
                    for i in range(3):
                        g[i].append(row[1 + i])

    ser.timeout = 0.05
    worker = threading.Thread(target=reader, daemon=True)
    worker.start()

    fig, ax = plt.subplots(figsize=(10, 5))
    lines = [ax.plot([], [], label=name)[0] for name in ("gyro X", "gyro Y", "gyro Z")]
    ax.set_xlabel("time since recording start (s)")
    ax.set_ylabel("rotation rate (°/s)")
    ax.set_title(f"Thingy:53 BMI270 gyroscope, live ({label})")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper left")
    text = ax.text(0.99, 0.97, "", transform=ax.transAxes, ha="right", va="top", family="monospace")

    def update(_frame):
        with lock:
            tt, gg = list(t), [list(d) for d in g]
        if tt:
            for i in range(3):
                lines[i].set_data(tt, gg[i])
            ax.set_xlim(tt[0], tt[0] + WINDOW_S)
            peak = max(20, max(abs(v) for d in gg for v in d) * 1.1)
            ax.set_ylim(-peak, peak)
            text.set_text("X {:8.2f}\nY {:8.2f}\nZ {:8.2f}  °/s".format(gg[0][-1], gg[1][-1], gg[2][-1]))
        return lines

    _anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)
    try:
        plt.show()
    finally:
        stop.set()
        worker.join(timeout=1)
        ser.close()
        out.close()
        print(f"Saved {out_path}")


if __name__ == "__main__":
    main()

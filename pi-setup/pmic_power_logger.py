#!/usr/bin/env python3
"""Raspberry Pi 5 onboard PMIC power & energy logger (stdlib only, no pip installs needed).

Reads `vcgencmd pmic_read_adc` at 1 Hz, multiplies matching voltage (*_V) and current (*_A) rails,
and sums them to get regulated board power P(t) in Watts.

Important caveat (document in reports):
    vcgencmd pmic_read_adc measures the Pi 5's regulated internal rails. It does NOT include
    external 5 V peripherals (such as the AI HAT+ 2 / Hailo-10H over PCIe or USB devices) or
    AC/DC wall-adapter losses. Cross-check total input power with a USB-C inline meter if needed.

Usage on the Raspberry Pi 5:
    # 1. Measure idle power for 5 minutes (300 s):
    python3 pmic_power_logger.py --idle 300 --out idle_log.csv

    # 2. Measure energy of a command (e.g., v4 controller or Qwen3-1.7B weekly brief):
    python3 pmic_power_logger.py --pre-idle 15 --out llm_run.csv --run "echo test"
"""
import argparse
import csv
import re
import statistics
import subprocess
import sys
import threading
import time

LINE_RE = re.compile(r"^\s*([A-Z0-9_]+)_(A|V)\s+(?:current|volt)\(\d+\)=([0-9.]+)(A|V)\s*$")


def read_pmic_watts():
    """Return (total_watts, per_rail_watts_dict, ext5v_volts)."""
    out = subprocess.check_output(["vcgencmd", "pmic_read_adc"], text=True, timeout=5)
    volts, amps = {}, {}
    for line in out.splitlines():
        m = LINE_RE.match(line)
        if not m:
            continue
        name, kind, val, _ = m.groups()
        if kind == "V":
            volts[name] = float(val)
        else:
            amps[name] = float(val)
    rails = {}
    for name, a in amps.items():
        if name in volts:
            rails[name] = volts[name] * a
    return sum(rails.values()), rails, volts.get("EXT5V", float("nan"))


def sample_loop(stop_evt, interval_s, samples, phase_box):
    t0 = time.monotonic()
    while not stop_evt.is_set():
        ts = time.monotonic() - t0
        try:
            w, rails, ext5v = read_pmic_watts()
            samples.append({
                "t_s": round(ts, 3),
                "phase": phase_box[0],
                "total_w": round(w, 4),
                "ext5v_v": round(ext5v, 4),
                "vdd_core_w": round(rails.get("VDD_CORE", float("nan")), 4),
            })
        except Exception as e:
            print(f"[warn] pmic read failed at t={ts:.1f}s: {e}", file=sys.stderr)
        stop_evt.wait(interval_s)


def integrate_joules(rows):
    if len(rows) < 2:
        return 0.0
    j = 0.0
    for a, b in zip(rows[:-1], rows[1:]):
        dt = b["t_s"] - a["t_s"]
        j += 0.5 * (a["total_w"] + b["total_w"]) * dt
    return j


def main():
    ap = argparse.ArgumentParser(description="Log Raspberry Pi 5 power via vcgencmd pmic_read_adc")
    ap.add_argument("--interval", type=float, default=1.0, help="Sampling interval in seconds (default: 1.0)")
    ap.add_argument("--idle", type=int, default=0, help="Measure idle power for N seconds")
    ap.add_argument("--pre-idle", type=int, default=10, help="Seconds of idle baseline before --run (default: 10)")
    ap.add_argument("--run", type=str, default="", help="Shell command to measure while logging")
    ap.add_argument("--out", type=str, default="pmic_log.csv", help="Output CSV path")
    args = ap.parse_args()

    if not args.idle and not args.run:
        ap.error("Specify either --idle N or --run 'command'")

    # Quick sanity check that vcgencmd works on this machine
    w0, rails0, ext5v0 = read_pmic_watts()
    print(f"PMIC OK: {len(rails0)} matched V*A rails, live board power = {w0:.3f} W (EXT5V = {ext5v0:.2f} V)")

    samples = []
    phase = ["idle"]
    stop_evt = threading.Event()
    th = threading.Thread(target=sample_loop, args=(stop_evt, args.interval, samples, phase), daemon=True)
    th.start()

    try:
        if args.idle:
            print(f"Sampling idle for {args.idle} s at {1/args.interval:.1f} Hz...")
            time.sleep(args.idle)
        else:
            if args.pre_idle > 0:
                print(f"Sampling pre-idle baseline for {args.pre_idle} s...")
                time.sleep(args.pre_idle)
            phase[0] = "run"
            print(f"Running command: {args.run}")
            t_start = time.monotonic()
            rc = subprocess.call(args.run, shell=True)
            wall_s = time.monotonic() - t_start
            phase[0] = "post"
            time.sleep(max(2.0, args.interval * 2))
            print(f"Command finished (rc={rc}) in {wall_s:.2f} s")
    finally:
        stop_evt.set()
        th.join(timeout=5)

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["t_s", "phase", "total_w", "ext5v_v", "vdd_core_w"])
        w.writeheader()
        w.writerows(samples)

    idle_rows = [r for r in samples if r["phase"] == "idle"]
    run_rows = [r for r in samples if r["phase"] == "run"]

    if idle_rows:
        iw = [r["total_w"] for r in idle_rows]
        p_idle = statistics.mean(iw)
        print(f"\nIDLE ({len(iw)} samples): mean={p_idle:.3f} W, min={min(iw):.3f} W, max={max(iw):.3f} W")
        print(f"  -> Projected idle energy: {p_idle * 24 / 1000:.3f} kWh/day = {p_idle * 8760 / 1000:.2f} kWh/year")
    else:
        p_idle = 0.0

    if run_rows:
        rw = [r["total_w"] for r in run_rows]
        dur_s = run_rows[-1]["t_s"] - run_rows[0]["t_s"] if len(run_rows) > 1 else args.interval
        e_tot_j = integrate_joules(run_rows)
        e_above_j = max(0.0, e_tot_j - p_idle * dur_s)
        print(f"\nRUN ({len(rw)} samples, {dur_s:.1f} s): mean={statistics.mean(rw):.3f} W, peak={max(rw):.3f} W")
        print(f"  -> Total energy:       {e_tot_j:.2f} J  ({e_tot_j / 3600:.5f} Wh)")
        print(f"  -> Energy ABOVE idle:  {e_above_j:.2f} J  ({e_above_j / 3600:.5f} Wh)")
        print(f"  -> x23 winter weeks:   {23 * e_above_j / 3600:.3f} Wh above idle")

    print(f"\nSaved {len(samples)} samples to {args.out}")


if __name__ == "__main__":
    main()

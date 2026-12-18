#!/usr/bin/env python3
"""Benchmark Module F (f01 weekly advisor) on Raspberry Pi 5 + Hailo-10H NPU.

Starts `hailo-ollama` (if not already running), calls `qwen2:1.5b` on port 8000
with the exact f01 v3 weekly building digest prompt (1 cold load + 3 warm runs),
and logs real Pi 5 PMIC power via `vcgencmd pmic_read_adc` continuously in a
background thread.

Note on power rails:
  `vcgencmd pmic_read_adc` captures all 12 matched Pi 5 PMIC rails (SoC/CPU/RAM/IO).
  External 5V PCIe HAT draw (Hailo-10H NPU, typically ~1.5-2.5 W active during
  1.5B inference per Hailo-10H datasheet) is NOT included in the internal PMIC
  rails; this script reports BOTH measured Pi 5 PMIC Joules and an explicit
  combined Pi+Hailo conservative estimate (PMIC + 2.5 W active NPU during inference)
  until an inline USB-C meter (FNB58) is attached.
"""
from __future__ import annotations

import csv
import json
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

PAIR_RE = re.compile(r"^\s*([A-Z0-9_]+)_([AV])\s+(current|volt)\(\d+\)=([0-9.]+)([AV])\s*$")

SYSTEM_PROMPT = (
    "You are an optional weekly building-energy advisor for Campus & Facility Management (CFM) at a university. "
    "The heating and sensing controllers run deterministically; you NEVER change setpoints (controller_changes_applied "
    "is always false). Python attaches the exact category and sensor numbers to each room_id afterwards, so you ONLY "
    "write a concise plain-English fleet_summary and a short, realistic on-site check (action_for_cfm) for each chosen room. "
    "Pick 3 to 5 distinct room_ids from the list, ranked by impact (stuck_sensor, overheating_empty, lights_on_empty). "
    "Answer ONLY with compact JSON: "
    '{"fleet_summary": "...", "priority_actions": [{"rank": 1, "room_id": "...", "action_for_cfm": "..."}], "controller_changes_applied": false}'
)


def read_pmic_watts() -> tuple[float, float]:
    out = subprocess.check_output(["vcgencmd", "pmic_read_adc"], text=True, timeout=2)
    amps: dict[str, float] = {}
    volts: dict[str, float] = {}
    for line in out.splitlines():
        m = PAIR_RE.match(line)
        if not m:
            continue
        rail, kind, _, val, _ = m.groups()
        if kind == "A":
            amps[rail] = float(val)
        elif kind == "V":
            volts[rail] = float(val)
    total_w = sum(volts[r] * amps[r] for r in set(amps) & set(volts))
    vdd_core_w = volts.get("VDD_CORE", 0.0) * amps.get("VDD_CORE", 0.0)
    return total_w, vdd_core_w


class PowerSampler:
    def __init__(self, interval_s: float = 0.5):
        self.interval_s = interval_s
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self.phase = "init"
        self._t0 = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._t0 = time.monotonic()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            t = time.monotonic() - self._t0
            try:
                tw, cw = read_pmic_watts()
                self.samples.append({
                    "t_s": round(t, 3),
                    "phase": self.phase,
                    "total_pmic_w": round(tw, 4),
                    "vdd_core_w": round(cw, 4),
                })
            except Exception:
                pass
            self._stop.wait(self.interval_s)


def wait_for_server(url: str, timeout_s: float = 20.0) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def call_hailo_ollama(model: str, system_prompt: str, user_prompt: str) -> dict:
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 320},
    }).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8000/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    elapsed = time.monotonic() - t0
    data = json.loads(raw)
    data["_wall_s"] = round(elapsed, 3)
    return data


def phase_stats(samples: list[dict], phase: str) -> dict:
    pts = [s["total_pmic_w"] for s in samples if s["phase"] == phase]
    if not pts:
        return {"n": 0, "mean_w": 0.0, "max_w": 0.0}
    return {
        "n": len(pts),
        "mean_w": round(sum(pts) / len(pts), 4),
        "max_w": round(max(pts), 4),
    }


def main() -> None:
    here = Path(__file__).resolve().parent
    digest_path = here / "f01_digest_2026-01-12_v3.json"
    digest = json.loads(digest_path.read_text(encoding="utf-8"))
    user_prompt = digest["prompt"]
    model = "qwen2:1.5b"

    sampler = PowerSampler(interval_s=0.5)
    sampler.phase = "idle_pre"
    sampler.start()
    print("[1/4] Measuring 10 s pre-idle baseline (hailo-ollama stopped)...", flush=True)
    time.sleep(10.0)

    print("[2/4] Starting hailo-ollama server...", flush=True)
    sampler.phase = "server_start"
    srv = subprocess.Popen(
        ["hailo-ollama"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    runs = []
    try:
        if not wait_for_server("http://127.0.0.1:8000/api/tags", timeout_s=20.0):
            raise RuntimeError("hailo-ollama failed to start on port 8000")

        sampler.phase = "server_idle"
        time.sleep(5.0)

        for idx, tag in enumerate(["cold_run_1", "warm_run_2", "warm_run_3", "warm_run_4"], start=1):
            print(f"[3/4] Running {tag} ({model} on Hailo-10H)...", flush=True)
            sampler.phase = tag
            res = call_hailo_ollama(model, SYSTEM_PROMPT, user_prompt)
            content = res.get("message", {}).get("content", "")
            eval_count = res.get("eval_count", 0)
            prompt_eval = res.get("prompt_eval_count", 0)
            wall_s = res["_wall_s"]
            tps = round(eval_count / wall_s, 2) if wall_s > 0 and eval_count else 0.0

            # Parse check
            parsed_ok = False
            n_actions = 0
            try:
                txt = content.strip()
                if "```" in txt:
                    txt = txt.split("```")[1]
                    if txt.startswith("json"):
                        txt = txt[4:]
                obj = json.loads(txt.strip())
                parsed_ok = isinstance(obj, dict) and "priority_actions" in obj
                n_actions = len(obj.get("priority_actions", [])) if parsed_ok else 0
            except Exception:
                pass

            runs.append({
                "run": tag,
                "wall_s": wall_s,
                "prompt_tokens": prompt_eval,
                "gen_tokens": eval_count,
                "tok_per_s": tps,
                "json_valid": parsed_ok,
                "n_actions": n_actions,
                "output_preview": content[:300],
            })
            print(
                f"    wall={wall_s:.2f}s  prompt_tok={prompt_eval}  gen_tok={eval_count}  "
                f"tok/s={tps:.2f}  json_ok={parsed_ok} ({n_actions} actions)",
                flush=True,
            )
            sampler.phase = "between_runs"
            time.sleep(2.0)

    finally:
        print("[4/4] Stopping hailo-ollama and logging 8 s post-idle...", flush=True)
        srv.send_signal(signal.SIGTERM)
        try:
            srv.wait(timeout=10)
        except subprocess.TimeoutExpired:
            srv.kill()
        sampler.phase = "idle_post"
        time.sleep(8.0)
        sampler.stop()

    # Save raw power CSV
    csv_path = here / "pi5_f01_hailo_power.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["t_s", "phase", "total_pmic_w", "vdd_core_w"])
        w.writeheader()
        w.writerows(sampler.samples)

    idle_pre = phase_stats(sampler.samples, "idle_pre")
    srv_idle = phase_stats(sampler.samples, "server_idle")
    idle_post = phase_stats(sampler.samples, "idle_post")
    base_w = idle_pre["mean_w"]

    warm_runs = [r for r in runs if r["run"].startswith("warm_")]
    summary_runs = []
    for r in runs:
        ps = phase_stats(sampler.samples, r["run"])
        pmic_j = ps["mean_w"] * r["wall_s"]
        pmic_delta_j = max(0.0, (ps["mean_w"] - base_w) * r["wall_s"])
        # Conservative Hailo-10H PCIe active draw adder (2.5 W during inference)
        hailo_est_j = 2.5 * r["wall_s"]
        r_out = dict(r)
        r_out["pmic_mean_w"] = ps["mean_w"]
        r_out["pmic_delta_w"] = round(ps["mean_w"] - base_w, 4)
        r_out["pmic_total_j"] = round(pmic_j, 2)
        r_out["pmic_delta_j"] = round(pmic_delta_j, 2)
        r_out["est_total_with_hailo2p5w_j"] = round(pmic_delta_j + hailo_est_j, 2)
        summary_runs.append(r_out)

    warm_wall_avg = sum(r["wall_s"] for r in warm_runs) / max(1, len(warm_runs))
    warm_pmic_delta_j = sum(r["pmic_delta_j"] for r in summary_runs if r["run"].startswith("warm_")) / max(1, len(warm_runs))
    warm_comb_j = sum(r["est_total_with_hailo2p5w_j"] for r in summary_runs if r["run"].startswith("warm_")) / max(1, len(warm_runs))

    report = {
        "model": model,
        "hardware": "Raspberry Pi 5 (16 GB) + AI HAT+ 2 (Hailo-10H)",
        "pmic_idle_pre_w": idle_pre["mean_w"],
        "pmic_server_idle_w": srv_idle["mean_w"],
        "pmic_idle_post_w": idle_post["mean_w"],
        "warm_mean_wall_s": round(warm_wall_avg, 3),
        "warm_mean_pmic_delta_j_per_week": round(warm_pmic_delta_j, 2),
        "warm_mean_comb_with_hailo2p5w_j_per_week": round(warm_comb_j, 2),
        "winter_23wk_pmic_delta_wh": round((warm_pmic_delta_j * 23) / 3600.0, 4),
        "winter_23wk_comb_wh": round((warm_comb_j * 23) / 3600.0, 4),
        "runs": summary_runs,
    }
    json_path = here / "pi5_f01_hailo_bench.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== PI 5 + HAILO-10H MODULE F (f01) SUMMARY ===")
    print(f"PMIC idle pre={idle_pre['mean_w']:.3f} W | server idle={srv_idle['mean_w']:.3f} W | post={idle_post['mean_w']:.3f} W")
    print(f"Warm f01 call: {warm_wall_avg:.2f} s | PMIC delta={warm_pmic_delta_j:.2f} J/wk | Est w/ Hailo 2.5W={warm_comb_j:.2f} J/wk")
    print(f"23-week winter total (1 call/wk): PMIC delta={report['winter_23wk_pmic_delta_wh']:.4f} Wh | Est w/ Hailo={report['winter_23wk_comb_wh']:.4f} Wh")
    print(f"Saved: {json_path} and {csv_path}")


if __name__ == "__main__":
    main()

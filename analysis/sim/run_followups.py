"""Follow-up chain (2026-11-24 ~20:30, user request): runs next to the overnight chain (run_overnight.py v3) and
starts each simulation as soon as its input is finished, so all results are there together.

    1. wait until s13v2_timeseries_planner.py has finished (it runs inside the overnight chain)
       -> s13b = simulate_plans.py --source s13v2   (hourly simulation of the time-series plans, a few minutes;
          runs alongside the LLM, which slows the LLM a little for those minutes)
       -> s15_compare_planners.py                    (table with s09c, s12b, s13b)
    2. wait until the overnight chain (run_overnight.py: Qwen2.5 rest, Qwen3, Bonsai, s10 summary) has finished
       -> s10b = simulate_plans.py --source s10       (hourly simulation of the LLM plans)
       -> s15_compare_planners.py                    (final table with every planner)
A step only starts if its input file was written after this script started (otherwise: logged and skipped). A failing
step is logged and the chain goes on. Output is shown and appended to analysis/sim/out/followups_log.txt. While it runs
it asks Windows not to sleep (per-process request, no setting changed).
"""
import ctypes
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

os.chdir(r"C:\InternshipUT")
PY = r".\.venv\Scripts\python.exe"
OUT = Path("analysis/sim/out")
LOG = OUT / "followups_log.txt"
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}
T_START = time.time()


def note(text):
    line = f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S}  {text} ====="
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def running(fragment):
    q = ("Get-CimInstance Win32_Process -Filter \"Name = 'python.exe'\" | "
         f"Where-Object {{ $_.CommandLine -like '*{fragment}*' }} | Measure-Object | % Count")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", q], capture_output=True, text=True).stdout.strip()
    return out not in ("", "0")


def wait_for(fragment):
    note(f"waiting for {fragment} to finish (checked every 60 s)")
    while running(fragment):
        time.sleep(60)
    note(f"{fragment} is no longer running")


def fresh(path):
    return path.exists() and path.stat().st_mtime > T_START


def run(name, cmd):
    note(f"START {name}")
    with open(LOG, "a", encoding="utf-8") as f:
        p = subprocess.Popen([PY, *cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=ENV)
        for line in p.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            f.write(line)
            f.flush()
        rc = p.wait()
    note(f"DONE  {name}" if rc == 0 else f"FAILED {name} (exit {rc}), going on")


ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: no sleep
if not running("s13v2_timeseries_planner.py"):
    note("NOTE: s13 v2 is not running at the start of this script")
wait_for("s13v2_timeseries_planner.py")
if fresh(OUT / "s13v2" / "s13v2_day_predictions.csv"):
    run("s13b (hourly simulation of the s13 v2 plans)", ["analysis/sim/simulate_plans.py", "--source", "s13v2"])
    run("s15 comparison (with s13b)", ["analysis/sim/s15_compare_planners.py"])
else:
    note("SKIPPED s13b: s13v2_day_predictions.csv was not written by this run of s13 v2 (did it fail?)")

wait_for("run_overnight.py")
if fresh(OUT / "s10" / "s10_day_predictions.csv"):
    run("s10b (hourly simulation of the LLM plans)", ["analysis/sim/simulate_plans.py", "--source", "s10"])
    run("s15 comparison (final, all planners)", ["analysis/sim/s15_compare_planners.py"])
else:
    note("SKIPPED s10b: s10_day_predictions.csv was not written after this script started")

ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
note("follow-up chain finished")

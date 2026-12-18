"""Waiter (2026-11-25, user request "yes, after LLMs"): runs s16 once the LLM work is completely finished.

    1. wait until run_followups.py has finished (it waits for the overnight chain -> s10b -> final s15)
    2. s16 = s16_c2_arrival_shift.py   (C2 with its own arrival shifted -1 / +1 / +2 h, hourly simulation, ~1 min)
    3. s15_compare_planners.py         (table again, now with s16 as "sensitivity")
A failing step is logged and the next one still runs. Output is shown and appended to
analysis/sim/out/after_llm_log.txt. While it runs it asks Windows not to sleep (per-process request, no setting changed).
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
LOG = Path("analysis/sim/out/after_llm_log.txt")
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}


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
note("waiting for run_followups.py to finish (checked every 60 s)")
while running("run_followups.py"):
    time.sleep(60)
note("run_followups.py is no longer running")
run("s16 (C2 arrival shifted -1 / +1 / +2 h)", ["analysis/sim/s16_c2_arrival_shift.py"])
run("s15 comparison (with s16)", ["analysis/sim/s15_compare_planners.py"])
ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
note("after-LLM chain finished")

"""Overnight chain (2026-11-24). Version 3 (~20:50, user request): s13 v2 first, then the LLM runs resume.

Version 3: the chain v2 was paused during Qwen2.5 at 780 of 1,817 room-weeks (log checked: 780 lines, all complete
and valid, no duplicates). Step 1 is now s13 v2 (s13v2_timeseries_planner.py, about 3-5 h) instead of s13 v1 (done);
the LLM steps are unchanged and resume. --skip-s13 now skips s13 v2.

Version 2 notes (kept for the record):

Version 2 (user request, 2026-11-24 ~19:30): the Qwen2.5 run was paused at 645 of 1,817 room-weeks (all answers
saved, log checked) so the time-series planners run first on a free CPU (clean timing, results this evening).
    1. s13 time-series planners (never run before; if it fails, the chain logs it and goes on)
    2. s10 Qwen2.5 (resumes: only the room-weeks not yet in answers_qwen25.jsonl)
    3. s10 Qwen3, 4. s10 Bonsai (resumable: re-running this script continues where a run stopped)
    5. s10 --summary (plans and scores of all models from the logs, no LLM calls)
A failing step is reported and the chain goes on with the next one. Each step's output is shown and also appended to
analysis/sim/out/overnight_log.txt. While this script runs it asks Windows not to sleep (a per-process request, no
setting is changed; it ends with the script). Closing the laptop lid may still put it to sleep.
Re-running the whole script also re-runs s13 (about 30 min, outputs overwritten with the same result); use
--skip-s13 to restart only the LLM part.
(Written in Python because Windows blocks .ps1 scripts on this laptop; that setting is left as it is.)
"""
import ctypes
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

os.chdir(r"C:\InternshipUT")
PY = r".\.venv\Scripts\python.exe"
LOG = Path("analysis/sim/out/overnight_log.txt")
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}
STEPS = [
    ("s13 v2 time-series planners", ["analysis/sim/s13v2_timeseries_planner.py", "--note", "s10 paused, CPU free"]),
    ("s10 Qwen2.5 (resume)", ["analysis/sim/s10_llm_planner.py", "--model", "Qwen2.5-1.5B"]),
    ("s10 Qwen3", ["analysis/sim/s10_llm_planner.py", "--model", "Qwen3-1.7B"]),
    ("s10 Bonsai", ["analysis/sim/s10_llm_planner.py", "--model", "Ternary-Bonsai-1.7B"]),
    ("s10 summary", ["analysis/sim/s10_llm_planner.py", "--summary"]),
]
if "--skip-s13" in sys.argv:
    STEPS = STEPS[1:]


def note(text):
    line = f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S}  {text} ====="
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: no sleep
note("chain version 2 started: " + " -> ".join(name for name, _ in STEPS))
for name, cmd in STEPS:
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

ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)      # back to normal sleep behaviour
note("chain finished")

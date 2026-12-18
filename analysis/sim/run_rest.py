"""Rest chain (2026-11-25, user request): everything still to run, in one script, meant for the user's OWN PowerShell
window (outside the Claude app, so an app update cannot stop it; the 09:39 stop was caused by that).

    1. s10 Bonsai        resumes from the last saved answer in out/s10/answers_bonsai.jsonl (about 6.5 h)
    2. s10 --summary     plans and scores of all three LLMs from the saved answers (no LLM calls, a few minutes)
    3. s10b              simulate_plans.py --source s10: hourly simulation of the LLM plans (~1 min; it stops itself
                         if any LLM plan is missing, so an incomplete Bonsai run cannot slip through)
    4. s16               s16_c2_arrival_shift.py: C2 with its own arrival shifted -1 / +1 / +2 h (~1 min)
    5. s15               s15_compare_planners.py: final table of every planner (seconds)
Safety: the script refuses to start if another s10_llm_planner.py is already running (two Bonsai runs writing the same
answers file would create duplicates). A failing step is logged and the next one still runs. Output is shown and
appended to analysis/sim/out/rest_log.txt. While it runs it asks Windows not to sleep (a per-process request, no
setting is changed; closing the lid may still put the laptop to sleep). Safe to re-run: Bonsai resumes, the
other steps are recomputed from the saved data.

Start (in your own PowerShell window):
    cd C:\\InternshipUT
    & '.\\.venv\\Scripts\\python.exe' 'analysis\\sim\\run_rest.py'
"""
import ctypes
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

os.chdir(r"C:\InternshipUT")
PY = r".\.venv\Scripts\python.exe"
LOG = Path("analysis/sim/out/rest_log.txt")
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}
STEPS = [
    ("s10 Bonsai (resume)", ["analysis/sim/s10_llm_planner.py", "--model", "Ternary-Bonsai-1.7B"]),
    ("s10 summary (all three LLMs)", ["analysis/sim/s10_llm_planner.py", "--summary"]),
    ("s10b (hourly simulation of the LLM plans)", ["analysis/sim/simulate_plans.py", "--source", "s10"]),
    ("s16 (C2 arrival shifted -1 / +1 / +2 h)", ["analysis/sim/s16_c2_arrival_shift.py"]),
    ("s15 comparison (final, all planners)", ["analysis/sim/s15_compare_planners.py"]),
]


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


if running("s10_llm_planner.py"):
    print("STOP: another s10_llm_planner.py is still running (e.g. the Bonsai run in the Claude terminal tab).\n"
          "Stop that one first (Ctrl+C in its window), then start this script again. Nothing was started.")
    sys.exit(1)

ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: no sleep
note("rest chain started: " + " -> ".join(name for name, _ in STEPS))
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
note("rest chain finished")
input("\nAll steps done. Press Enter to close this window.")

# `writeup/` — Technical Reports & Traceable Python Diagrams

Contains the final ECO-PhyKAI supervisor reports and the Python scripts that generate both the Word documents and all embedded figures.

## Contents

| File | Description |
|---|---|
| `preliminary_work_ecophykai.docx` | Short technical report summarizing System Design v4 (`s20`–`s23`, `b04`, `f01`), real Raspberry Pi 5 PMIC + Hailo-10H measurements, live 4-mode Thingy:53 ↔ Pi 5 BLE hardware results (`B0`/`B4`/`LOW`/`DEFER` + per-sensor registry), and the Pi 5 T3 adaptive orchestration prototype. |
| `ECOPhyKAI_longterm_design.docx` | Standalone long-term 3-room, 3-tier Cyber-Physical System (CPS) design mapped to `project details/ECO-PhyKAI_BOM_Climate_v1.xlsx`, backed by simulation and hardware evidence. |
| `make_figures.py` | Generates `figures/fig1_current_workflow.png` through `figures/fig4_future_ideal.png` with matplotlib. |
| `make_writeup.py` | Generates `preliminary_work_ecophykai.docx` with `python-docx`. |
| `make_longterm_figures.py` | Generates `figures/fig5_longterm_bom_architecture.png` and `figures/fig6_longterm_t1_t2_t3_workflow.png` with matplotlib. |
| `make_longterm_writeup.py` | Generates the long-term BOM-based CPS Word report with `python-docx`. |
| `figures/` | Rendered PNG diagrams (`fig1`–`fig6`) embedded in the Word reports. |

## Rebuilding Reports & Figures

Run from the repository root (close the `.docx` files in Word first):

```powershell
.venv\Scripts\python.exe writeup\make_figures.py
.venv\Scripts\python.exe writeup\make_writeup.py
.venv\Scripts\python.exe writeup\make_longterm_figures.py
.venv\Scripts\python.exe writeup\make_longterm_writeup.py
```

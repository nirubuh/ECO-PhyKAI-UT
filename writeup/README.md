# Write-up (week of 23–27 November 2026)

| file | what |
|---|---|
| `ECO-PhyKAI_week-report_2026-11-27.docx` | **Main report for the supervisor, short version (5 pages, 2026-11-26, user requests: simpler, no appendix, no I / we / us, a brief 'how each number is calculated' section, and a simple 'how the two methods decide' table, and the names of the concepts behind each number and each decision, in italics, and a short 'why these concepts' explanation).** Problem and study workflow, how each number is calculated, results, system design, future ideal case (Pi / Thingy also switch sensors on and off), limitations and next steps |
| `ECO-PhyKAI_week-report_2026-11-27_full.docx` | the full version (13 pages): adds the robustness table, the per-component table, parameters, rule definitions, failure handling, monitoring. 2026-11-26 (user request): new 2.3 'How each number is calculated' (concept names), 2.4 'Why these concepts', 3.2 'How the two methods decide' (concept names, detailed 'why these choices', Wilson worked example with round numbers); later sections renumbered; table header rows repeat across pages. Older wording still has 'we' / 'our'. Previous version in `backup/` |
| `make_writeup.py` | builds the short .docx with python-docx (installed into `.venv` on 2026-11-26 with the user's approval) |
| `make_writeup_full.py` | builds the full .docx (the first script, output name changed) |
| `make_figures.py` | draws the four diagrams with matplotlib (boxes, arrows and text only; no data read or generated) |
| `figures/` | fig1 current workflow, fig2 system design, fig3 the rules on one day (illustration), fig4 future ideal case |

All numbers in both reports are copied from the step results in `analysis/sim/README.md` and `analysis/baseline/README.md`; nothing is computed.

Rebuild from the project root:
```
.venv\Scripts\python.exe writeup\make_figures.py
.venv\Scripts\python.exe writeup\make_writeup.py
.venv\Scripts\python.exe writeup\make_writeup_full.py
```
Both were checked on 2026-11-26 by looking at every page (a temporary Word export, not kept). Close the .docx in Word before rebuilding, or the save is blocked.

**Correction 2026-11-26 (both reports and `analysis/sim/FINDINGS-model-comparison.md`):** the perfect planner was quoted as "about 3.1–3.3 %". That mixed the s09 oracle without evening turn-down (3.31 %) with C2 + true departure + safeguard (3.12 %, s17). Now: full perfect planner (days, arrival, departure; s17 `oracle_dep_oracle`) about 4.0 % (3.02 / 3.99 / 4.56 %); the new method reaches about three quarters of it (2.92 of 3.99 %). Previous files in `backup/` (`*_pre-oracle-fix*`).

**Added 2026-11-26 (full version only, user request):** section 2.5 'Train and test split' (periods table, what was fixed on train, rolling use during the test, two points to note: room physics uses test-season data; the self-adjusting rule was fixed after the test), and the 'Fair test' row in 2.3 now says the same. The short version is left for the user to edit by hand. Previous full version: `backup/*_pre-split*`.

**Added 2026-11-26 (full version only):** in 3.2 the 'Adapting to habits' row is marked as a proposed addition, not in the 2.9 % / 481 h result (post-hoc VT10adw_sg 2.89 % / 462 h, s19b), and the Wilson bullet gives the status (fixed 1-h wait in the main result; VT10ad_sg 2.84 % / 455 h overreacted; Wilson version designed after the test, to confirm in 2026-27). Previous full version: `backup/*_pre-adaptive-note*`.

**Changed 2026-11-26 (full version only):** lesson 4 in 3.5 now reads 'Watching the sensor matches predicting' (2.92 % / 481 h vs the like-for-like departure-prediction run 2.88 % / 464 h, s19b), and the timeout bullet in 3.2 states the near tie and why the timeout was chosen. Previous full version: `backup/*_pre-lesson-wording*`.

**Updated 2026-11-30 (short version `preliminary_work_ecophykai.docx` + `fig2_system_design.png`):** backed up the 2026-11-26 hand-edited short draft to `backup/preliminary_work_ecophykai_pre-2026-11-30.docx`, updated `make_figures.py` (`fig2`) and `make_writeup.py` (targeting `preliminary_work_ecophykai.docx` directly, preserving no `I/we/us` and concept names in italics) with System Design v4 (`s20`–`s23`, `b04`, `f01 v3`), real Raspberry Pi 5 PMIC + Hailo-10H measurements, live 4-mode Thingy:53 ↔ Pi 5 BLE hardware results (`B0`/`B4`/`LOW`/`DEFER` + modular per-sensor registry), the Pi 5 T3 adaptive orchestration prototype, and T2 consensus sensing explicitly tagged open pending CFM room mapping.

**Added 2026-12-07 (long-term BOM-based design `ECO-PhyKAI_longterm_design_BOM.docx` + `fig5`/`fig6`):** created traceable Python diagram generator `make_longterm_figures.py` (`figures/fig5_longterm_bom_architecture.png`, `figures/fig6_longterm_t1_t2_t3_workflow.png`), technical spec `study-guide/system-design-longterm-bom.md`, and Word generator `make_longterm_writeup.py` -> `ECO-PhyKAI_longterm_design_BOM.docx` (0 first-person pronouns, mapping 100 % of `ECO-PhyKAI_BOM_Climate_v1.xlsx` to System Design v4 + T1/T2/T3 with a separated ~€50 refinements table for supervisor review).

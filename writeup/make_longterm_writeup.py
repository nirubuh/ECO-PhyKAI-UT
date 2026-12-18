"""Standalone long-term BOM-based CPS system design Word report (2026-12-10).

Builds writeup/ECO-PhyKAI_longterm_design_BOM.docx as a completely self-contained
report combining:
  1. Smart-building CPS vision, problem and core logic
  2. Initial experiments and empirical evidence (simulation + real Pi 5 & Thingy:53)
  3. Full 3-tier hardware and network architecture (100% matched to BOM)
  4. Coupled T1 / T2 / T3 workflow and measurement protocol
  5. Phased rollout and suggested minor BOM refinements

Impersonal style (no I / we / us / our), concept names in italics, zero literal
markdown backticks, repeating table headers, and traceable Python figures (fig5 & fig6).

Run from the project root:
    .venv\\Scripts\\python.exe writeup\\make_longterm_figures.py
    .venv\\Scripts\\python.exe writeup\\make_longterm_writeup.py
"""
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).parent
FIG = HERE / "figures"
OUT = HERE / "ECO-PhyKAI_longterm_design_BOM.docx"
ACCENT = RGBColor(0x2E, 0x5E, 0x8C)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
for side in ("left_margin", "right_margin"):
    setattr(sec, side, Cm(2.1))
sec.top_margin, sec.bottom_margin = Cm(1.9), Cm(1.9)

st = doc.styles["Normal"]
st.font.name, st.font.size = "Calibri", Pt(10.5)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
st.paragraph_format.space_after = Pt(5)
st.paragraph_format.line_spacing = 1.12
for name, size, before in [("Heading 1", 15, 13), ("Heading 2", 12, 9), ("Title", 22, 0)]:
    h = doc.styles[name]
    h.font.name, h.font.size, h.font.bold = "Calibri", Pt(size), True
    h.font.color.rgb = ACCENT
    h.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(before), Pt(5)
    h.paragraph_format.keep_with_next = True


def runs(p, text):
    """Parse **bold**, *italic*, and `code` cleanly without leaving literal backticks."""
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)", text):
        if part.startswith("**"):
            p.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and len(part) > 1:
            p.add_run(part[1:-1]).italic = True
        elif part.startswith("`") and len(part) > 1:
            r = p.add_run(part[1:-1])
            r.font.name = "Consolas"
            r.font.size = Pt(9.0)
        elif part:
            p.add_run(part)
    return p


def para(text, style=None, size=None, after=None, align=None):
    p = runs(doc.add_paragraph(style=style), text)
    if size:
        for r in p.runs:
            if r.font.name != "Consolas":
                r.font.size = Pt(size)
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    if align:
        p.alignment = align
    return p


def bullets(items, style="List Bullet"):
    for it in items:
        p = para(it, style=style, after=2.5)
        p.paragraph_format.line_spacing = 1.08


def shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), hex_fill)
    tcPr.append(sh)


def set_row_repeat_and_keep(row, is_header=False):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))
    if is_header:
        trPr.append(OxmlElement("w:tblHeader"))


def table(header, rows, widths_cm, bold_rows=(), size=8.7):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for r_i, row in enumerate([header] + rows):
        set_row_repeat_and_keep(t.rows[r_i], is_header=(r_i == 0))
        for c_i, val in enumerate(row):
            cell = t.rows[r_i].cells[c_i]
            cell.width = Cm(widths_cm[c_i])
            cell.paragraphs[0].text = ""
            p = runs(cell.paragraphs[0], str(val))
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.02
            for r in p.runs:
                r.font.size = Pt(size if r.font.name != "Consolas" else max(7.8, size - 0.5))
                if r_i == 0:
                    r.bold = True
                    r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                elif (r_i - 1) in bold_rows:
                    r.bold = True
            if r_i == 0:
                shade(cell, "2E5E8C")
            elif (r_i - 1) in bold_rows:
                shade(cell, "E9F6EC")
            elif r_i % 2 == 0:
                shade(cell, "F4F6F8")
    for c_i, w in enumerate(widths_cm):
        t.columns[c_i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def figure(path, caption, width_cm=16.5):
    doc.add_picture(str(path), width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.keep_with_next = True
    c = para(caption, size=8.8, after=8, align=WD_ALIGN_PARAGRAPH.CENTER)
    for r in c.runs:
        r.italic = True
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def callout(lines):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_row_repeat_and_keep(t.rows[0], is_header=False)
    cell = t.rows[0].cells[0]
    cell.width = Cm(16.8)
    shade(cell, "EEF4FA")
    cell.paragraphs[0].text = ""
    first = True
    for ln in lines:
        p = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        runs(p, ln)
        p.paragraph_format.space_after = Pt(2.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


# ====================================================================== title
para("ECO-PhyKAI · University of Twente · Use Case 1: Smart Building Climate", size=9.5, after=2)
doc.add_paragraph("Long-Term Cyber-Physical System Design for Smart Buildings", style="Title")
para("3-pilot-room, 3-tier BOM architecture, empirical basis, closed-loop control, and rollout plan", size=11.2, after=10)

callout([
    "**Overview**",
    "**Ultimate goal:** Upgrade existing, fixed-schedule university buildings into **closed-loop Cyber-Physical "
    "Systems (CPS)** — responsive, energy-aware **smart buildings** that continuously link physical room state "
    "(occupancy, temperature, humidity, CO₂, light) through a low-power edge computing stack back to fail-safe "
    "building actuation (heating setbacks, and extensible to CO₂-driven ventilation and lighting/fault management).",
    "**Efficiency KPI:** Reduce the energy of the sensing, processing, and communication pipeline by **≥ 30 %** "
    "compared with always-on baselines, while lowering building heating energy without increasing occupant discomfort.",
    "**Architecture & tasks:** A 3-tier hardware testbed spanning **3 pilot rooms** (3× battery Thingy:53 nodes + 1× "
    "mains-powered nRF5340 DK hub per room, plus 1× bench DK), a **Raspberry Pi 5 + Hailo-10H** building gateway, "
    "and an **NVIDIA Jetson Orin Nano** Tier-3 edge server, fully metered end-to-end across **T1** (energy "
    "observability benchmark), **T2** (physics-grounded compact inference, adaptive modality gating, and consensus "
    "sensing), and **T3** (network-aware adaptive orchestration under Linux `tc netem`).",
])

# ====================================================================== 1
doc.add_heading("1. Smart-building CPS vision, problem and core logic", level=1)
para("Legacy campus buildings operate open-loop: heating follows fixed time schedules regardless of whether rooms "
     "are occupied, while installed sensors poll and transmit every 5 minutes around the clock. Turning these "
     "buildings into **smart buildings** requires a **closed-loop Cyber-Physical System (CPS)** with three tightly "
     "coupled layers: (1) a **physical layer** (room thermodynamics, occupancy, air quality, lighting, and Campus & "
     "Facility Management's [CFM] existing HVAC plant), (2) a **cyber layer** (multi-tier edge sensing, "
     "physics-grounded models, consensus fusion, and network-aware orchestration), and (3) **fail-safe actuation** "
     "(feeding room-level `comfort` or `setback` commands and maintenance advisories back to the building). Because "
     "room temperatures evolve on 15–30 minute timescales, matching sensing and compute rate to physical dynamics "
     "eliminates redundant work while keeping occupants comfortable.")
para("**Core control and sensing mechanisms.** Rather than relying on heavy black-box planners, the cyber layer "
     "applies compact, physics-grounded rules fitted per room and pairs them with event-driven sensing:", after=3)
table(["Function", "Mechanism and underlying concept"], [
    ["Weekday heating plan",
     "Heats a room on weekdays used in at least half of the last 8 same weekdays; university closure blocks are "
     "always set back *(relative frequency, majority threshold)*."],
    ["Morning warm-up",
     "Starts warming before the room's 2nd-percentile historical arrival time using each room's measured warm-up "
     "speed and cooling time constant τ, with a **−2 °C outdoor forecast safety buffer** *(1R1C thermal model, "
     "empirical quantile)*."],
    ["Evening turn-down & adaptation",
     "After 17:00, any heated room empty for *k* consecutive hours is set back until midnight (*k* = 1..4 h). "
     "Per-room *k* steps up over 28 days if the 95 % Wilson lower bound of evening returns exceeds 10 %, and steps "
     "down over 42 days once the 95 % upper bound falls to ≤ 10 % *(event-triggered vacancy timeout, two-way "
     "binomial confidence bounds)*. An instant **all-day safety rule** restores heating immediately on any 15-minute "
     "stay."],
    ["Adaptive & consensus sensing",
     "An always-on µA PIR sensor wakes higher-power modalities (true CO₂) only while occupied *(adaptive-modality "
     "gating)*. After 30 empty minutes, climate reads slow from 5 min to 30 min with an hourly liveness heartbeat "
     "*(send-on-delta deadband, reactive quiet mode)*. Across 3 Thingy:53 nodes per room, 1 active leader and 2 "
     "standby peers feed a *median + residual gate* (`|T_i − med| ≤ 0.8 °C`) to reject single-node drift or "
     "dropouts."],
    ["Fail-safe & off-loop AI advisor",
     "The gateway can only request a lower setback temperature (16 °C floor; optional 15 °C during closures); if it "
     "stops or loses sensor data, the building reverts automatically to Campus & Facility Management's (CFM) "
     "existing schedule. An optional weekly local LLM runs strictly off the control loop — deterministic Python "
     "computes every anomaly count and room ID, and the LLM only formats a short plain-English CFM brief."],
], [3.7, 13.1], size=8.6)

# ====================================================================== 2
doc.add_heading("2. Initial experiments and empirical evidence", level=1)
para("Before scaling to a full 3-room hardware testbed, every control rule, sensing policy, and compute-placement "
     "decision was tested using 1.5 years of existing UT campus sensor logs (72 main rooms, 7 metered buildings, "
     "and KNMI weather) alongside live bench benchmarks on a Raspberry Pi 5 + Hailo-10H and a Nordic Thingy:53.")

doc.add_heading("2.1 Heating-control simulation: why simple physics rules beat AI planners", level=2)
para("To compare heating planners fairly without modifying campus radiators, each room was modeled with a simple "
     "1R1C thermal model fitted to its own cool-downs (time constant τ), warm-up speed, and median occupied comfort "
     "temperature. Every planner was tuned on winter 2024-25 only and tested once out-of-sample on winter 2025-26 "
     "(16 °C setback floor, central τ, walk-forward with no look-ahead, and the instant all-day safety rule). Each "
     "method was scored on two metrics: **heating energy saved** relative to today's schedule and **extra cold "
     "occupied hours** (people present in a room made > 0.5 °C colder than comfort by the plan).")
table(["Heating planner", "How it decides", "Heat saved", "Cold hours"], [
    ["Starting-point rule", "Heats on weekdays used in recent weeks; no evening turn-down", "2.70 %", "773"],
    ["AI language models", "Weekly LLM prompted to generate per-room heating schedules", "1.3–2.0 %", "1,200–1,600"],
    ["Forecasting models", "Time-series models predicting future room occupancy", "2.0–2.4 %", "1,000–1,200"],
    ["Statistical model", "Logistic model predicting used days from past patterns", "1.7–2.7 %", "800–1,000"],
    ["Pre-declared physics rules", "Earlier morning warm-up (90 % on-time) + 1 h empty timeout after 17:00",
     "2.92 %", "481"],
    ["Refined rules (post-hoc*)", "Unified 17:00 timeout + two-way Wilson wait + −2 °C weather buffer",
     "3.00 %", "452"],
    ["Refined + 15 °C closures (post-hoc*)", "Adds 15 °C floor during closures / ≥ 24 h setbacks + holiday-skip",
     "3.48–3.60 %", "438–441"],
    ["Perfect-information oracle", "Knows exact future arrivals and departures (16 °C physical ceiling)",
     "~4.0 %", "—"],
], [4.6, 7.2, 2.3, 2.7], bold_rows=(4, 5), size=8.4)
para("Across 7 metered campus buildings (4,474 MWh weather-dependent winter heat, Oct 2025 – early Mar 2026), the "
     "pre-declared rules save about **131 MWh** (~75 % of the 4.0 % physical ceiling on already-scheduled buildings) "
     "while cutting cold hours by **38 %** vs the starting rule; AI and forecasting planners performed worse on both "
     "energy and comfort. *Post-hoc refinements (3.00–3.60 %, ~134–161 MWh) were designed after inspecting 2025-26 "
     "and require winter 2026-27 for clean out-of-sample confirmation; even under a +2 °C warm weather-forecast "
     "error, the refined rules maintain 3.03 % saving and 476 cold hours.", size=9.2)

doc.add_heading("2.2 Gateway power and payback (Raspberry Pi 5 + Hailo-10H)", level=2)
para("Gateway energy was measured directly on a default-OS Raspberry Pi 5 using its on-board power monitor "
     "(`vcgencmd pmic_read_adc`, summing 12 matched voltage × current rails):")
bullets([
    "**Idle gateway draw:** **1.621 W** PMIC average (14.2 kWh/year per building; conservative 1.5× wall-plug "
    "estimate: **2.43 W / 21.3 kWh/year**).",
    "**Heating-controller compute:** Replaying the full 72-room × 23-week winter controller 200 times measured "
    "**108.5 ms** wall time and **0.137 J** above idle per entire winter (11.8 µJ/room-day) — effectively zero "
    "compute overhead.",
    "**Optional off-loop weekly AI advisor (Hailo-10H):** Running the real weekly campus anomaly digest on "
    "`qwen2:1.5b` (Hailo-10H NPU) took **38.1 s** warm (~7.6 tok/s) with **0.00 J** extra Pi CPU PMIC draw, "
    "costing **~0.61 Wh/winter** including a conservative 2.5 W NPU PCIe estimate (CPU-only `Qwen3-1.7B`: ~1.7 "
    "Wh/winter, 100 % factual accuracy once Python owns all numbers and room IDs).",
    "**Energy payback:** Across 7 buildings, full-year gateway electricity (99.4 kWh PMIC / 149.2 kWh wall estimate) "
    "is paid back in **2.3–4.2 hours** of winter heating savings (**1,315–1,619 : 1** energy return).",
])

doc.add_heading("2.3 Adaptive sensing: 5-month campus replay and live Thingy:53 BLE test", level=2)
para("Reactive quiet mode (after 30 empty minutes at any hour, slow climate reads from 5 min to 30 min while "
     "keeping a 1 h heartbeat and instant wake on occupancy) was validated in two complementary ways:")
bullets([
    "**5-month campus replay (79 existing sensors, 4.43M messages):** Cuts climate sensor reads by **50.0 %** "
    "(**−61.6 %** on Elsys) and radio traffic to **12.8 %** of always-on (40.9 vs 319.9 msgs/day), with **0.067 °C** "
    "temperature MAE and **0.0 %** occupancy error.",
    "**Live Thingy:53 ↔ Pi 5 BLE hardware test:** Custom Zephyr firmware (`EcoPhyKAI`, real BME688 + ADXL362 + "
    "modular `SENSOR <NAME> ON|OFF` per-sensor registry) was flashed onto a Thingy:53 and stepped live over BLE "
    "across 4 modes (96 virtual 5-min slots at 0.3 s/slot, replayed weekday occupancy, scaled to 24 h):",
])
table(["Live Thingy:53 mode", "BME688 reads / day", "BLE packets / day", "MCU active time / day",
       "Calibrated active energy vs B0"], [
    ["B0 (always-on baseline)", "288.0", "288.0 (25.1 KB)", "675.2 ms", "baseline (0.0 %)"],
    ["B4 (reactive quiet mode)", "149.9 (−48.0 %)", "52.9 (−81.6 %)", "321.8 ms (−52.3 %)", "−55.8 %"],
    ["LOW (T3 battery saver)", "34.9 (−87.9 %)", "23.3 (−91.9 %)", "79.3 ms (−88.3 %)", "−88.8 %"],
    ["DEFER (T3 outage batch)", "288.0 (local log)", "2.9 (−99.0 %, 84 B)", "961.5 ms", "−18.2 % (BLE) / −68.4 % (LoRa)"],
], [3.8, 3.0, 3.2, 3.2, 3.6], bold_rows=(1,), size=8.4)
para("On LoRaWAN-class campus radios (20 mJ/TX), live `B4` counts yield **−56.2 %** total pipeline energy "
     "(**−54.0 %** with the weekly LLM), well above the **≥ 30 %** target. Because BLE runs used 30 s accelerated "
     "ticks and datasheet Joule constants, ground-truth microamp sleep and active curves remain to be measured on "
     "a PPK2.", size=9.1)

doc.add_heading("2.4 Network-aware orchestration prototype (T3 on Pi 5)", level=2)
para("The 4-mode T3 decision layer (`local`, `offload`, `fidelity reduction`, `defer`) was tested live on the Pi 5 "
     "against a local HTTP offload target across 7 phases (healthy Wi-Fi, 160 ms delay, 30 % packet loss, backhaul "
     "outage, 18 % node battery, −6 °C critical cold snap, and recovery; network faults software-emulated). Compared "
     "with static always-offload, adaptive orchestration cut modeled node energy by **62.4 %** and backhaul traffic "
     "by **69.1 %**, reduced mean latency from **92.8 ms to 0.7 ms**, eliminated all **14** network failures and "
     "**1** cold-snap safety violation, and delivered **14/14** advisories upon recovery.")
para("**Why these findings motivate the BOM testbed below:** The initial experiments confirm that the control and "
     "sensing rules work, while highlighting five hardware upgrades needed for full validation — ground-truth "
     "PPK2/Otii/FNB58/Korad power meters, true PIR occupancy and event-gated SCD41 CO₂, 3 Thingy:53 nodes per room "
     "for real consensus sensing, and a wired Pi 5 ↔ Jetson Orin Nano link with kernel `tc netem`.", size=9.3)

# ====================================================================== 3
doc.add_heading("3. Full 3-tier hardware and network architecture", level=1)
figure(FIG / "fig5_longterm_bom_architecture.png",
       "Figure 1. Full 3-tier hardware, communication, and T1 energy-measurement architecture across 3 pilot rooms.",
       width_cm=16.5)
para("Every “Must” and “Should” item in “ECO-PhyKAI_BOM_Climate_v1.xlsx” (alongside already-owned boards) maps to "
     "a defined tier, quantity, and task:", after=3)
table(["Tier", "Hardware (Owned + BOM)", "Qty", "Role in architecture", "Task"], [
    ["Tier 1\nNodes", "Nordic Thingy:53 (1 owned + 8 BOM)", "9",
     "3 battery nodes/room (`BME688` T/RH/eCO₂, light, accel); reactive quiet mode + **T2 consensus** (1 leader + "
     "2 standby peers)", "T1, T2"],
    ["Tier 1\nNodes", "Nordic nRF5340 DK (3 room + 1 bench)", "4",
     "Mains-powered room hub in vented enclosure hosting external sensors + 1 dedicated bench development/profiling "
     "board", "T1, T2"],
    ["Tier 1\nSensors", "SCD41 CO₂ + EKMB PIR + SHT45 ref.", "4 ea",
     "Event-gated true CO₂ (~18 mA), always-on µA motion interrupt, and low-drift T/RH calibration reference per room", "T2"],
    ["Tier 1\nDeploy", "5 V USB PSUs, vented boxes, Qwiic/jumpers, 3M Dual Lock", "4 + 1 kit",
     "4 PSUs & vented enclosures + 1 cable/breadboard & 1 mounting kit for safe room mounting (after CFM approval)", "T1, T2"],
    ["Radio", "Nordic nRF52840 Dongle", "2",
     "Dongle #1: Thread Border Router (RCP) / BLE gateway on Pi 5; Dongle #2: packet sniffer for radio-airtime logs", "T1, T3"],
    ["Tier 2\nGateway", "Pi 5 + Hailo-10H (owned) + 4× SD + 500 GB USB SSD", "1",
     "Building gateway: runs heating rules, T2 consensus fusion, T3 orchestrator, off-loop weekly LLM, and SSD "
     "trace logging", "T1–T3"],
    ["Tier 2↔3\nBackhaul", "5-port GbE switch + Cat6 + Jetson Orin Nano (owned)", "1",
     "Tier-3 cloud stand-in for T3 split-inference and heavy baselines under Linux `tc netem` network emulation", "T3"],
    ["T1\nMeters", "2× PPK2, Otii Arc Pro, 2× FNB58, 2× Shelly, Korad PSU", "8",
     "End-to-end ground-truth energy per event across MCU nodes, Pi 5 + Hailo-10H, and Jetson Orin Nano", "T1–T3"],
], [1.7, 4.9, 1.3, 7.4, 1.5], size=8.5)

# ====================================================================== 4
doc.add_heading("4. Coupled T1 / T2 / T3 workflow and measurement protocol", level=1)
figure(FIG / "fig6_longterm_t1_t2_t3_workflow.png",
       "Figure 2. (A) Coupled T1/T2/T3 operational loop and (B) 3-phase deployment roadmap.", width_cm=16.5)
bullets([
    "**T2 Adaptive sensing & consensus:** each room's EKMB PIR remains continuously active (µA) and wakes the "
    "high-power SCD41 CO₂ sensor only while the room is occupied or when Thingy:53 eCO₂ diverges. SHT45 provides "
    "a continuous reference to correct BME688 self-heating. Across the 3 Thingy:53 nodes, the Pi 5 fuses readings "
    "with a median + residual gate to maintain accuracy during single-sensor drift or dropout.",
    "**T3 Network-aware orchestration:** a lightweight decision layer on the Pi 5 monitors real `tc netem` RTT and "
    "packet loss to the Jetson Orin Nano, live node battery voltage, and thermal criticality (*concept: context-aware "
    "compute placement*). Under freezing or cold occupied conditions (`CRITICAL`), it enforces deterministic *local "
    "inference* with full sensing; during outages or severe loss in empty rooms, it triggers *deferred batching* "
    "(`MODE DEFER`) and flushes on recovery; under low battery (`< 25 %`) and non-critical states, it commands "
    "*fidelity reduction* (`MODE LOW`); when link and budget are healthy, it enables *edge offload* to the Jetson.",
    "**T1 Reproducible energy benchmark:** synchronized hardware logging — PPK2 / Otii Arc Pro on MCU nodes, FNIRSI "
    "FNB58 / Shelly Plug S / `pmic_read_adc` on Pi 5 + Hailo-10H, and Korad KA3005P / `tegrastats` on Jetson Orin "
    "Nano — evaluates 5 standardized modes: `M0` always-on baseline (`B0`, 5-min all sensors), `M1` device-only "
    "adaptive (`B4` + PIR-gated CO₂), `M2` edge-assisted rules + consensus, `M3` adaptive split + off-loop LLM, and "
    "`M4` T3 degraded/outage. Results link directly to UT Energy Data building heat meters to verify both the "
    "**≥ 30 %** pipeline-energy KPI and climate-control utility.",
])

# ====================================================================== 5
doc.add_heading("5. Phased rollout and suggested BOM refinements", level=1)
para("Deployment proceeds in three incremental phases with explicit technical exit criteria:", after=3)
table(["Phase", "Scope", "Concrete exit criteria"], [
    ["Phase 1\nBench calibration",
     "1× Thingy:53 + 1× bench DK + Pi 5/Hailo + Jetson + T1 meters on lab desk",
     "PPK2/Otii proof of ≥ 30 % real total-node energy saving (PIR-gated SCD41); FNB58/Korad ground-truth gateway "
     "and server power; BME688 vs SHT45 and eCO₂ vs SCD41 calibration; kernel `tc netem` Pi ↔ Jetson T3 benchmark"],
    ["Phase 2\nSingle-room pilot",
     "3× Thingy:53 + 1× DK (vented box) mounted in 1 CFM room",
     "2 weeks stable Thread/BLE logging to Pi 5 USB SSD; live 3-node consensus verified under injected drift and "
     "dropout; live PIR-gated CO₂ and quiet mode validated against the room's existing CFM sensor"],
    ["Phase 3\n3-room pilot (2026-27)",
     "Scale to 3 rooms (1 library zone + 2 Ravelijn rooms) + CFM BMS link",
     "Full winter 2026-27 heating and comfort trial linked to UT Energy Data heat meters; open UT edge-AI energy "
     "observability benchmark release"],
], [2.9, 5.2, 8.7], size=8.6)

para("**Suggested minor BOM refinements (~€50 total, for review):** four small accessories improve bench "
     "productivity, zero-soldering power profiling, and room-level heating verification:", after=3)
table(["Proposed addition", "Est. cost", "Technical justification"], [
    ["2× 10-pin 1.27 mm IDC SWD ribbon cables", "~€10",
     "Connects the `nRF5340 DK`'s built-in J-Link Debug Out port directly to Thingy:53 for fast flashing, full "
     "network-core recovery, and live RTT debugging over SWD."],
    ["2× JST-PH 2-pin battery cables + USB micro-B cables", "~€10",
     "Connects PPK2 directly to the Thingy:53 battery header in Source Meter mode (3.7 V) with zero soldering and "
     "USB-C disconnected, preventing USB charging from distorting sleep-current traces."],
    ["6× waterproof DS18B20 temperature probes (2/room)", "~€30",
     "Taped to each room's radiator supply and return pipes (wired to the `nRF5340 DK`): supply–return ΔT directly "
     "confirms when radiators actively heat, isolates true free-cooling τ stretches, and detects stuck valves."],
    ["Early CFM BMS & mounting confirmation", "€0",
     "Confirm whether Phase 3 runs advisory-only, central BMS setback writes, or Thread/Matter smart radiator valves "
     "(TRVs considered only if CFM approves physical radiator mounting)."],
], [5.4, 1.5, 9.9], size=8.6)

# footer page numbers
fp = sec.footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
for kind, text in [("begin", None), (None, "PAGE"), ("end", None)]:
    r = fp.add_run()
    if kind:
        fc = OxmlElement("w:fldChar")
        fc.set(qn("w:fldCharType"), kind)
        r._r.append(fc)
    else:
        it = OxmlElement("w:instrText")
        it.set(qn("xml:space"), "preserve")
        it.text = text
        r._r.append(it)
    r.font.size = Pt(9)

doc.save(OUT)
print("written", OUT)

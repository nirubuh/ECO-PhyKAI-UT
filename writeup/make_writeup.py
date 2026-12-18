"""Short write-up as a Word document (updated 2026-11-30 -> writeup/preliminary_work_ecophykai.docx).

Preserves the concise, impersonal style (no I / we / us, no appendix, concept names in italics)
and updates the 2026-11-26 draft with System Design v4 (s20-s23, b04, f01 v3), measured
Raspberry Pi 5 PMIC + Hailo-10H benchmarks, live Thingy:53 <-> Pi 5 BLE hardware results (T1),
and the Pi 5 adaptive orchestration prototype (T3).

All numbers are copied from verified analysis/sim, analysis/baseline, and pi-setup outputs;
nothing is computed here.
Run from the project root:
    .venv\\Scripts\\python.exe writeup\\make_figures.py
    .venv\\Scripts\\python.exe writeup\\make_writeup.py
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
OUT = HERE / "preliminary_work_ecophykai.docx"
ACCENT = RGBColor(0x2E, 0x5E, 0x8C)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
for side in ("left_margin", "right_margin"):
    setattr(sec, side, Cm(2.2))
sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(2.0)

st = doc.styles["Normal"]
st.font.name, st.font.size = "Calibri", Pt(11)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
st.paragraph_format.space_after = Pt(6)
st.paragraph_format.line_spacing = 1.12
for name, size, before in [("Heading 1", 16, 15), ("Heading 2", 13, 11), ("Title", 24, 0)]:
    h = doc.styles[name]
    h.font.name, h.font.size, h.font.bold = "Calibri", Pt(size), True
    h.font.color.rgb = ACCENT
    h.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(before), Pt(6)
    h.paragraph_format.keep_with_next = True


def runs(p, text):
    """Add text with **bold** and *italic* markup."""
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
        if part.startswith("**"):
            p.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and len(part) > 1:
            p.add_run(part[1:-1]).italic = True
        elif part:
            p.add_run(part)
    return p


def para(text, style=None, size=None, after=None, align=None):
    p = runs(doc.add_paragraph(style=style), text)
    if size:
        for r in p.runs:
            r.font.size = Pt(size)
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    if align:
        p.alignment = align
    return p


def bullets(items, style="List Bullet"):
    for it in items:
        p = para(it, style=style, after=3)
        p.paragraph_format.line_spacing = 1.08


def numbered(items):
    for i, it in enumerate(items, 1):
        p = para(f"{i}. {it}", after=3)
        p.paragraph_format.left_indent = Cm(0.6)
        p.paragraph_format.first_line_indent = Cm(-0.6)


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


def table(header, rows, widths_cm, bold_rows=(), size=9.3):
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
                r.font.size = Pt(size)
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


def figure(path, caption, width_cm=16.2):
    doc.add_picture(str(path), width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.keep_with_next = True
    c = para(caption, size=9, after=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    for r in c.runs:
        r.italic = True
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def callout(lines):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_row_repeat_and_keep(t.rows[0], is_header=False)
    cell = t.rows[0].cells[0]
    cell.width = Cm(16.6)
    shade(cell, "EEF4FA")
    cell.paragraphs[0].text = ""
    first = True
    for ln in lines:
        p = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        runs(p, ln)
        p.paragraph_format.space_after = Pt(3)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


# ====================================================================== title
para("ECO-PhyKAI internship · University of Twente", size=10, after=2)
doc.add_paragraph("Occupancy-based heating control for university rooms", style="Title")
para("Preliminary results, hardware benchmarks and system design, 16–30 November 2026", size=12, after=12)

callout([
    "**Summary**",
    "**Heating control (task utility):** the pre-declared rule-based method saves **2.92 %** of room heating "
    "(**~131 MWh** across 7 campus buildings, scale estimate) with **481 cold hours** (**38 % fewer** than the "
    "starting-point rule); AI language models and forecasting models did worse (72 rooms, winter 2025-26). "
    "Post-hoc v4 refinements reach **3.00 % / 452 cold hours** (~134 MWh), and an optional 15 °C floor during "
    "closures and long setbacks reaches **3.48–3.60 % / 438–441 cold hours** (156–161 MWh; to be confirmed in "
    "winter 2026-27).",
    "**Sensing and AI pipeline (≥ 30 % project target):** reactive quiet sensing cuts climate reads by **50.0 %** "
    "and radio messages to **12.8 %** of always-on (5-month campus replay). Verified live on a **Thingy:53 + "
    "Raspberry Pi 5** over Bluetooth LE: **−48.0 %** BME688 reads, **−81.6 %** BLE packets, **−52.3 %** MCU "
    "active time, and **−55.8 %** active energy (**−56.2 %** LoRaWAN-class total pipeline).",
    "**Measured gateway hardware:** the Raspberry Pi 5 runs at **1.621 W** PMIC idle (~14–21 kWh/year) and executes "
    "the 72-room winter controller in **0.11 s** (**0.137 J**). Full-year gateway electricity is paid back in "
    "**2–4 hours** of winter heating savings (**> 1,300 : 1** energy return). An optional weekly advisory LLM on "
    "Hailo-10H adds **~0.61 Wh/winter** with **0.00 J** Pi CPU delta and stays off the control loop.",
    "**Next:** link to CFM heating control, obtain the room-to-building map (also required for multi-sensor "
    "consensus sensing), record ground-truth microamp / wall-plug curves with external meters, and run a real trial "
    "in winter 2026-27.",
])

# ====================================================================== 1
doc.add_heading("1. The problem and the study", level=1)
para("University rooms are heated even when nobody is there, because the heating follows a fixed schedule and has "
     "**no link to the room sensors** (Figure 1A). At the same time, campus sensors poll and transmit every 5 minutes "
     "around the clock, even in empty rooms at night. ECO-PhyKAI targets **≥ 30 % energy reduction in the AI and "
     "sensing pipeline** (sensing, processing, communication) while preserving or improving building climate-control "
     "utility. The study used 1.5 years of existing UT sensor data to compare heating planners (Figure 1B), then "
     "measured the gateway and sensing pipeline on real Raspberry Pi 5 and Nordic Thingy:53 hardware.")
figure(FIG / "fig1_current_workflow.png", "Figure 1. Today's operation (A) and the workflow of the offline study (B).")
para("Each planning method was tuned on winter 2024-25 and **tested once on winter 2025-26**. A room physics model "
     "scored **energy saved** compared with today and **cold hours** (people present in a room made too cold by "
     "the plan).")

# ====================================================================== 2
doc.add_heading("2. How each number is calculated", level=1)
para("All figures come from measured campus data, hardware benchmarks and simple physics; only AC/DC wall-plug "
     "losses, Hailo PCIe rail draw and Thingy:53 microamp sleep currents remain estimated until external power meters "
     "are attached. The room model is identical for every planner, so differences come only from their schedules.")
table(["Number", "Concept and calculation"], [
    ["Energy saved (%)",
     "*Concept: 1R1C thermal model (Newton's law of cooling), degree-hours.* "
     "**Physics:** a room's heat loss is proportional to the indoor–outdoor temperature difference. *Today* is the "
     "measured room temperature; the *plan* is simulated hour by hour: in a set-back hour the room cools towards "
     "outdoor temperature at its own measured rate (time constant τ), floored at 16 °C (15 °C also tested for long "
     "setbacks), and before expected arrival it warms at its measured warm-up speed. "
     "**Saving = 1 − Σ(T plan − T outdoor) ÷ Σ(T today − T outdoor)** over all measured hours. Room size and radiator "
     "power cancel out."],
    ["Room parameters",
     "*Concept: exponential-decay fit, median, sensitivity cases.* "
     "τ is fitted on each room's cool-downs in empty periods, warm-up speed on its warm-ups, and comfort temperature "
     "is its median occupied temperature. Because τ is uncertain, every result is computed for optimistic, central "
     "and pessimistic τ; tables show the central case."],
    ["Cold hours",
     "*Concept: comfort-violation hours, counterfactual vs measured.* "
     "Hours with a real stay (presence for ≥ 15 minutes) in which simulated temperature is > 0.5 °C below comfort "
     "**while measured temperature was not**. Only discomfort caused by the plan is counted."],
    ["Fair test",
     "*Concept: train/test split, out-of-sample test, walk-forward (no look-ahead).* "
     "Pre-declared rules were tuned on 2024-25 only (1 Aug 2024 – 31 Aug 2025), then run once on 2025-26 (scored "
     "1 Oct 2025 – 4 Mar 2026) using only data available up to each decision. Room physics (τ, warm-up speed) also "
     "uses test-season data, identically across all methods. Refinements designed after seeing 2025-26 (v4, 15 °C "
     "closure floor) are flagged as *post-hoc* and require winter 2026-27 for clean confirmation."],
    ["Perfect planner",
     "*Concept: oracle (perfect-information) benchmark.* "
     "Same simulation built from true test-winter occupancy (used days, arrival and departure): the physical ceiling, "
     "about 4.0 % (3.0–4.6 % across τ cases) at a 16 °C floor."],
    ["Heat saved (MWh)",
     "*Concept: energy signature, change-point regression on degree-days.* "
     "Each building's daily heat vs outdoor temperature (2024-25) is fitted as **heat = base load + b × "
     "max(0, T balance − T outdoor)**. Removing base load (hot water, losses) leaves weather-dependent heat (~70 %, "
     "4,474 MWh across 7 buildings). **MWh = saving % × weather-dependent heat**."],
    ["Pi power & payback",
     "*Concept: on-board PMIC telemetry, energy payback time.* "
     "Measured directly on a default-OS Raspberry Pi 5 via `vcgencmd pmic_read_adc` across 12 matched V×A rails: "
     "**1.621 W** idle (**14.2 kWh/yr**; conservative 1.5× wall-plug estimate **2.43 W / 21.3 kWh/yr**) and "
     "**0.137 J** per 72-room winter for the controller (200-season replay). Payback = full-year gateway electricity "
     "÷ daily winter heat saved."],
    ["Sensor replay & BLE benchmark",
     "*Concept: trace-driven replay, send-on-delta (deadband) with heartbeat, hardware cycle counters.* "
     "Five months of campus messages (79 sensors, 4.43M messages) were replayed through each sensing rule. On real "
     "Thingy:53 + Pi 5 hardware, 96 virtual 5-minute slots were run at 0.3 s/slot (~30 s/mode) with a fixed weekday "
     "occupancy trace, logging real BME688 reads, BLE packets/bytes and nRF5340 active microseconds (`act_us`), scaled "
     "to 24 h and paired with datasheet Joule constants until a PPK2 meter is attached."],
], [3.4, 13.2], size=9.0)
para("**Why these concepts.** Each is the simplest method that answers its question with existing data (room "
     "sensors, building heat meters, weather) and real edge hardware without needing unavailable wall or radiator "
     "blueprints.", after=4).paragraph_format.keep_with_next = True
bullets([
    "**Simple physics, fitted per room:** one cooling constant per room, learned from its own empty periods; room "
    "size and radiator power cancel out in the saving ratio.",
    "**Cold hours next to savings:** saving energy is trivial if rooms are left cold, so comfort cost is always paired "
    "with energy saved.",
    "**Fair test, oracle ceiling and post-hoc labels:** testing on an unseen year guards against overfitting, the "
    "oracle shows proximity to the physical limit, and post-hoc refinements are kept separate for 2026-27 validation.",
    "**Change-point fit for buildings:** separates space heating from hot water and fixed losses without extra meters.",
    "**Hardware counters plus replay:** campus replay captures real 5-month winter temperature swings, while the live "
    "Thingy:53 and Pi 5 tests verify real firmware, radio packets and gateway watts.",
])

# ====================================================================== 3
doc.add_heading("3. Heating control results", level=1)
para("Every method includes a safety rule: if a 15-minute stay occurs in a set-back room, heating switches back on "
     "immediately.")
table(["Method", "What it does", "Energy saved", "Cold hours"], [
    ["Simple rule (starting point)", "Heats a room on weekdays used in recent weeks", "2.70 %", "773"],
    ["AI language models", "Asked each week to plan every room", "1.3–2.0 %", "1,200–1,600"],
    ["Forecasting models", "Predict room use from its history", "2.0–2.4 %", "1,000–1,200"],
    ["Statistical model", "Predicts used days from past patterns", "1.7–2.7 %", "800–1,000"],
    ["Arrival + departure prediction", "Predicts when people arrive and leave", "2.88 %", "464"],
    ["New method (pre-declared)", "Earlier morning warm-up; evening turn-down after 1 h empty from 17:00",
     "2.92 %", "481"],
    ["System Design v4 (post-hoc*)", "Unified 17:00 timeout + two-way Wilson wait + −2 °C weather buffer",
     "3.00 %", "452"],
    ["v4 + 15 °C long-setback floor (post-hoc*)", "15 °C floor during closures / ≥ 24 h setbacks + holiday-skip",
     "3.48–3.60 %", "438–441"],
], [4.5, 6.9, 2.5, 2.7], bold_rows=(5, 6))
para("*Post-hoc rows were designed after inspecting 2025-26 and must be confirmed cleanly on winter 2026-27. "
     "Even under a +2 °C warm weather-forecast error, v4 achieves 3.03 % / 476 cold hours (still beating the "
     "exact-weather pre-declared baseline on both metrics).", size=9.2)
para("The pre-declared method changes only when a room is heated during the day: it selects heated weekdays identically "
     "to the simple rule (used on at least half of the last 8 same weekdays), starts warming up earlier in the morning "
     "(tuned for 90 % on-time warmth in 2024-25), and watches the presence sensor after 17:00 to turn heating down "
     "after 1 empty hour. A perfect-information oracle reaches about 4.0 % at a 16 °C floor, so the rule-based "
     "design already captures roughly three quarters of the physical ceiling; its lead holds across 15, 16 and 17 °C "
     "floors and all τ cases.")
para("**How the simple rule and System Design v4 decide.** Neither uses a heavy model; both count the room's own "
     "recent history.", after=4).paragraph_format.keep_with_next = True
table(["Decision", "Simple rule", "System Design v4 (rules)"], [
    ["Heat the room today?",
     "Heats if used on ≥ 50 % of the last 8 same weekdays *(relative frequency, majority threshold)*",
     "Same, plus university closure blocks always set back (holiday-skip look-back optional)"],
    ["When to start warming up?",
     "20th percentile of past arrival times *(empirical quantile)*",
     "2nd percentile arrival (90 % on-time target) + physics lead time with **−2 °C forecast buffer** "
     "*(conservative thermal lead-time)*"],
    ["When to turn down in the evening?",
     "No evening turn-down *(fixed schedule)*",
     "**Unified 17:00 rule:** any heated room (normal day, no-show day, or brief visit on a setback day) turns down "
     "after *k* empty hours *(event-triggered vacancy timeout)*"],
    ["Adapting to habits",
     "None",
     "**Two-way Wilson wait (*k* = 1..4 h):** steps up over 28 d if 95 % lower bound > 10 % returns; steps back down "
     "over 42 d if 95 % upper bound ≤ 10 % *(binomial confidence bounds; zero oscillation)*"],
], [3.6, 5.6, 7.4], size=9.1)
para("**In energy.** Across 7 metered campus buildings (4,474 MWh weather-dependent heat, Oct 2025 – early Mar 2026), "
     "the pre-declared method saves **~131 MWh** (range 101–186 MWh), v4 saves **~134 MWh**, and the optional 15 °C "
     "long-setback floor saves **156–161 MWh** (scale estimates pending the room-to-building map). Measured Pi 5 "
     "electricity for 7 buildings is **99.4 kWh/yr** PMIC (**149.2 kWh/yr** at 1.5× wall estimate), giving an energy "
     "return of **1,315–1,619 : 1** and a payback of **2.3–4.2 hours**.")
para("**Main lessons:**", after=2)
numbered([
    "**Timing within the day matters most:** earlier warm-up cuts cold hours nearly in half; the unified evening "
    "timeout recovers energy across regular evenings, no-shows and brief setback-day visits with one simple rule.",
    "**Watching the sensor matches predicting:** waiting for an empty room matches departure prediction without "
    "needing departure models, and AI planners were unnecessary for control.",
    "**Habits drift between years,** so the two-way confidence bound adapts *k* per room without oscillating.",
])

# ====================================================================== 4
doc.add_heading("4. System design, optional AI advisor and T3 orchestration", level=1)
figure(FIG / "fig2_system_design.png", "Figure 2. System Design v4: adaptive sensors, one measured Pi 5 gateway per "
       "building, optional off-loop AI advisor, and existing CFM heating control.", width_cm=14.8)
bullets([
    "**Fail-safe:** the Pi can only lower a room's setpoint. If the gateway stops or loses data, the building keeps "
    "today's CFM schedule; unknown sensor hours never count as empty.",
    "**Simple, local and measured:** the Pi 5 (default OS) draws **1.621 W** PMIC idle and runs the full 72-room "
    "winter controller in **108.5 ms** (**0.137 J** above idle — 11.8 µJ/room-day).",
    "**Optional weekly AI advisor (off the control loop):** once a week, deterministic Python extracts top anomalies "
    "(stuck sensors, empty overheating, night lights, outages) and supplies every exact number and room ID "
    "(`controller_changes_applied = false` locked by schema). A compact local 1.5–1.7B LLM writes a short "
    "plain-English CFM check brief. Measured live on **Pi 5 + Hailo-10H (`qwen2:1.5b`)**: **38.1 s** warm "
    "(~7.6 tok/s), **0.00 J** Pi CPU PMIC delta, and **~0.61 Wh/winter** including a conservative 2.5 W NPU estimate "
    "(CPU-only `Qwen3-1.7B`: ~1.7 Wh/winter, 100 % factual accuracy once Python owns all numbers).",
    "**Network-aware adaptive orchestration (T3 prototype on Pi 5):** a lightweight decision layer dynamically selects "
    "*local inference*, *edge offload*, *fidelity reduction*, or *deferred batching* based on network RTT/loss, node "
    "battery and thermal criticality (*concept: context-aware compute placement*). Tested live on the Pi 5 across a "
    "7-phase scenario (healthy, 160 ms Wi-Fi, 30 % loss, outage, 18 % battery, −6 °C cold snap, recovery; network "
    "faults software-emulated): compared with static always-offload, adaptive orchestration cuts modeled node energy "
    "by **62.4 %** and backhaul bytes by **69.1 %**, lowers mean latency from **92.8 ms to 0.7 ms**, eliminates all "
    "**14** network failures and **1** cold-snap safety violation, and delivers **14/14** advisories upon recovery.",
])
figure(FIG / "fig3_rules_one_day.png", "Figure 3. How the heating rules act on one heat day (illustration, not measured data).")

# ====================================================================== 5
doc.add_heading("5. Adaptive sensing control: Thingy:53 + Pi 5 implementation", level=1)
figure(FIG / "fig4_future_ideal.png", "Figure 4. Shared occupancy architecture: the Pi 5 gateway orchestrates both "
       "heating and sensing; in each room a Thingy:53 adjusts cadence, radio mode and individual sensors.", width_cm=15.0)
para("Today's campus sensors read and transmit every 5 minutes even in empty rooms. The reactive quiet policy "
     "(`b04`) applies the same *observe-before-predicting* principle on the node: after 30 empty minutes at any hour, "
     "climate reads slow from 5 min to 30 min while keeping an **hourly heartbeat** (1 h dead-sensor detection) and "
     "instant wake on occupancy — no weekly schedule table is needed on the sensor.")
bullets([
    "**5-month campus replay (79 sensors, 4.43M messages):** reactive quiet mode cuts climate reads by **50.0 %** "
    "(**−61.6 %** on Elsys) and radio traffic to **12.8 %** of always-on (40.9 vs 319.9 msgs/day), with **0.0 %** "
    "occupancy error, **0 s** arrival delay and **0.067 °C** temperature MAE.",
    "**Live Thingy:53 ↔ Pi 5 BLE prototype:** custom Zephyr/nRF Connect SDK v3.4.2 firmware (`EcoPhyKAI`, Nordic "
    "`ipc_radio`, 17.2 % flash) reads real **BME688** (temperature/humidity) and **ADXL362** (motion) and lets the "
    "Pi 5 switch modes (`B0`, `B4`, `LOW`, `DEFER`) and individual sensors (`SENSOR <NAME> ON|OFF`, `SENSOR LIST`) "
    "live over BLE without reflashing. Default testing activates only the 2 baseline sensors (`BME688` + `ADXL362`), "
    "while 6 additional modalities (`GAS`, `LIGHT`, `IMU`, `MAG`, `MIC`, `BATT`) are pre-registered OFF in a modular "
    "sensor table for straightforward future expansion.",
])
table(["Live Thingy:53 mode", "BME688 reads / day", "BLE packets / day", "MCU active time / day",
       "Active energy vs B0", "Pi 5 PMIC mean"], [
    ["B0 (always-on baseline)", "288.0", "288.0 (25.1 KB)", "675.2 ms", "baseline (0.0 %)", "1.689 W"],
    ["B4 (adaptive quiet, v4)", "149.9 (−48.0 %)", "52.9 (−81.6 %)", "321.8 ms (−52.3 %)", "−55.8 %*", "1.654 W"],
    ["LOW (T3 fidelity red.)", "34.9 (−87.9 %)", "23.3 (−91.9 %)", "79.3 ms (−88.3 %)", "−88.8 %*", "1.607 W"],
    ["DEFER (T3 batch flush)", "288.0 (local)", "2.9 (−99.0 %, 84 B)", "961.5 ms", "−18.2 % (BLE) / −68.4 % (LoRa)", "1.699 W"],
], [3.6, 2.7, 2.9, 2.7, 2.7, 2.0], bold_rows=(1,), size=8.8)
para("*Hardware counts (reads, packets, bytes, `act_us`) were measured directly on the Thingy:53 over 96 accelerated "
     "ticks (~30 s/mode, flat desk temperature, replayed weekday occupancy) and scaled to 24 h; Joule reductions use "
     "datasheet constants pending PPK2 microamp profiling. On LoRaWAN-class radios (20 mJ/TX), live B4 counts yield "
     "**−56.2 %** total pipeline energy (**−54.0 %** with the weekly LLM), exceeding the ECO-PhyKAI **≥ 30 %** target.",
     size=9.0)

# ====================================================================== 6
doc.add_heading("6. Limitations and next steps", level=1)
para("**Limitations:** heating savings come from a room thermal model rather than sub-metered rooms; post-hoc "
     "refinements (v4, 15 °C floor) were evaluated after inspecting 2025-26 and await clean confirmation in 2026-27; "
     "building MWh figures are scale estimates without the CFM room-to-building map; multi-sensor **consensus sensing "
     "(T2)** remains **open** because room-level co-location cannot be assumed from temperature correlation alone; "
     "Pi 5 wall-plug / Hailo PCIe rail power and Thingy:53 microamp sleep curves still require external meters "
     "(USB-C meter, Nordic PPK2); and T3 network faults were software-emulated.")
para("**Next steps:**", after=2)
numbered([
    "Confirm the per-room setback interface and obtain the sensor-to-room/building map from Campus & Facility "
    "Management (unlocking building-exact kWh and genuine multi-sensor consensus sensing).",
    "Attach a Nordic PPK2 to the already-flashed Thingy:53 and an inline USB-C meter to the Pi 5 + Hailo-10H to "
    "replace datasheet and PMIC-only estimates with ground-truth current and wall-power curves (no reflashing needed).",
    "Extend the live T3 orchestrator with kernel `tc netem` shaping and optional Thingy:53 modalities (`LIGHT`, `GAS`, "
    "`BATT`) using the modular sensor registry already in place.",
    "Run a small real-room trial in winter 2026-27 alongside building heat meters as the clean out-of-sample "
    "validation of System Design v4.",
])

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

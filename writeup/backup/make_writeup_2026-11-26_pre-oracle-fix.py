"""Week write-up as a Word document, SHORT version (2026-11-26, user request: simpler, no appendix; the 9-page
version is make_writeup_full.py -> ..._full.docx).
Combines analysis/sim/FINDINGS-model-comparison.md and study-guide/system-design-technical.md, adds the current
workflow and the future ideal case. Figures from writeup/make_figures.py. All numbers are copied from the step results
documented in analysis/sim/README.md and analysis/baseline/README.md; nothing is computed here.
Run from the project root: .venv\\Scripts\\python.exe writeup\\make_writeup.py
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
OUT = HERE / "ECO-PhyKAI_week-report_2026-11-27.docx"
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
for name, size, before in [("Heading 1", 16, 16), ("Heading 2", 13, 12), ("Title", 24, 0)]:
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


def table(header, rows, widths_cm, bold_rows=(), size=9.5):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for r_i, row in enumerate([header] + rows):
        for c_i, val in enumerate(row):
            cell = t.rows[r_i].cells[c_i]
            cell.width = Cm(widths_cm[c_i])
            cell.paragraphs[0].text = ""
            p = runs(cell.paragraphs[0], str(val))
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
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


def figure(path, caption, width_cm=16.4):
    doc.add_picture(str(path), width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.keep_with_next = True
    c = para(caption, size=9, after=10, align=WD_ALIGN_PARAGRAPH.CENTER)
    for r in c.runs:
        r.italic = True
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def callout(lines):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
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
para("Initial results and system design · week report, 23–27 November 2026", size=12, after=14)

callout([
    "**Summary**",
    "**Result:** a simple rule-based method saves **2.9 %** of room heating with **38 % fewer cold hours** than the "
    "starting-point rule. AI language models and forecasting models did worse (simulation, 72 rooms, winter 2025-26).",
    "**In energy:** about **131 MWh** of heat in 7 campus buildings over one winter (scale estimate).",
    "**System:** one Raspberry Pi 5 per building runs the rules; it pays for its own energy in less than a day and is "
    "fail-safe.",
    "**Next:** link to the heating control, a real trial in winter 2026-27, and later switching the sensors "
    "themselves on and off.",
])

# ====================================================================== 1
doc.add_heading("1. The problem and the study", level=1)
para("University rooms are heated even when nobody is there, because the heating follows a fixed schedule and has "
     "**no link to the room sensors** (Figure 1A). The study used 1.5 years of existing sensor data to compare methods "
     "that decide when each room should be heated (Figure 1B).")
figure(FIG / "fig1_current_workflow.png", "Figure 1. Today's operation (A) and the workflow of this study (B).")
para("Each method was tuned on winter 2024-25 and **tested once on winter 2025-26**. A model of each room scored two "
     "things: **energy saved** compared with today, and **cold hours** (people present in a room made too cold by "
     "the plan).")

# ====================================================================== 2
doc.add_heading("2. How each number is calculated", level=1)
para("All figures come from measured data and simple physics; the only estimate is the Pi's power. The room model is the same for every "
     "method, so differences between methods come only from their plans.")
table(["Number", "Concept and calculation"], [
    ["Energy saved (%)",
     "*Concept: 1R1C thermal model (Newton's law of cooling), degree-hours.* "
     "**Physics:** a room's heat loss is proportional to the indoor–outdoor temperature difference. *Today* is the "
     "measured room temperature; the *plan* is simulated hour by hour: in a set-back hour the room cools towards the "
     "outdoor temperature at its own measured rate (time constant τ), never below 16 °C, and before the expected "
     "arrival it warms up at its own measured warm-up speed. "
     "**Saving = 1 − Σ(T plan − T outdoor) ÷ Σ(T today − T outdoor)** over all measured hours. Room size and radiator "
     "power cancel out in this ratio."],
    ["Room parameters",
     "*Concept: exponential-decay fit, median, sensitivity cases.* "
     "τ is fitted on each room's own cool-downs in empty periods, the warm-up speed on its own warm-ups, and "
     "the comfort temperature is its median temperature while occupied. τ is uncertain, so every result is computed "
     "with an optimistic, central and pessimistic τ; tables show the central case."],
    ["Cold hours",
     "*Concept: comfort-violation hours, counterfactual vs measured.* "
     "Hours with a real stay (presence for at least 15 minutes) in which the simulated temperature is more than "
     "0.5 °C below the room's comfort temperature **while the measured temperature was not**. Only discomfort caused "
     "by the plan is counted."],
    ["Fair test",
     "*Concept: train/test split, out-of-sample test, walk-forward (no look-ahead).* "
     "Every rule and model was tuned on 2024-25 only, then run once on 2025-26, using at each decision only data "
     "available at that moment (no look-ahead)."],
    ["Perfect planner",
     "*Concept: oracle (perfect-information) benchmark.* "
     "The same simulation fed with the true occupancy: the upper limit any planner could reach (3.1–3.3 %)."],
    ["Robustness",
     "*Concept: sensitivity analysis.* "
     "The whole simulation re-run with a 15 or 17 °C setback temperature and with other versions of the safety rule."],
    ["Heat saved (MWh)",
     "*Concept: energy signature, change-point regression on degree-days.* "
     "Each building's daily heat against outdoor temperature (2024-25) is fitted as **heat = base load + b × "
     "max(0, T balance − T outdoor)**. The base load (hot water, losses) is removed, leaving the weather-dependent "
     "heat (about 70 %). **MWh = saving % × weather-dependent heat**, 1 October 2025 – 4 March 2026. The range covers "
     "the three τ cases and other base-load choices (summer heat, all heat)."],
    ["Pi payback",
     "*Concept: energy payback time.* "
     "Pi energy per year (2.0–3.6 W × 8,760 h = 18–32 kWh, estimate) ÷ heat saved per day in its building."],
    ["Sensor traffic",
     "*Concept: trace-driven replay, send-on-delta (deadband) with heartbeat.* "
     "The recorded messages of the test months replayed through each sending rule and counted against today's "
     "5-minute messages. The 57 % is the limit if every empty hour (about 69 % of hours) were read every 30 instead "
     "of 5 minutes (0.69 × 5/6)."],
], [3.4, 13.2], size=9.2)
para("**Why these concepts.** Each is the simplest method that answers its question with the data that exists "
     "(room sensors, building heat meters, weather); there is no data on radiators, room sizes or walls.",
     after=4).paragraph_format.keep_with_next = True
bullets([
    "**Simple physics, fitted per room:** the cooling model needs one number per room, learned from its own "
    "data; detailed building models need data that is not available.",
    "**A ratio, not kWh per room:** room size and radiator power cancel out, so they do not need to be known.",
    "**Cold hours next to savings:** saving energy is easy if people are left cold, so the cost is always shown.",
    "**Fair test and perfect planner:** a rule scored on the data it was tuned on always looks good; testing on "
    "an unseen year shows it will hold, and the perfect planner shows how close it comes to the maximum.",
    "**Sensitivity runs:** the result is only convincing if it holds when the uncertain settings change.",
    "**Change-point fit for buildings:** it separates heating from hot water and constant losses without extra "
    "meters; a plain straight-line fit gave impossible negative base loads.",
])

# ====================================================================== 3
doc.add_heading("3. Results", level=1)
para("Every method includes a safety rule: if someone shows up in a room that was supposed to be empty, the heating "
     "switches back on.")
table(["Method", "What it does", "Energy saved", "Cold hours"], [
    ["Simple rule (starting point)", "Heats a room on the weekdays it was used in recent weeks", "2.7 %", "773"],
    ["AI language models", "Asked each week to plan every room", "1.3–2.0 %", "1,200–1,600"],
    ["Forecasting models", "Predict room use from its history", "2.0–2.4 %", "1,000–1,200"],
    ["Statistical model", "Predicts used days from past patterns", "1.7–2.7 %", "800–1,000"],
    ["Arrival + departure prediction", "Predicts when people arrive and leave", "2.9 %", "450"],
    ["New method", "Warms up a bit earlier in the morning; in the evening, turns the heating down once the room "
     "has been empty for 1 hour", "2.9 %", "481"],
], [4.2, 7.4, 2.4, 2.6], bold_rows=(5,))
para("A planner that knew the future perfectly would reach about 3.1–3.3 %. The new method's lead holds for a "
     "setback temperature of 15, 16 or 17 °C and for every version of the safety rule; without the safety rule, "
     "people returning in the evening find a cold room, so the rule is required.")
para("**How the two methods decide.** Neither uses a complex model; both count what happened in the room's own "
     "recent past.", after=4).paragraph_format.keep_with_next = True
table(["Decision", "Simple rule", "New method"], [
    ["Heat the room today?", "Counts how often the room was used on the same weekday in the last 8 weeks; heats if "
     "at least half *(relative frequency, majority threshold)*", "Same"],
    ["When to start warming up?", "A typical early arrival time from past weeks (people came later on about 4 of 5 "
     "days) *(empirical quantile, 20th percentile)*", "An earlier time, chosen so the room was warm in time on about 9 of 10 days *(empirical quantile, 2nd percentile, tuned for 90 % coverage)*"],
    ["When to turn down in the evening?", "No evening turn-down; today's schedule continues *(fixed schedule)*",
     "Watches the sensor: after 17:00, once the room has been empty for 1 hour *(event-triggered vacancy timeout)*"],
    ["Adapting to habits", "None", "A room waits longer only if people clearly come back often (more than 1 in 10 "
     "evenings, checked with a statistical confidence bound so a single return does not count) *(binomial proportion, one-sided 95 % Wilson score lower bound)*"],
], [3.8, 5.8, 7.0], size=9.3)
para("In short, the simple rule uses past frequencies to fix the whole day in advance; the new method uses them only "
     "for the morning and reacts to the sensor in the evening. Why these choices: counting past days was not beaten "
     "by the statistical or AI models; a quantile turns 'how often is the room warm on time' into one readable "
     "number; departures were hard to predict, so waiting for an empty room is more reliable than guessing; and the "
     "confidence bound stays reliable with few days of data, so one odd evening does not change the plan.")
para("**In energy.** Applied to the weather-dependent heat of 7 campus buildings (October 2025 – 4 March 2026), the "
     "new method saves about **131 MWh** (range 101–186 MWh), about 10 MWh more than the simple rule. This is a "
     "what-if scale estimate, because the room-to-building map is not known. A Raspberry Pi 5 uses about "
     "18–32 kWh a year, so the heat it saves covers its own energy in **less than a day**.")
para("**Main lessons:**", after=2)
numbered([
    "**Timing within the day matters most:** warming up a little earlier halves the cold hours; turning the heating "
    "down after an empty hour saves the energy.",
    "**Watching the sensor beats predicting:** waiting for an empty room saves almost as much as knowing exactly when "
    "people leave. AI models were not needed to plan.",
    "**Habits change between years,** so the rules are re-checked every year and adjust themselves per room.",
])

# ====================================================================== 3
doc.add_heading("4. System design", level=1)
figure(FIG / "fig2_system_design.png", "Figure 2. Sensors, one Pi 5 gateway per building, and the existing heating "
       "control.", width_cm=14.8)
bullets([
    "**Fail-safe:** the Pi can only lower a room's setpoint. If it stops, the building heats as it does today.",
    "**Simple and local:** a few checks per room per hour on the Pi's processor, about 2–4 W. No AI chip is needed; an "
    "AI model may later write a weekly report, but it is not in the control loop.",
])
figure(FIG / "fig3_rules_one_day.png", "Figure 3. How the rules act on one day (illustration, not measured data).")

# ====================================================================== 4
doc.add_heading("5. Future ideal case: the Pi and Thingy also control the sensors", level=1)
figure(FIG / "fig4_future_ideal.png", "Figure 4. The gateway plans both the heating and the sensing; in each room a "
       "Thingy:53 (or the sensor itself) switches sensors on and off.", width_cm=15.0)
para("Today every sensor reads and sends every 5 minutes, even in an empty room at night. In the ideal system the "
     "occupancy that drives the heating also drives the sensing: presence stays on and wakes the others, temperature "
     "is read less often in empty rooms, and light and CO₂ run only while the room is used.")
bullets([
    "Sending only on change already cuts messages to **13.6 %** of today's.",
    "A simple quiet mode in usually-empty hours cuts sensor readings by a further **21 %**.",
    "Using live occupancy could cut readings by up to about **57 %**.",
])
para("This needs firmware on the Thingy:53 that accepts a sensing plan from the Pi, per-room heating control, and "
     "energy measurements to show the project's target of at least 30 % less energy for sensing and AI.")

# ====================================================================== 5
doc.add_heading("6. Limitations and next steps", level=1)
para("**Limitations:** the savings come from a room model, not from meters; the method was tested on one winter; the "
     "kWh figures are a scale estimate; the Pi's power is not yet measured.")
para("**Next steps:**", after=2)
numbered([
    "Agree with Campus & Facility Management how rooms can be set back one by one, and get the room-to-building map.",
    "Measure the Pi's real power use.",
    "Run a small real trial in winter 2026-27 with the heat meters.",
    "Build the sensing control on the Thingy:53 and measure its energy.",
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

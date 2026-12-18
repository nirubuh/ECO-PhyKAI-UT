"""Week write-up as a Word document (2026-11-26, user request).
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
OUT = HERE / "ECO-PhyKAI_week-report_2026-11-27_full.docx"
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
    # page breaks: a row never splits, the header repeats on a new page and never stays behind alone
    for r_i, row in enumerate(t.rows):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        if r_i == 0:
            trPr.append(OxmlElement("w:tblHeader"))
            for cell in row.cells:
                cell.paragraphs[0].paragraph_format.keep_with_next = True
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
    "**Goal of the week:** show with a simulation that our buildings can save heating energy, and design the system.",
    "**Result:** our new rule-based method saves **2.9 %** of room heating compared with today's operation, against "
    "2.7 % for the simple starting-point rule, with **38 % fewer cold occupied hours** (481 vs 773; 72 rooms, test "
    "winter 2025-26).",
    "**In energy:** about **131 MWh** of heat over October 2025 – 4 March 2026 in 7 campus buildings (range "
    "101–186 MWh), about 10 MWh more than the simple rule. This is a scale estimate, not a measurement.",
    "**AI language models and forecasting models planned worse** than the simple rule, on energy and on comfort.",
    "**Robust:** the advantage holds for a setback temperature of 15, 16 or 17 °C and for every version of the safety "
    "rule; the safety rule itself is required.",
    "**System:** the rules run on one Raspberry Pi 5 per building (CPU only, about 2–4 W). Its own energy is paid "
    "back in less than a day, and if it fails the building heats as it does today.",
    "**Next:** the link to the heating control (Campus & Facility Management), measuring the Pi, a real trial in "
    "winter 2026-27, and later a system that also switches the sensors themselves on and off.",
])

# ====================================================================== 1
doc.add_heading("1. The question", level=1)
para("University rooms are heated even when nobody is there. Turning the heating down in empty rooms saves energy, "
     "but if it is done wrongly, people walk into a cold room. We compared different methods for deciding when each "
     "room should be heated, using about 1.5 years of real sensor data, and designed a system that can run the best "
     "method on low-power hardware.")
para("This fits the project's aim: AI and data-driven decisions that save energy, where every part of the system "
     "must save more energy than it uses itself.")

# ====================================================================== 2
doc.add_heading("2. Current workflow", level=1)
figure(FIG / "fig1_current_workflow.png", "Figure 1. Today's operation (A) and the workflow used in this study (B).")
doc.add_heading("2.1 How it works today", level=2)
bullets([
    "About 108 LoRaWAN sensors in about 90 rooms measure temperature, humidity, light and presence or motion. They "
    "read and send every 5 minutes, all day, and the readings are stored on the university data platform "
    "(12.5 million messages, August 2024 – March 2026).",
    "The heating follows a fixed time schedule run by Campus & Facility Management (CFM). It has **no link to the "
    "sensors**, so rooms are heated whether or not anyone is there.",
])
doc.add_heading("2.2 How we studied it (existing data only, no hardware changes)", level=2)
bullets([
    "**Data:** the sensor export, the hourly heat meters of the campus buildings and public KNMI weather data "
    "(station Twenthe).",
    "**Cleaning:** only physically impossible values were blanked; nothing was filled in or left out. Occupancy was "
    "derived per 5-minute slot.",
    "**Room model:** each room's cool-down time (τ), warm-up speed and comfort temperature were fitted on its own "
    "data. Because τ is uncertain, every result is given in three cases (optimistic, central, pessimistic).",
    "**Planners:** each method was tuned on winter 2024-25 and **tested once on winter 2025-26**, using only "
    "information it would have had at the time.",
    "**Simulation:** for every room and hour, the model calculates the room temperature under the plan and compares "
    "it with what really happened. Two scores: **energy saved** (less heat loss than today) and **cold hours** "
    "(hours when people were present and the room was too cold because of the plan).",
    "**Rooms:** 72 main rooms. 7 rooms whose sensors report presence almost all the time are reported separately.",
])

doc.add_heading("2.3 How each number is calculated", level=2)
para("All figures come from measured data and simple physics; the only estimate is the Pi's power. The room model is "
     "the same for every method, so differences between methods come only from their plans. The concept column gives "
     "the standard name of each technique.", after=4).paragraph_format.keep_with_next = True
table(["Number", "Concept", "How it is calculated"], [
    ["Energy saved (%)", "*1R1C thermal model (Newton's law of cooling); degree-hours*",
     "A room's heat loss is proportional to the indoor–outdoor temperature difference. *Today* is the measured room "
     "temperature. The *plan* is simulated hour by hour: in a set-back hour the room cools towards the outdoor "
     "temperature as T(t) = T_out + (T_start − T_out)·e^(−t/τ), never below 16 °C; before the expected arrival it "
     "warms up at its own measured warm-up speed. **Saving = 1 − Σ(T plan − T outdoor) ÷ Σ(T today − T outdoor)** "
     "over all measured hours. Room size and radiator power appear in both sums and cancel out."],
    ["Room parameters", "*Exponential-decay fit; median; sensitivity cases*",
     "τ (the cool-down time constant) is fitted on each room's own night and weekend cool-downs in empty periods; the "
     "median over all cool-downs is used, so one odd night (open window, sun on the facade) does not dominate. The "
     "warm-up speed comes from the room's own warm-ups, the comfort temperature is its median temperature while "
     "occupied. Every result is computed with an optimistic, central and pessimistic τ."],
    ["Cold hours", "*Comfort-violation hours; counterfactual vs measured*",
     "Hours with a real stay (presence for at least 15 minutes) in which the simulated temperature is more than "
     "0.5 °C below the room's comfort temperature **while the measured temperature was not**. Rooms that are already "
     "cold today are not blamed on the plan."],
    ["Fair test", "*Train/test split; out-of-sample test; walk-forward (no look-ahead)*",
     "Every planning rule and model was tuned on 2024-25 only, then run once on winter 2025-26. Each daily "
     "decision used only data available up to that day, as a real controller would. The room physics (τ, "
     "warm-up speed) also uses test-season data; it is the same for every method (section 2.5)."],
    ["Perfect planner", "*Oracle (perfect-information) benchmark*",
     "The same simulation, but the plan is built from the true occupancy of the test winter: which days were "
     "used, the hour of the first real stay (arrival) and of the last real stay (departure; only when every "
     "evening hour has data). No real planner can know this in advance. Upper limit: about **4.0 %** "
     "(3.0–4.6 % over the τ cases), with 783 cold hours, all of them late warm-ups. Knowing only the days and "
     "the arrival gives 3.3 %."],
    ["Robustness", "*Sensitivity analysis*",
     "The whole simulation re-run with a 15 or 17 °C setback temperature, three τ cases and four versions of the "
     "safety rule (section 3.3)."],
    ["Heat saved (MWh)", "*Energy signature; change-point regression on degree-days*",
     "Each building's daily heat against the daily outdoor temperature (October 2024 – March 2025) is fitted as "
     "**heat = base load + b × max(0, T balance − T outdoor)**, trying every balance temperature from 8 to 20 °C in "
     "0.5 °C steps and keeping the best fit (balance temperatures 10–15 °C, R² 0.79–0.88 in six of seven buildings). "
     "The base load (hot water, constant losses) is removed, leaving the weather-dependent heat (about 70 %). "
     "**MWh = saving % × weather-dependent heat**, 1 October 2025 – 4 March 2026."],
    ["Pi payback", "*Energy payback time*",
     "Pi energy per year (2.0–3.6 W × 8,760 h = 18–32 kWh, estimate) ÷ heat saved per day in its building."],
    ["Sensor traffic", "*Trace-driven replay; send-on-delta (deadband) with heartbeat*",
     "The recorded messages of the test months replayed through each sending rule and counted against today's "
     "5-minute messages. The 57 % is the limit if every empty hour (about 69 % of hours) were read every 30 instead "
     "of 5 minutes (0.69 × 5/6)."],
], [2.9, 4.1, 9.6], size=9.0)

doc.add_heading("2.4 Why these concepts", level=2)
para("The data available are room sensors (presence, temperature), building heat meters and public weather data. "
     "There is no data on radiator power, room sizes, walls or windows, and no link between sensors and buildings. "
     "Each concept is the simplest method that answers its question honestly with that data; more complex options "
     "were either tested and did not do better, or need data that does not exist.")
bullets([
    "**1R1C thermal model.** The question is what the room temperature *would have been* under another plan, which "
    "cannot be measured, so it has to be simulated. The simplest physics that does this treats the room as one store "
    "of heat leaking to the outside. It needs one number per room (τ), and τ can be learned from the room's own data. "
    "Detailed building simulation (for example EnergyPlus) would need wall materials, window areas and radiator data.",
    "**Saving as a ratio of degree-hours.** Heat use is roughly proportional to the indoor–outdoor difference summed "
    "over the hours. Dividing the planned sum by today's sum cancels room size and radiator power, so a percentage "
    "saving can be stated without knowing either.",
    "**Exponential-decay fit and median.** Under Newton's law an empty, unheated room cools along an exponential "
    "curve, so fitting that curve to real cool-downs gives τ directly from measurements. The median is used instead "
    "of the mean because a few disturbed nights would pull a mean away.",
    "**Cold hours next to savings.** Saving energy is easy if people are left cold, so every saving is reported with "
    "its comfort cost. Only discomfort caused by the plan is counted (simulated cold while the real room was not); "
    "otherwise rooms that are cold today would make every method look worse.",
    "**Train/test split and no look-ahead.** A rule scored on the same data it was tuned on always looks good "
    "(overfitting). Tuning on one winter and testing once on the next, with only past data at each decision, is "
    "the standard way to show the result will hold in a new year.",
    "**Oracle benchmark.** Without a ceiling, 2.9 % has no reference. The perfect planner shows that the new method "
    "reaches about three quarters (2.9 of 4.0 %) of what any occupancy-based planner could save in these rooms, "
    "and the simple rule about two thirds (2.7 of 4.0 %). The rest would need exact arrival and departure times, "
    "which no sensor gives in advance. It also checks the simulation: no method beats the full perfect planner.",
    "**Sensitivity analysis.** τ and the setback temperature are uncertain. A result that holds only under one "
    "lucky setting is not convincing, so every setting was changed and the ranking of the methods was checked.",
    "**Change-point energy signature.** A setback saves only space heating, not hot water or constant losses. "
    "Plotted against outdoor temperature, a building's daily heat is flat in mild weather and rises in a straight "
    "line below a balance temperature; the change-point model fits exactly that shape and separates the two parts "
    "without extra meters. A first attempt with a plain straight line gave negative base loads (physically "
    "impossible), so it was replaced.",
    "**Energy payback time.** The obvious objection is that the Pi itself uses energy. Payback answers it in the "
    "same unit, energy, with no prices needed.",
    "**Trace-driven replay and send-on-delta.** Replaying the real recorded messages answers how much traffic a "
    "smarter sensor would send without generating any data. Send-on-delta (report only on a real change) is the "
    "standard way to cut messages; the hourly heartbeat makes sure a dead sensor is noticed instead of being "
    "mistaken for 'nothing changed'.",
])

doc.add_heading("2.5 Train and test split", level=2)
para("The data are split in time at **1 September 2025** (Amsterdam time). Everything a controller could know in "
     "advance comes from the train period; the methods are judged once on the test period.", after=4
     ).paragraph_format.keep_with_next = True
table(["Part", "Period", "Used for"], [
    ["All data", "1 Aug 2024 – 4 Mar 2026", "Sensor export, 12.5 million messages"],
    ["**Train**", "1 Aug 2024 – 31 Aug 2025", "Choosing and tuning every setting"],
    ["Train heating season", "1 Oct 2024 – 31 Mar 2025",
     "Most tuning; includes the Christmas closure (21 Dec 2024 – 5 Jan 2025)"],
    ["**Test**", "1 Sep 2025 – 4 Mar 2026", "The 'real world' the methods are judged on, run once"],
    ["Scored test season", "1 Oct 2025 – 4 Mar 2026",
     "Energy saved and cold hours are counted here: about 22 weeks, including the Christmas closure "
     "(20 Dec 2025 – 4 Jan 2026) and spring break 2026. September 2025 is not scored; it gives the first test "
     "weeks recent history to look back on."],
], [3.6, 4.4, 8.6], size=9.2)
para("**Fixed on train, before the test:**", after=2).paragraph_format.keep_with_next = True
bullets([
    "**Day rule** (last 8 same weekdays, heat if used on at least half): a fixed rule, set before the test.",
    "**Warm-up start** (2nd percentile of arrival times): chosen so the room was warm in time on about 90 % of "
    "2024-25 days.",
    "**Evening timeout** (1 hour empty, from 17:00): chosen so people came back on at most 10 % of 2024-25 evenings.",
    "**Comfort temperature** per room: its median occupied temperature in the train heating season (the test "
    "season only for rooms with fewer than 50 such hours in train).",
    "**Choice of cool-down model:** fitted on the first 70 % of the train cool-downs, chosen on the last 30 %.",
    "**Arrival and departure models** (tested, not in the final design): settings chosen on 2024-25.",
    "**Building energy signature:** fitted on October 2024 – March 2025.",
])
para("**During the test (rolling, no look-ahead):** the settings stay fixed, but each week's plan is made from recent "
     "history. Every Monday each planner looks back at data from before that Monday (the last 8 same weekdays, or "
     "the last 28 days); this history may include earlier test weeks, just as a real controller knows last week. The "
     "evening timeout reacts live to the sensor, using only hours already past. No method uses the day it is planning "
     "or anything after it. The only exception is the perfect planner, which reads the true outcome on purpose "
     "(section 2.3).")
para("**Two points to note:**", after=2).paragraph_format.keep_with_next = True
bullets([
    "**The room physics also uses test-season data.** τ comes from all cool-downs (train and test) and the warm-up "
    "speed from the test season's warm-ups. These describe the simulated rooms, not the planners, and are the same "
    "for every method, so they do not favour any method. A check with τ fitted on train only reproduced the test "
    "cool-downs well over 12 hours but cooled too fast over 24–48 hours; train and test τ differ by a median factor "
    "of 1.4–1.9, which the three τ cases are there to cover.",
    "**The self-adjusting rule was fixed after the test.** Its settings (28 days, at least 5 days, lower bound above "
    "10 %) were set after seeing the test results, so it still has to be confirmed in winter 2026-27. It is not part "
    "of the main result (2.9 %, 481 cold hours).",
])

# ====================================================================== 3
doc.add_heading("3. Results", level=1)
doc.add_heading("3.1 Which planning method works best?", level=2)
para("Winter 2025-26, 72 rooms, central τ. Energy saved is compared with today's operation. Every method includes "
     "the safety rule: if someone shows up in a room that was supposed to be empty, the heating switches back on.")
table(["Method", "What it does", "Energy saved", "Cold hours"], [
    ["Simple rule (starting point)", "Heats a room on the weekdays it was used in recent weeks", "2.7 %", "773"],
    ["AI language models (3 small models)", "Asked each week to plan every room", "1.3–2.0 %", "1,200–1,600"],
    ["Forecasting models (3 models)", "Predict room use from its history", "2.0–2.4 %", "1,000–1,200"],
    ["Statistical model", "Predicts used days from past patterns", "1.7–2.7 %", "800–1,000"],
    ["Arrival + departure prediction", "Predicts when people arrive and leave each day", "2.9 %", "450"],
    ["Our new method", "Starts heating a bit earlier in the morning; in the evening, turns it down once the room has "
     "been empty for 1 hour", "2.9 %", "481"],
    ["New method, energy-focused", "The same evening rule, with the normal morning start", "3.1 %", "874"],
], [4.2, 7.4, 2.4, 2.6], bold_rows=(5,))
para("For comparison, a planner that knows the future perfectly (which days, arrival and departure) would reach "
     "about 4.0 % (3.0–4.6 %); the new method reaches about three quarters of that.", size=10)

doc.add_heading("3.2 How the two methods decide", level=2)
para("Neither method uses a complex model; both count what happened in the room's own recent past. The difference is "
     "what they do with those counts. The concept names are given in italics.", after=4).paragraph_format.keep_with_next = True
table(["Decision", "Simple rule", "New method"], [
    ["Heat the room today?",
     "Counts on how many of the last 8 same weekdays the room was used; heats if at least half. "
     "*(relative frequency, majority threshold)*", "Same"],
    ["When to start warming up?",
     "A typical early arrival time from past weeks: people came later than this on about 4 of 5 days. "
     "*(empirical quantile, 20th percentile)*",
     "An earlier time, chosen on 2024-25 so the room was warm in time on about 9 of 10 days. With only 8 past "
     "days this is close to the earliest arrival seen. *(empirical quantile, 2nd percentile, tuned for 90 % "
     "coverage)*"],
    ["When to turn down in the evening?",
     "No evening turn-down; the day's schedule continues until the end of the day. *(fixed schedule)*",
     "Watches the sensor: after a real stay that day, from 17:00, once the room has been empty for 1 hour, set back "
     "until midnight. *(event-triggered vacancy timeout)*"],
    ["Adapting to habits", "None",
     "Over the last 28 days, if people came back after the timeout on clearly more than 1 in 10 days, the room waits "
     "one hour longer (at most 4 h). *(binomial proportion, one-sided 95 % Wilson score lower bound)* "
     "**Proposed addition, not in the 2.9 % / 481 h result;** tested afterwards: 2.89 % / 462 cold hours, to be "
     "confirmed in winter 2026-27."],
    ["Someone arrives in a set-back room", "Heating back on for the rest of the day *(safety rule)*", "Same"],
], [3.6, 5.8, 7.2], size=9.2)
para("In short, the simple rule uses past frequencies to fix the whole day in advance; the new method uses them only "
     "for the morning, where waiting is impossible, and reacts to the sensor in the evening.")
para("**Why these choices.**", after=2).paragraph_format.keep_with_next = True
bullets([
    "**Relative frequency for the day plan.** 'Was the room used on at least half of the last 8 Mondays?' is the "
    "simplest probability estimate there is. The statistical model, the forecasting models and the AI language "
    "models were tested on the same question and did not beat it, so the simple version was kept: it is easy to "
    "explain to facility staff and easy to check by hand.",
    "**Empirical quantile for the warm-up.** Arrival times vary from day to day, so the warm-up start is a trade-off "
    "between heating too early (energy) and too late (a cold room at arrival). A quantile turns that trade-off into "
    "one readable number: 'warm in time on about 9 of 10 days'. It also makes no assumption about the shape of the "
    "arrival-time distribution, which is irregular in real rooms. Moving from the 20th to the 2nd percentile "
    "roughly halved the cold hours for a small energy cost.",
    "**Event-triggered vacancy timeout for the evening.** Departure times were the hardest part to predict, and "
    "predicting them missed often. Waiting until the sensor shows the room empty for 1 hour reacts to what actually "
    "happens instead of guessing, and in the simulation it saved almost as much as knowing the true departure time "
    "(3.08 % vs 3.12 % with the simple rule's morning). Against a departure prediction (a late quantile of the last 8 "
    "departures) it is a near tie: +0.04 percentage points of saving for 17 more cold hours. It was chosen because it "
    "needs no departure history and follows each day as it happens. The 1-hour wait stops the heating from going down during a short break; 17:00 keeps it out of the working day.",
    "**Wilson lower bound for adapting.** Some rooms often get people back in the evening. The question is whether, "
    "say, returns on 2 of 20 evenings are a real habit or chance. A plain percentage (10 %) reacts to one or two "
    "random returns. The Wilson score interval is the standard confidence interval for a proportion and stays "
    "reliable with small counts (5–28 days), where the simpler normal approximation fails. Using its lower bound "
    "means a room waits longer only when the evidence is clear. Example with round numbers: 2 returns in 20 "
    "evenings give a lower bound of about 3 %, below 10 %, so nothing changes; 8 in 20 give about 24 %, so the room "
    "waits an hour longer. **Status:** the main result (2.9 %, 481 cold hours) uses a fixed 1-hour wait. A first "
    "self-adjusting version, planned before the test with a plain percentage, overreacted (2.84 %, 455 cold hours). "
    "The Wilson version was designed after seeing that and run on the same test winter: 2.89 %, 462 cold hours, "
    "about the same saving with 19 fewer cold hours. Because it was designed with the test result known, it still "
    "has to be confirmed on a new winter (2026-27).",
    "**Safety rule.** Any plan can be wrong, so a real stay in a set-back room always wins. The robustness test shows "
    "it is required: without it, the new method has 25 % more cold hours than the simple rule.",
])

doc.add_heading("3.3 How robust is the result?", level=2)
para("We changed the setback temperature (the lowest temperature an empty room may reach) and the safety rule.")
table(["Variant", "Simple rule", "New method", "New method vs simple rule"], [
    ["Setback 15 °C", "3.3 % / 805 h", "3.5 % / 496 h", "+0.22 pp, −38 % cold hours"],
    ["**Setback 16 °C (main)**", "2.7 % / 773 h", "2.9 % / 481 h", "+0.22 pp, −38 % cold hours"],
    ["Setback 17 °C", "2.1 % / 666 h", "2.3 % / 433 h", "+0.22 pp, −35 % cold hours"],
    ["No safety rule", "3.1 % / 1,193 h", "3.5 % / 1,486 h", "+0.35 pp, **+25 % cold hours**"],
    ["Safety rule ignores stays before 05:00", "2.7 % / 818 h", "2.9 % / 519 h", "+0.22 pp, −37 % cold hours"],
    ["Safety rule heats only 2 h after a stay", "2.8 % / 791 h", "3.0 % / 495 h", "+0.23 pp, −37 % cold hours"],
], [5.0, 3.4, 3.4, 4.8], size=9.3)
bullets([
    "Each degree of setback temperature changes the saving by about 0.6 percentage points; the lead of the new method "
    "stays the same, in all three τ cases (+0.20 to +0.27 pp).",
    "**The safety rule is required.** Without it, people who come back in the evening find the heating off.",
])

doc.add_heading("3.4 What this means in energy", level=2)
para("We applied the saving percentages to the measured heat of 7 campus buildings (October 2025 – 4 March 2026). "
     "Only the weather-dependent part of the heat is counted, because a setback does not reduce hot water or other "
     "constant use. That part was found per building from its heat use against outdoor temperature in winter 2024-25 "
     "(about 70 % of the heat).")
table(["Method", "Heat saved, 7 buildings", "Range (τ cases, base load)"], [
    ["Simple rule", "about 121 MWh", "92–172 MWh"],
    ["Our new method", "about 131 MWh", "101–186 MWh"],
    ["New method, energy-focused", "about 138 MWh", "107–196 MWh"],
], [5.6, 4.6, 6.4], bold_rows=(1,))
bullets([
    "The new method saves about **10 MWh more** than the simple rule over this period.",
    "**Energy payback:** one Raspberry Pi 5 per building uses about 18–32 kWh a year (estimate). The heat it saves "
    "covers that in **less than a day**; counting only the extra saving over the simple rule, in about 3–5 days.",
    "This is a **what-if scale estimate**: we do not know which rooms are in which building, so each building's rooms "
    "are assumed to behave like our 72 rooms.",
])

doc.add_heading("3.5 What we learned", level=2)
numbered([
    "**The new method is the best overall:** more energy saved than the simple rule *and* about 40 % fewer cold hours.",
    "**AI language models and forecasting models did worse than the simple rule.** Guessing *which days* a room is "
    "used is already done well by the simple rule.",
    "**The gains come from timing within the day:** starting a little earlier in the morning roughly halves the cold "
    "hours; turning the heating down once the room has been empty for an hour saves the energy.",
    "**Watching the sensor matches predicting.** Waiting for an empty room saves as much as predicting departures "
    "(2.92 % / 481 cold hours vs 2.88 % / 464 in a like-for-like run), without needing a departure history, and gets "
    "almost all of the saving that exact knowledge of departures would give.",
    "**It is cheap to run:** a few comparisons per room per hour, so it fits on a Raspberry Pi.",
    "**Habits change between years.** People came back after the heating went down more often in 2025-26 (12 %) than "
    "in 2024-25 (7 %). The method needs a yearly re-check, and a self-adjusting version makes a room wait longer "
    "where people often come back.",
])

# ====================================================================== 4
doc.add_heading("4. System design", level=1)
doc.add_heading("4.1 Design principles", level=2)
numbered([
    "**Fail-safe:** the system can only *lower* a room's setpoint below today's schedule. If it stops or loses data, "
    "the building runs exactly as today.",
    "**Observe before predicting:** a prediction is used only where waiting is impossible (the morning warm-up). "
    "Everywhere else the system reacts to the sensor.",
    "**No look-ahead:** every decision uses only data available at that moment.",
    "**Every component pays for itself:** a part stays only if the energy it saves is larger than the energy it costs.",
    "**Cheap and local:** all logic runs on the Pi 5 processor (no AI accelerator needed).",
])
doc.add_heading("4.2 Architecture", level=2)
figure(FIG / "fig2_system_design.png", "Figure 2. Proposed system: sensors, one Pi 5 gateway per building, and the "
       "existing building heating control.", width_cm=15.2)
table(["Component", "Role"], [
    ["Room sensors / Thingy:53", "Measure temperature, humidity, light and presence. Send only on change: a 0.2 °C / "
     "2 % RH deadband, every occupancy change at once and an hourly heartbeat (13.6 % of today's messages, replayed on "
     "the test months)."],
    ["Pi 5: ingest + store", "Per room: occupancy slots, 15-minute stays, temperatures, at least one season of "
     "history."],
    ["Pi 5: weekly planner", "Every Monday: day plan, arrival estimate, evening wait per room (section 4.3)."],
    ["Pi 5: hourly controller", "Warm-up start, evening timeout and safety rule; output per room and hour: comfort or "
     "setback."],
    ["Pi 5: room parameters", "τ, warm-up speed and comfort temperature, re-fitted every summer."],
    ["Pi 5: monitoring", "Cold hours, return share, sensor health and the Pi's own power."],
    ["Optional AI helper", "Weekly report and flags for odd rooms; not in the control loop (section 4.8)."],
    ["Building heating (CFM)", "Comfort = today's schedule; setback = 16 °C. Falls back to its own schedule."],
], [4.4, 12.2], size=9.3)

doc.add_heading("4.3 The rules", level=2)
figure(FIG / "fig3_rules_one_day.png", "Figure 3. How the rules act on one heat day (illustration, not measured "
       "data).")
para("**Terms.** An *occupied slot* is a 5-minute slot with presence. A *15-minute stay* is 3 occupied slots in a "
     "row; it is the signal that a real person is there. A *used day* has a 15-minute stay after 05:00. An hour "
     "without data is *unknown* and never counts as empty. A *closure block* is a confirmed university closure day "
     "plus a directly adjacent weekend.")
para("**Every Monday, per room (weekly planner):**", after=2)
numbered([
    "**Day plan:** for each weekday, look at the last 8 same weekdays with known occupancy (at least 3). Heat if the "
    "room was used on at least half of them; otherwise set it back for the whole day. Closure blocks are set back.",
    "**Arrival estimate:** a very early quantile (2 %) of the arrival times on the last 8 same weekdays, so warm-up is "
    "on time on about 90 % of days (tuned on 2024-25).",
    "**Evening wait:** if, over the last 28 days, people came back after the timeout on clearly more than 10 % of "
    "days (95 % confidence, at least 5 days), the room waits one hour longer (at most 4 h).",
])
para("**Every hour, per room (hourly controller):**", after=2)
numbered([
    "**Warm-up:** start heating early enough to reach comfort − 0.5 °C at the expected arrival, from the room's own "
    "cool-down and warm-up speed and the outdoor temperature forecast.",
    "**Evening timeout:** after a 15-minute stay that day, from 17:00, once the room has been empty for 1 hour, set it "
    "back until midnight.",
    "**Safety rule:** a 15-minute stay in a set-back room ends the setback for the rest of the day; warm-up starts at "
    "once. In real time this runs on every incoming occupancy message.",
])
doc.add_heading("4.4 Parameters", level=2)
table(["Parameter", "Value", "Source"], [
    ["Setback temperature", "16 °C (15 and 17 °C tested)", "design choice; robustness test"],
    ["Comfort threshold", "room's median occupied temperature − 0.5 °C", "room data"],
    ["Cool-down time τ", "per room, from its own cool-downs (three cases)", "room data"],
    ["Warm-up speed", "per room, from its own warm-ups", "room data"],
    ["Day plan", "8 weeks, at least 3 known days, used ≥ 50 %", "fixed rule, set before the test"],
    ["Arrival quantile", "2 % (fallback: last 28 days)", "tuned on 2024-25"],
    ["Evening timeout", "1 h empty, from 17:00; adaptive up to 4 h", "tuned on 2024-25, stable in both halves"],
    ["Adaptive rule", "28 days, ≥ 5 days, lower 95 % bound > 10 %", "fixed after the test; to confirm in 2026-27"],
], [4.0, 6.8, 5.8], size=9.3)
para("**Yearly re-tune (every summer):** re-fit τ, warm-up speed and comfort temperature, and re-check the evening "
     "timeout on the last season.", size=10)

doc.add_heading("4.5 Failure handling", level=2)
table(["Failure", "Behaviour"], [
    ["Sensor silent / occupancy unknown", "Unknown hours never count as empty: no timeout; a missing day plan means "
     "heat."],
    ["Pi down or rebooting", "The building keeps its own schedule (comfort)."],
    ["Link to the heating control lost", "The building keeps its own schedule; the Pi logs the gap."],
    ["Weather forecast missing", "Use the last known outdoor temperature (design choice, to be tested)."],
    ["Sensor always reports presence", "The safety rule keeps the room heated (no saving, no harm); monitoring flags "
     "it (7 such rooms in our data)."],
    ["New room without history", "Heat every day until 3 same weekdays are known (design choice)."],
], [5.6, 11.0], size=9.3)

doc.add_heading("4.6 Energy of the system itself", level=2)
table(["Item", "Value"], [
    ["Pi 5 gateway", "2.0–3.6 W (estimate) = 18–32 kWh per year; to be measured on the Pi itself"],
    ["AI accelerator (Hailo)", "Not used and not powered: its standby would be the largest added cost"],
    ["AI language model (optional)", "Weekly, on the processor, with a hard energy budget; otherwise rules only"],
    ["Sensors", "Already running today; sending on change cuts messages to 13.6 % of today's"],
], [5.0, 11.6], size=9.3)

doc.add_heading("4.7 Monitoring", level=2)
bullets([
    "Weekly per room: set-back hours, cold occupied hours, timeout return share, safety-rule triggers, unknown hours.",
    "Per building: heat meter against outdoor temperature, before and after the system is switched on.",
    "Pi: own power, uptime, messages received.",
])
doc.add_heading("4.8 The AI model's role", level=2)
para("The small AI language models planned worse than the simple rule, so they are **not in the control loop**. An "
     "AI model may write a weekly plain-language report or flag unusual rooms (for example sensors that always report "
     "presence). It runs rarely on the Pi's processor and stays only if the energy it helps save is clearly more than "
     "the energy it uses.")

# ====================================================================== 5
doc.add_heading("5. Future ideal case: the Pi and Thingy also control the sensors", level=1)
figure(FIG / "fig4_future_ideal.png", "Figure 4. Future ideal case: the gateway plans both the heating and the "
       "sensing; in each room a Thingy:53 (or the sensor itself) switches sensors on and off.", width_cm=15.6)
para("Today every sensor reads and sends every 5 minutes, all day, even in an empty room at night. In the ideal "
     "system the same occupancy knowledge that drives the heating also drives the **sensing**:")
bullets([
    "**Presence stays always on** (it is cheap) and wakes the other sensors when someone arrives.",
    "**Temperature and humidity** read every 5 minutes while a room is used, and every 30–60 minutes when it is "
    "empty and stable.",
    "**Light, CO₂ and air quality** are switched on only while the room is occupied or when the gateway asks.",
    "**The radio** sends only when something changes and sleeps otherwise.",
    "**The Pi sends each room a sensing plan** (which sensors are on, how often they read) together with the heating "
    "plan; the Thingy:53 acts as a local hub that carries it out and reports events back.",
    "**Per-room heating** through the building control or smart radiator valves closes the loop; the heat meters and "
    "the Pi's own power measurement show the net saving.",
])
para("**What we already know from the data:**", after=2)
bullets([
    "Sending only on change already cuts messages to **13.6 %** of today's, with no loss in occupancy accuracy.",
    "A simple no-AI 'quiet mode' in historically empty hours cuts sensor readings by a further **21 %**.",
    "If every empty hour could be quiet, readings could fall by up to about **57 %**. Using the live occupancy, as in "
    "the heating rules, is the way to get closer to that.",
])
para("**What it needs:** firmware on the Thingy:53 that accepts a sensing plan; a command channel from the Pi (Bluetooth "
     "for the Thingy; LoRaWAN downlinks for campus sensors, which are possible but limited); per-room heating control "
     "from CFM; and energy measurements of the node and the Pi to show the project's target of at least 30 % less "
     "energy for the sensing and AI pipeline.")

# ====================================================================== 6
doc.add_heading("6. Limitations", level=1)
bullets([
    "The savings are **calculated with a room model**, not measured on real energy meters.",
    "The method was tested on **one winter**. The self-adjusting version was improved after seeing the results, so it "
    "needs a new winter to confirm it.",
    "Some sensors may report presence when nobody is there; in those rooms every method saves less.",
    "**The energy figures are a scale estimate.** We do not know which rooms are in which building, and the meters also "
    "cover corridors, halls and ventilation. The window ends on 4 March 2026, when the data ends.",
    "The Pi's power is an estimate until it is measured.",
])

# ====================================================================== 7
doc.add_heading("7. Open items and next steps", level=1)
numbered([
    "**Agree with Campus & Facility Management** whether and how rooms can be set back one by one (protocol, who owns "
    "the setpoint), and get the room-to-building map.",
    "**Get access to the live sensor feed** instead of the historical export.",
    "**Measure the Raspberry Pi's real power use.**",
    "**Confirm the results on a new winter (2026-27)**, ideally in a small real-world trial with the heat meters.",
    "**Build the sensing control** of the future ideal case on the Thingy:53, and measure its energy.",
    "**Find a supporting role for the AI model** (reports, flagging unusual rooms) instead of using it to plan.",
])

doc.add_heading("Where to find the work", level=2)
para("Analysis and simulation steps: analysis/sim/README.md (steps s01–s19, s11, e01). Message and sensing replays: "
     "analysis/baseline/README.md. System design: study-guide/system-design.md and system-design-technical.md. "
     "Figures: writeup/make_figures.py.", size=9.5)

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

"""Step k02: UT academic calendar 2024-2025 and 2025-2026 as one row per date.

Source
------
The dates below were typed by hand from two official UT PDFs (read 2026-11-23), linked on
https://www.utwente.nl/en/itc/education/study-details/academic-calendars/ :
    "ACADEMIC CALENDAR 2024-2025, FIRST & SECOND SEMESTER MSC"   (SRC_2425)
    "ACADEMIC CALENDAR 2025-2026, FIRST & SECOND SEMESTER MSC"   (SRC_2526)
The central CES calendar PDFs for these years return HTTP 404 (checked 2026-11-23), so these are the only
dated official calendars found. They follow UT's university-wide quartile framework; individual BSc
programmes may differ slightly. Nothing is inferred: dates the PDFs do not cover (August 2024, before the
2024-2025 year opens) get period 'not_covered'.

Periods (from the PDFs' colour legend)
-------------------------------------
    lecture            "Lectures and other" weeks
    exam               "Exam week"
    christmas_closure  the two green "Holidays" weeks at Christmas (university closed)
    spring_break       the green "Holidays" week in Q3
    summer_selfstudy   "Self-study for resits"
    resit_week         "Resit week (Y1 students)"
    summer_holiday     green "Holidays" weeks in summer
    intro_week         "Introduction week"
    not_covered        date outside both PDFs

Flags per date
--------------
    is_public_holiday  cell marked "Public Holiday"
    is_closure_day     cell marked "Bridging Day" or "Collective Closure"
    university_closed  public holiday, closure day, or any day of the Christmas closure weeks (incl. weekends)
    event              text in the cell (e.g. Opening academic year, Master OD, Topic Fair), else empty

Output (new file): data/external/ut_calendar/ut_academic_calendar_2024_2026.csv
"""
from pathlib import Path

import pandas as pd

OUT = Path("data/external/ut_calendar/ut_academic_calendar_2024_2026.csv")
SRC_2425 = "UT Academic Calendar 2024-2025, First & Second Semester MSc (PDF)"
SRC_2526 = "UT Academic Calendar 2025-2026, First & Second Semester MSc (PDF)"

# (first Monday, last Sunday, period, quartile) per block, typed from the PDFs
BLOCKS = {
    "2024-2025": (SRC_2425, [
        ("2024-09-02", "2024-10-27", "lecture", "Q1"),            # wk 36-43
        ("2024-10-28", "2024-11-10", "exam", "Q1"),               # wk 44-45
        ("2024-11-11", "2024-12-22", "lecture", "Q2"),            # wk 46-51
        ("2024-12-23", "2025-01-05", "christmas_closure", "Q2"),  # wk 52, 1
        ("2025-01-06", "2025-01-19", "lecture", "Q2"),            # wk 2-3
        ("2025-01-20", "2025-02-02", "exam", "Q2"),               # wk 4-5
        ("2025-02-03", "2025-02-16", "lecture", "Q3"),            # wk 6-7
        ("2025-02-17", "2025-02-23", "spring_break", "Q3"),       # wk 8
        ("2025-02-24", "2025-04-06", "lecture", "Q3"),            # wk 9-14
        ("2025-04-07", "2025-04-20", "exam", "Q3"),               # wk 15-16
        ("2025-04-21", "2025-06-22", "lecture", "Q4"),            # wk 17-25
        ("2025-06-23", "2025-07-06", "exam", "Q4"),               # wk 26-27
        ("2025-07-07", "2025-07-20", "summer_selfstudy", "summer"),  # wk 28-29
        ("2025-07-21", "2025-07-27", "resit_week", "summer"),     # wk 30
        ("2025-07-28", "2025-08-24", "summer_holiday", "summer"), # wk 31-34
        ("2025-08-25", "2025-08-31", "intro_week", "summer"),     # wk 35
    ]),
    "2025-2026": (SRC_2526, [
        ("2025-09-01", "2025-10-26", "lecture", "Q1"),            # wk 36-43
        ("2025-10-27", "2025-11-09", "exam", "Q1"),               # wk 44-45
        ("2025-11-10", "2025-12-21", "lecture", "Q2"),            # wk 46-51
        ("2025-12-22", "2026-01-04", "christmas_closure", "Q2"),  # wk 52, 1
        ("2026-01-05", "2026-01-18", "lecture", "Q2"),            # wk 2-3
        ("2026-01-19", "2026-02-01", "exam", "Q2"),               # wk 4-5
        ("2026-02-02", "2026-02-22", "lecture", "Q3"),            # wk 6-8
        ("2026-02-23", "2026-03-01", "spring_break", "Q3"),       # wk 9
        ("2026-03-02", "2026-04-05", "lecture", "Q3"),            # wk 10-14
        ("2026-04-06", "2026-04-19", "exam", "Q3"),               # wk 15-16
        ("2026-04-20", "2026-06-21", "lecture", "Q4"),            # wk 17-25
        ("2026-06-22", "2026-07-05", "exam", "Q4"),               # wk 26-27
        ("2026-07-06", "2026-07-19", "summer_selfstudy", "summer"),  # wk 28-29
        ("2026-07-20", "2026-07-26", "resit_week", "summer"),     # wk 30
        ("2026-07-27", "2026-08-23", "summer_holiday", "summer"), # wk 31-34
        ("2026-08-24", "2026-08-30", "intro_week", "summer"),     # wk 35
    ]),
}
PUBLIC_HOLIDAYS = [  # cells marked "Public Holiday"
    "2024-12-25", "2024-12-26", "2025-01-01", "2025-04-18", "2025-04-21", "2025-05-05", "2025-05-29", "2025-06-09",
    "2025-12-25", "2025-12-26", "2026-01-01", "2026-04-03", "2026-04-06", "2026-04-27", "2026-05-05", "2026-05-14",
    "2026-05-25",
]
CLOSURE_DAYS = [  # cells marked "Bridging Day" (2024-2025) or "Collective Closure" (2025-2026)
    "2024-12-27", "2024-12-30", "2024-12-31", "2025-05-30",
    "2025-12-29", "2025-12-30", "2025-12-31", "2026-01-02", "2026-05-15",
]
EVENTS = {
    "2024-09-02": "Opening academic year", "2024-10-23": "Research theme introduction", "2024-11-20": "Online OD",
    "2024-11-21": "Master OD", "2024-12-18": "Topic Fair", "2025-03-20": "Master OD",
    "2025-07-16": "Tentative: Graduation Ceremony", "2025-08-26": "Official Welcome",
    "2025-09-01": "Opening academic year", "2025-11-12": "Research theme introduction", "2025-11-19": "Online OD",
    "2025-11-20": "Master OD", "2025-12-17": "Topic Fair", "2026-03-19": "Master OD",
    "2026-07-15": "Tentative: Graduation Ceremony", "2026-08-25": "Official Welcome",
}

rows = []
for year, (src, blocks) in BLOCKS.items():
    for a, b, period, quartile in blocks:
        for d in pd.date_range(a, b, freq="D"):
            rows.append({"date": d, "academic_year": year, "quartile": quartile, "period": period, "source": src})
cal = pd.DataFrame(rows)
assert cal.date.is_unique, "overlapping blocks"

full = pd.DataFrame({"date": pd.date_range("2024-08-01", "2026-08-31", freq="D")})
cal = full.merge(cal, on="date", how="left")
cal["period"] = cal.period.fillna("not_covered")
gaps = cal[(cal.period == "not_covered") & cal.date.between("2024-09-02", "2026-08-30")]
assert gaps.empty, f"gaps inside the covered years: {gaps.date.dt.date.tolist()[:5]}"

iso = cal.date.dt.isocalendar()
cal["iso_week"] = iso.week.astype(int)
cal["weekday"] = cal.date.dt.day_name()
cal["is_weekend"] = cal.date.dt.day_of_week >= 5
cal["is_public_holiday"] = cal.date.isin(pd.to_datetime(PUBLIC_HOLIDAYS))
cal["is_closure_day"] = cal.date.isin(pd.to_datetime(CLOSURE_DAYS))
cal["university_closed"] = cal.is_public_holiday | cal.is_closure_day | (cal.period == "christmas_closure")
cal["event"] = cal.date.dt.strftime("%Y-%m-%d").map(EVENTS).fillna("")
assert not (cal.is_public_holiday & cal.is_weekend).any(), "a listed public holiday falls on a weekend - check typing"
assert not (cal.is_closure_day & cal.is_weekend).any(), "a listed closure day falls on a weekend - check typing"

cal = cal[["date", "academic_year", "quartile", "iso_week", "weekday", "is_weekend", "period", "is_public_holiday",
           "is_closure_day", "university_closed", "event", "source"]]
cal["date"] = cal.date.dt.date
OUT.parent.mkdir(parents=True, exist_ok=True)
cal.to_csv(OUT, index=False)

print(cal.groupby(["academic_year", "period"], dropna=False).size().rename("days").to_string())
print("\npublic holidays:", int(cal.is_public_holiday.sum()), " closure days:", int(cal.is_closure_day.sum()),
      " university closed days:", int(cal.university_closed.sum()))
print(f"{len(cal)} rows ({cal.date.min()} .. {cal.date.max()}) written to {OUT}")

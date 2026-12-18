# External data

Data that doesn't come from the UT room-sensor or building-energy datasets. It's used as extra input, for example outdoor weather for the building-energy simulation.

The same principles apply as in `data/clean/`:
- **raw files are never changed;**
- only impossible values are blanked, and each blank is flagged;
- the schema is documented here after each step runs.

| Step | Script | File | Rows | Size | Run on |
|---|---|---|---|---|---|
| k01 | `analysis/external/k01_knmi.py` | `knmi/knmi_290_hourly.parquet` | 13,992 | 298 kB | 2026-11-23 |
| k02 | `analysis/external/k02_ut_calendar.py` | `ut_calendar/ut_academic_calendar_2024_2026.csv` | 761 | 100 kB | 2026-11-23 |

---

## KNMI hourly weather, station 290 Twenthe

### Source (raw, unchanged)
- **File:** `knmi/raw/uurgeg_290_2021-2030.zip` (1,016,945 bytes), downloaded 2026-11-23 from `https://cdn.knmi.nl/knmi/map/page/klimatologie/gegevens/uurgegevens/uurgeg_290_2021-2030.zip`. KNMI last updated it on 2026-11-22.
- **SHA-256:** `3f76cbea4c06eff71136f49ff9d03fbe1baa17ef96af9f3b2306d79b8814bd2f`. k01 checks this fingerprint before every run and stops if it differs.
- **Contents:** `knmi/raw/uurgeg_290_2021-2030.txt` (7,956,683 bytes). 31 explanation lines, a header line, then 51,624 hourly rows (2021-01-01 → 2026-11-21), 25 columns.
- **KNMI's own note:** the hourly series may be inhomogeneous because of station moves and method changes, so it's not suited for long-term trend analysis. That doesn't affect our use: hour-by-hour outdoor conditions over 19 months.

### Raw format, the points that matter
- `HH` = 1–24 in **UT**. Hour `HH` covers (HH−1):00 → HH:00 UT. `HH` = 24 is midnight at the end of that date.
- `T` and `U` are observed **at the end** of the hour. `Q`, `SQ` and `FH` are sums or means **over** the hour.
- Most values are in tenths (0.1 °C, 0.1 m/s, 0.1 h). `Q` is in J/cm² per hour.
- `−1` in `SQ` or `RH` means a trace (< 0.05), not a negative value.
- **`RH` in KNMI means rain amount, not humidity.** Outdoor humidity is `U`.

### Step k01: `knmi/knmi_290_hourly.parquet`

**Rules:**
- **K1:** keep 2024-07-31 → 2026-03-05 (UT dates). That's our data period, 1 Aug 2024 → 4 Mar 2026 Amsterdam time, plus one day of margin on each side. The margin also covers the building data's UTC start, 2024-07-31 22:00.
- **K2:** convert units.
  - `T`/10 → °C, `FH`/10 → m/s, `SQ`/10 → h.
  - `Q` × 10,000 / 3,600 → mean W/m².
- **K3:** blank only impossible values: temperature outside −40…50 °C, humidity outside 0…100 %, radiation < 0. Each blank is flagged.
- **K4:** `SQ` = −1 → `sun_h` left empty, `flag_sun_trace` = TRUE. No number is invented.
- **K5:** the raw KNMI values are kept next to the converted ones.

**One row = one UT hour.**

| Column | Type | Meaning |
|---|---|---|
| `hour_start_utc` | TIMESTAMPTZ | Start of the KNMI hour, UTC. **Join key** with `hour_utc` (sensor tables) and `ts` (building energy) |
| `obs_time_utc` | TIMESTAMPTZ | End of the hour = when `temp_out_c` and `rh_out_pct` were observed |
| `knmi_date` | BIGINT | Raw KNMI date, YYYYMMDD |
| `knmi_hh` | BIGINT | Raw KNMI hour, 1–24 |
| `temp_out_c` | DOUBLE | Outdoor air temperature at 1.5 m, °C, at `obs_time_utc` |
| `solar_wm2` | DOUBLE | Global solar radiation, mean over the hour, W/m² |
| `sun_h` | DOUBLE | Sunshine duration in the hour, h (empty if KNMI reported a trace) |
| `wind_ms` | DOUBLE | Mean wind speed over the hour, m/s |
| `rh_out_pct` | BIGINT | Outdoor relative humidity, %, at `obs_time_utc` |
| `flag_temp_impossible` | BOOLEAN | TRUE where `temp_out_c` was blanked (K3) |
| `flag_rh_impossible` | BOOLEAN | TRUE where `rh_out_pct` was blanked (K3) |
| `flag_solar_impossible` | BOOLEAN | TRUE where `solar_wm2` was blanked (K3) |
| `flag_sun_trace` | BOOLEAN | TRUE where KNMI reported `SQ` = −1 (K4) |
| `raw_T` | BIGINT | KNMI `T`, as in the file (0.1 °C) |
| `raw_Q` | BIGINT | KNMI `Q`, as in the file (J/cm²) |
| `raw_SQ` | BIGINT | KNMI `SQ`, as in the file (0.1 h) |
| `raw_FH` | BIGINT | KNMI `FH`, as in the file (0.1 m/s) |
| `raw_U` | BIGINT | KNMI `U`, as in the file (%) |

### Results of the run (2026-11-23)
- 13,992 rows = 583 days × 24 h (2024-07-31 00:00 → 2026-03-05 24:00 UTC). **0 missing hours, 0 duplicates.**
- **0 values blanked**, 0 trace codes, 0 empty values in any column.

| Column | Min | Median | Max |
|---|---|---|---|
| `temp_out_c` | −10.3 | 10.2 | 36.7 |
| `solar_wm2` | 0 | 0 | 888.9 |
| `sun_h` | 0 | 0 | 1.0 |
| `wind_ms` | 0 | 3.0 | 13.0 |
| `rh_out_pct` | 23 | 86 | 100 |

### Joining example
```sql
SET TimeZone='UTC';
SELECT h.sensor, h.hour_utc, h.temp_mean AS temp_in_c, w.temp_out_c, w.solar_wm2
FROM 'data/clean/sensor_hourly.parquet' h
JOIN 'data/external/knmi/knmi_290_hourly.parquet' w ON w.hour_start_utc = h.hour_utc;
```

---

## UT academic calendar 2024-2025 and 2025-2026 (`ut_calendar/ut_academic_calendar_2024_2026.csv`)

Made by `analysis/external/k02_ut_calendar.py` on 2026-11-23.

**Source:** two official UT PDFs, read on 2026-11-23 and linked on https://www.utwente.nl/en/itc/education/study-details/academic-calendars/ :
- "ACADEMIC CALENDAR 2024-2025, FIRST & SECOND SEMESTER MSC"
- "ACADEMIC CALENDAR 2025-2026, FIRST & SECOND SEMESTER MSC"

The dates were **typed by hand** into the script from the PDFs. The PDFs themselves are not stored in the project.

- The central CES calendar PDFs for these years returned HTTP 404, and the general calendar page and rijksoverheid.nl only list later years. So these are the only dated official calendars found.
- They follow UT's university-wide quartile framework (rules on https://www.utwente.nl/en/service-portal/educational-support/planning-schedules/academic-calendar-year-cycle-and-holidays). Individual BSc programmes may differ slightly.
- The 2 January 2026 closure is also confirmed by https://www.utwente.nl/en/eemcs/damut/news/2024/12/17773/bridging-days-2026-and-2027-determined.
- The 2025-2026 PDF carries an old internal title ("2024_2025"), but its content is clearly 2025-2026.

**Rules:**
- Nothing is inferred. Dates outside the two PDFs (1–31 August 2024) get `period` = `not_covered`.
- The script checks three things: blocks don't overlap, there are no gaps inside the covered years, and no listed holiday or closure day falls on a weekend.

| Column | Type | Meaning |
|---|---|---|
| `date` | DATE | Calendar date (local, Amsterdam) |
| `academic_year` | VARCHAR | `2024-2025` / `2025-2026`; empty if not covered |
| `quartile` | VARCHAR | `Q1`–`Q4`, `summer`; empty if not covered |
| `iso_week` | INT | ISO week number, the same as the PDFs' week numbers |
| `weekday` | VARCHAR | Monday … Sunday |
| `is_weekend` | BOOL | Saturday or Sunday |
| `period` | VARCHAR | `lecture`, `exam`, `christmas_closure`, `spring_break`, `summer_selfstudy`, `resit_week`, `summer_holiday`, `intro_week`, `not_covered` (from the PDFs' colour legend; weekends take the period of their week) |
| `is_public_holiday` | BOOL | Cell marked "Public Holiday" |
| `is_closure_day` | BOOL | Cell marked "Bridging Day" (2024-25) or "Collective Closure" (2025-26) |
| `university_closed` | BOOL | Public holiday, closure day, or any day of the two Christmas closure weeks (weekends included) |
| `event` | VARCHAR | Text in the cell (Opening academic year, Master OD, Topic Fair, …), else empty |
| `source` | VARCHAR | Which PDF the date comes from |

**Key dates:**

| | 2024-2025 | 2025-2026 |
|---|---|---|
| Q1 lectures / exams | 2 Sep–27 Oct / 28 Oct–10 Nov 2024 | 1 Sep–26 Oct / 27 Oct–9 Nov 2025 |
| Q2 lectures | 11 Nov–22 Dec 2024 and 6–19 Jan 2025 | 10 Nov–21 Dec 2025 and 5–18 Jan 2026 |
| Christmas closure | 23 Dec 2024–5 Jan 2025 | 22 Dec 2025–4 Jan 2026 |
| Q2 exams | 20 Jan–2 Feb 2025 | 19 Jan–1 Feb 2026 |
| Spring break | 17–23 Feb 2025 | 23 Feb–1 Mar 2026 |
| Q3 exams | 7–20 Apr 2025 | 6–19 Apr 2026 |
| Public holidays | 25, 26 Dec; 1 Jan; 18, 21 Apr; 5 May; 29 May; 9 Jun | 25, 26 Dec; 1 Jan; 3, 6, 27 Apr; 5 May; 14 May; 25 May |
| Bridging / closure days | 27, 30, 31 Dec 2024; 30 May 2025 | 29, 30, 31 Dec 2025; 2 Jan 2026; 15 May 2026 |

**Result of the run:** 761 rows (2024-08-01 … 2026-08-31), with 17 public holidays, 9 closure days, 41 university-closed days and 33 `not_covered` days.

**Note:** the earlier analysis scripts (s02, s04) use Christmas *break* dates of 2024-12-21..2025-01-05 and 2025-12-20..2026-01-04. Those match this calendar's closure (23 Dec–5 Jan and 22 Dec–4 Jan) plus the weekend before.

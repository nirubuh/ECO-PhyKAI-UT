# `analysis/external/` — External Weather & Calendar Fetchers

Scripts that download and format external context datasets into `data/external/`.

## Contents
- **`k01_knmi.py`** — Downloads and parses KNMI station 290 (Twente) hourly outdoor weather data into `data/external/knmi/knmi_290_hourly.parquet`.
- **`k02_ut_calendar.py`** — Generates University of Twente academic/holiday calendar labels in `data/external/ut_calendar/`.

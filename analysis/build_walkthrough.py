"""Generate analysis/walkthrough.ipynb: a step-by-step guide to analysing the CFM data and deriving KPIs."""
import sys
import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md(r"""
# Walkthrough: from raw sensor data to KPIs

This notebook shows **how** to analyse the CFM room-sensor data and derive KPIs, step by step.
Each step follows the same pattern:

1. **Question** – what do we want to know?
2. **Why it matters for energy** – how the answer links to saving energy.
3. **How** – the query/code (run it, change it, play with it).
4. **What we learn** – read the output.
5. **KPI** – the metric that comes out of the step.

> A KPI is not just a number. Write down for each one: *name, formula, unit, baseline (today's value), target, and which project task (T1/T2/T3) it serves.* You only get a baseline by analysing the data first, which is what this notebook does.

**Tools:** [DuckDB](https://duckdb.org/docs/sql/introduction) runs SQL directly on the Parquet file (fast, little memory), pandas holds small results, matplotlib plots.
**Run:** select the kernel `.venv` at the project root in VS Code (or `.venv\Scripts\jupyter lab`) and run cells top to bottom.
""")

md(r"""
## Step 0 – Setup

The raw 2.1 GB JSON-lines file was converted once to Parquet by `01_to_parquet.py` (columnar, compressed, typed → 86 MB, queries take seconds).
Building energy was downloaded by `02_fetch_building_energy.py` from the open UT Energy API.
""")
code(r"""
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path.cwd().parent if Path.cwd().name == "analysis" else Path.cwd()
SENSORS = (ROOT / "data/eemcs-ecokai.parquet").as_posix()
ENERGY = (ROOT / "data/building_energy_hourly.parquet").as_posix()

con = duckdb.connect()
con.execute("SET TimeZone='Europe/Amsterdam'")          # campus local time for daily patterns
q = lambda sql: con.execute(sql).df()                   # helper: run SQL, get a DataFrame
pd.set_option("display.width", 200)
print(SENSORS)
""")

md(r"""
## Step 1 – Look at the raw data first

**Question:** what does one row look like, and how much data is there?
Always start by eyeballing rows: you spot units, missing fields and odd values before computing anything.
""")
code(r"""
q(f"SELECT * FROM '{SENSORS}' LIMIT 5")
""")
code(r"""
q(f'''
SELECT count(*) AS rows, count(DISTINCT sensor) AS sensors,
       min(time_received) AS first, max(time_received) AS last
FROM '{SENSORS}'
''')
""")
md(r"""
**What we learn:** each row is one LoRaWAN uplink (one radio message) from one sensor. Columns are mostly empty for a given sensor, because different sensor types report different fields → next step.
""")

md(r"""
## Step 2 – Which sensor measures what?

**Question:** what kinds of sensors are there, and what does each report?
**Why it matters:** KPIs depend on the measured quantity (you can't compute a CO₂ KPI from a motion sensor), and each sensor type has its own radio behaviour and energy cost.

**How:** two clues identify a device:
- the **DevEUI prefix** (first bytes of the ID are a manufacturer code: `A81758FFFE…` = Elsys, `0004A30B00…` = Microchip RN2483 LoRa module),
- the **set of fields** it reports (its "signature").
""")
code(r"""
profile = q(f'''
SELECT sensor,
  CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys'
       WHEN sensor LIKE '0004A30B00%' THEN 'RN2483-based'
       WHEN sensor LIKE '35343136%'   THEN 'ASCII-EUI'
       ELSE 'other' END AS family,
  count(*) AS messages,
  -- share of rows where each field is present
  avg((temp_c IS NOT NULL)::INT)         AS temp,
  avg((light IS NOT NULL)::INT)          AS light,
  avg((motion IS NOT NULL)::INT)         AS motion,
  avg((presence IS NOT NULL)::INT)       AS presence,
  avg((co2 IS NOT NULL)::INT)            AS co2,
  avg((sound_avg IS NOT NULL)::INT)      AS sound,
  avg((activity_level IS NOT NULL)::INT) AS activity
FROM '{SENSORS}'
WHERE SendPer IS NULL AND hw_ver IS NULL      -- drop configuration/status messages
GROUP BY sensor
''')
fields = ["temp", "light", "motion", "presence", "co2", "sound", "activity"]
profile["signature"] = profile[fields].gt(0.05).apply(lambda r: "+".join(f for f in fields if r[f]), axis=1)
profile.groupby(["family", "signature"]).agg(sensors=("sensor", "count"), messages=("messages", "sum"))
""")
md(r"""
**What we learn:** a big Elsys fleet (T/RH/light/motion/presence), 40 RN2483 nodes (T/RH/light/binary motion), 18 hourly desk sensors, and only **one** CO₂ sensor.

**Try it:** check what `motion` means per family: is it a count or a 0/1 flag?
```sql
SELECT family, max(motion), avg((motion>1)::INT) ...
```
""")

md(r"""
## Step 3 – How often do sensors send? (cadence)

**Question:** what is the time between two messages of the same sensor?
**Why it matters:** every message is a radio transmission, and on battery sensor nodes **the radio is usually the biggest energy cost**. Messages per day is the first, simplest energy KPI.

**How:** a *window function* `lag(time_received)` gives each row the previous timestamp of the same sensor; subtracting gives the gap.
""")
code(r"""
con.execute(f'''
CREATE OR REPLACE TABLE readings AS
SELECT r.*, p.family
FROM '{SENSORS}' r JOIN profile p USING (sensor)
WHERE r.SendPer IS NULL AND r.hw_ver IS NULL
''')
q('''
WITH gaps AS (
  SELECT family, epoch(time_received - lag(time_received) OVER (PARTITION BY sensor ORDER BY time_received)) AS gap_s
  FROM readings)
SELECT family,
  round(quantile_cont(gap_s, 0.5)) AS median_gap_s,
  round(avg((gap_s < 60)::INT), 3) AS share_gap_under_1min,   -- event-triggered extras
  round(86400 / avg(gap_s))        AS msgs_per_sensor_day
FROM gaps WHERE gap_s IS NOT NULL GROUP BY family ORDER BY family
''')
""")
md(r"""
**What we learn:** the median gap of ~300 s = a fixed **5-minute schedule**, plus extra event messages (gaps < 1 min) when motion/presence changes. About **300 messages per sensor-day.**

**KPI A1 – Uplinks per sensor-day** = messages / active sensor-days. Baseline ≈ 306. Lower is better, *if* information is kept (Step 7).
""")

md(r"""
## Step 4 – Clean the data

**Question:** which values are physically impossible?
**Why it matters:** error codes (e.g. 615 °C) ruin averages and models. Decide rules once, and apply them everywhere.
""")
code(r"""
q('''
SELECT family,
  sum((temp_c < 5 OR temp_c > 45)::INT)       AS bad_temp,
  sum((humidity <= 0 OR humidity > 100)::INT) AS bad_rh,
  sum((batt_mv < 3000)::INT)                  AS low_battery
FROM readings GROUP BY family
''')
""")
code(r"""
con.execute('''
CREATE OR REPLACE TABLE clean AS
SELECT * FROM readings
WHERE temp_c BETWEEN 5 AND 45 AND humidity BETWEEN 1 AND 100
''')
q("SELECT count(*) AS clean_rows FROM clean")
""")
md(r"""
**KPI C5 – Battery health** (share of readings below 3.0 V) falls out of this step for free: a policy that sends less should push this down.
""")

md(r"""
## Step 5 – Is the data redundant?

**Question:** when a sensor sends a new temperature, how much has it actually changed?
**Why it matters:** if the value hardly changes, the message carried almost no new information, so that radio energy was wasted. This is the core argument of the proposal (*event-triggered* sensing).

**How:** difference to the previous reading of the same sensor (`lag` again), then count how often it is below a **deadband** (0.2 °C is about twice the sensor resolution).
""")
code(r"""
q('''
WITH d AS (
  SELECT family,
    temp_c   - lag(temp_c)   OVER w AS d_temp,
    humidity - lag(humidity) OVER w AS d_rh,
    epoch(time_received - lag(time_received) OVER w)      AS gap_s
  FROM clean WINDOW w AS (PARTITION BY sensor ORDER BY time_received))
SELECT family,
  round(avg((abs(d_temp) < 0.2 AND abs(d_rh) < 2)::INT), 3) AS share_below_deadband
FROM d WHERE gap_s BETWEEN 240 AND 360      -- consecutive 5-minute messages
GROUP BY family
''')
""")
md(r"""
Let's *see* it for one sensor on one day:
""")
code(r"""
one_day = q('''
SELECT time_received, temp_c FROM clean
WHERE sensor = 'A81758FFFE04816A' AND time_received::DATE = DATE '2025-03-12'
ORDER BY time_received''')

# Deadband rule: transmit only when temperature moved >= 0.2 C since the last transmitted value
sent, last = [], None
for t in one_day.temp_c:
    s = last is None or abs(t - last) >= 0.2
    sent.append(s)
    last = t if s else last
one_day["sent"] = sent

fig, ax = plt.subplots(figsize=(10, 3.5))
ax.plot(one_day.time_received, one_day.temp_c, ".", color="0.7", label=f"all messages ({len(one_day)})")
ax.step(one_day.time_received[one_day.sent], one_day.temp_c[one_day.sent], where="post", color="C0", label="what the receiver knows")
ax.plot(one_day.time_received[one_day.sent], one_day.temp_c[one_day.sent], "o", color="C0", label=f"sent with deadband ({one_day.sent.sum()})")
ax.set_ylabel("°C"); ax.set_title("One room, one day: most 5-minute messages repeat known information"); ax.legend()
plt.show()
""")
md(r"""
**What we learn:** ~98% of 5-minute messages change temperature and humidity by less than the deadband. Room temperature evolves over **hours**, not minutes.

**KPIs from this step:**
- **A2 – Uplink reduction** = 1 − (messages sent by a policy / messages sent today).
- **B1 – Reconstruction error (MAE)** = mean |true value − value the receiver holds|. This is the *price* of sending less and must stay small.
""")

md(r"""
## Step 6 – When are rooms occupied?

**Question:** what share of time are rooms empty, and when?
**Why it matters:** (a) sensors can slow down when nothing happens; (b) heating, lighting and ventilation of empty rooms is the biggest *building-level* waste.

**How:** resample to hours per sensor; an hour is *occupied* if any motion or presence was reported.
""")
code(r"""
con.execute('''
CREATE OR REPLACE TABLE hourly AS
SELECT sensor, family, time_bucket(INTERVAL 1 HOUR, time_received) AS hour,
  avg(temp_c) AS temp, max(light) AS light_max,
  (sum(coalesce(motion,0)) > 0 OR max(coalesce(presence,0)) >= 1) AS occupied
FROM clean GROUP BY ALL
''')
heat = q('''
SELECT isodow(hour) AS weekday, hour(hour) AS hod, avg(occupied::INT) AS occupied_share
FROM hourly GROUP BY ALL''').pivot(index="weekday", columns="hod", values="occupied_share")

fig, ax = plt.subplots(figsize=(10, 3))
im = ax.imshow(heat, aspect="auto", cmap="Blues", vmin=0, vmax=0.6)
ax.set_yticks(range(7), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
ax.set_xlabel("hour of day"); ax.set_title("Share of sensor-hours with occupancy")
fig.colorbar(im); plt.show()
print("Unoccupied share of all sensor-hours:", round(1 - q("SELECT avg(occupied::INT) v FROM hourly").v[0], 3))
""")
md(r"""
**What we learn:** rooms are empty ~70% of the time; nights and weekends are nearly empty, yet sensors send at the same rate.

**KPIs:** **D3 – Unoccupied room-hours** (share), and per-room waste flags:
""")
code(r"""
q('''
SELECT family,
  round(avg(CASE WHEN hour(hour) >= 23 OR hour(hour) < 5
                 THEN (NOT occupied AND light_max > 50)::INT END), 4) AS D4_lights_on_empty_night,
  round(avg((NOT occupied AND temp > 22.5)::INT), 4)                     AS D5_warm_while_empty,
  round(avg((occupied AND temp < 19)::INT), 4)                           AS D6_cold_while_occupied
FROM hourly GROUP BY family
''')
""")
md(r"""
Each KPI needs a **threshold you can justify**: 50 lux ≈ artificial lighting at night, 22.5 °C ≈ above a normal setpoint, 19 °C ≈ comfort lower limit. Write the reason down next to the KPI and test how sensitive the result is (try 100 lux, 23 °C).
""")

md(r"""
## Step 7 – Benchmark: compare send policies on real data

**Question:** if a node only sent when something changed, how many messages would we save, and what would we lose?
**Why it matters:** this is the **baseline benchmark** that later AI/physics models (T2) must beat.

**How – a replay:** walk through the real stream in time order; at each message decide *send / don't send*; the receiver keeps the last value it got. Compare that against the full stream.
""")
code(r"""
def replay(temp, rh, occupied, times, temp_db=0.2, rh_db=2.0, heartbeat_s=3600):
    '''Deadband + occupancy-change + heartbeat policy. Returns a boolean 'sent' mask.'''
    sent = np.zeros(len(temp), bool)
    last = None
    for i in range(len(temp)):
        if last is None:
            s = True
        else:
            lt, ltemp, lrh, locc = last
            s = (occupied[i] != locc                      # occupancy changed -> tell immediately
                 or times[i] - lt >= heartbeat_s          # liveness message
                 or abs(temp[i] - ltemp) >= temp_db       # temperature moved
                 or abs(rh[i] - lrh) >= rh_db)            # humidity moved
        if s:
            sent[i] = True
            last = (times[i], temp[i], rh[i], occupied[i])
    return sent

def score(temp, occupied, sent):
    held = np.maximum.accumulate(np.where(sent, np.arange(len(sent)), 0))   # index of last sent msg
    return {"uplinks_kept_%": 100 * sent.mean(),
            "temp_MAE_C": np.abs(temp - temp[held]).mean(),
            "occupancy_wrong_%": 100 * (occupied != occupied[held]).mean()}

sample = q('''
SELECT sensor, epoch(time_received) t, temp_c, humidity,
       (coalesce(motion,0) > 0 OR coalesce(presence,0) >= 1) AS occ
FROM clean WHERE sensor IN (SELECT sensor FROM clean WHERE family IN ('Elsys','RN2483-based')
                            GROUP BY sensor ORDER BY sensor LIMIT 10)
ORDER BY sensor, time_received''')

rows = []
for temp_db in [0.1, 0.2, 0.3, 0.5]:
    res = []
    for _, g in sample.groupby("sensor"):
        sent = replay(g.temp_c.values, g.humidity.values, g.occ.values, g.t.values, temp_db=temp_db)
        res.append(score(g.temp_c.values, g.occ.values, sent))
    rows.append({"deadband_C": temp_db, **pd.DataFrame(res).mean().round(3).to_dict()})
tradeoff = pd.DataFrame(rows); tradeoff
""")
code(r"""
fig, ax = plt.subplots(figsize=(5, 3.5))
ax.plot(tradeoff["uplinks_kept_%"], tradeoff.temp_MAE_C, "o-")
for _, r in tradeoff.iterrows():
    ax.annotate(f"{r.deadband_C} °C", (r["uplinks_kept_%"], r.temp_MAE_C), textcoords="offset points", xytext=(5, 5))
ax.set_xlabel("uplinks kept (%)  ← less energy"); ax.set_ylabel("temperature MAE (°C)  ↓ better")
ax.set_title("Energy vs information trade-off (10 sensors)"); plt.show()
""")
md(r"""
**What we learn:** this curve **is** the benchmark. Every new method (a physics model, a learned predictor, an agent deciding when to sample) becomes one point on it. A method is better if it sits **lower-left**: fewer messages *and* smaller error, without losing occupancy events.

Full-fleet results for several policies (from `06_send_policy_benchmark.py`):
""")
code(r"""
pd.read_csv(ROOT / "analysis/out/send_policy_benchmark.csv")
""")

md(r"""
## Step 8 – Link rooms to building energy

**Question:** does building energy use follow occupancy?
**Why it matters:** if a building uses much energy while its rooms are empty, that is a conservation opportunity the agent can act on.

**How:** campus occupancy share per hour (from our sensors) joined with hourly building energy from the API.
""")
code(r"""
BUILDING = "ravelijn"     # any building in data/building_energy_hourly.parquet, e.g. "vrijhof"
link = q(f'''
WITH occ AS (SELECT hour, avg(occupied::INT) AS occupied_share FROM hourly GROUP BY hour HAVING count(*) >= 20)
SELECT e.ts AS hour, e.value AS kwh, o.occupied_share
FROM '{ENERGY}' e JOIN occ o ON o.hour = e.ts
WHERE e.building = '{BUILDING}' AND e.energy_type = 'electricity'
ORDER BY 1''')

fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 3.5), gridspec_kw={"width_ratios": [2, 1]})
week = link[(link.hour >= "2025-03-10") & (link.hour < "2025-03-17")]
a1.plot(week.hour, week.kwh, color="C1"); a1.set_ylabel(f"{BUILDING} kWh/h", color="C1")
a1b = a1.twinx(); a1b.plot(week.hour, week.occupied_share, color="C0"); a1b.set_ylabel("occupied share", color="C0")
a1.set_title(f"One week: {BUILDING} electricity vs occupancy")
a2.scatter(link.occupied_share, link.kwh, s=2, alpha=0.2); a2.set_xlabel("occupied share"); a2.set_ylabel("kWh/h")
a2.set_title(f"r = {link.kwh.corr(link.occupied_share):.2f}")
plt.tight_layout(); plt.show()
""")
md(r"""
**Always check time alignment when joining two sources.** Shift one series by a few hours and see where the correlation peaks. If it isn't at 0, either the timestamps mean different things (start vs end of the hour, UTC vs local) or there is a real lead/lag (e.g. ventilation starting before people arrive).
""")
code(r"""
occ_by_hour = link.groupby("hour").occupied_share.mean()   # de-duplicate hours (DST switch)
for lag in range(-3, 4):
    shifted = occ_by_hour.reindex(link.hour + pd.Timedelta(hours=lag)).values
    print(f"occupancy shifted {lag:+d} h -> r = {np.corrcoef(link.kwh, np.nan_to_num(shifted))[0, 1]:.3f}")
""")
md(r"""
Here the peak is at +1 h: the energy hour labelled *t* matches occupancy at *t+1 h*. Before building models on both sources, find out from the API documentation/Realised whether the timestamp marks the start or the end of the hour.
""")
code(r"""
empty, busy = link[link.occupied_share < 0.10], link[link.occupied_share >= 0.30]
print("D1 share of electricity used in near-empty hours:", round(empty.kwh.sum() / link.kwh.sum(), 3))
print("D2 empty-to-busy load ratio:", round(empty.kwh.mean() / busy.kwh.mean(), 2))
""")
md(r"""
**What we learn:** electricity tracks occupancy, but the building still draws ~half its busy-hour load when rooms are empty, which is the **base load** to attack.
⚠️ Correlation ≠ location: we don't know which building the sensors are in (ask CFM), and heating needs outdoor temperature to separate weather from occupancy.
""")

md(r"""
## Step 9 – Write the KPIs down properly

Collect every KPI in one table. This is what you discuss with your supervisors and track over the project.
""")
code(r"""
kpis = pd.DataFrame([
    ("A1", "Uplinks per sensor-day",        "messages / active sensor-days",                 "msgs/day", "≈306",        "↓ ≥30%",   "T1/T2"),
    ("A2", "Uplink reduction",              "1 − policy msgs / always-on msgs",             "%",        "0 (P3: 68)",  "≥30",      "T2"),
    ("A3", "Energy per sensing event",      "PPK2: sense + infer + radio",                  "mJ",       "measure",     "↓",        "T1"),
    ("A7", "Agent/LLM energy per decision", "Pi 5 + Hailo energy per invocation",           "J",        "measure",     "↓",        "T1/T3"),
    ("B1", "Temperature MAE",               "mean |true − held value|",                     "°C",       "P3: 0.038",   "<0.1",     "T2"),
    ("B4", "Occupancy accuracy",            "share of time receiver state is correct",      "%",        "P3: 100",     "≥99",      "T2"),
    ("C1", "Day coverage",                  "days with data / active days",                 "%",        "≥99.9",       "≥99",      "T3"),
    ("D1", "Empty-hour electricity share",  "kWh in hours <10% occupied / total kWh",       "%",        "≈8–10",       "↓",        "Climate"),
    ("D4", "Lights on in empty rooms",      "empty night hours >50 lux / empty night hours","%",        "2.3",         "↓",        "Climate"),
], columns=["id", "KPI", "formula", "unit", "baseline", "target", "task"])
kpis
""")

md(r"""
## Exercises (to make this your own)

1. **Sensitivity:** redo Step 6 with 100 lux and 23 °C. Which KPIs change a lot? Those need a well-argued threshold.
2. **Per-room view:** find the 5 rooms with the most *warm-while-empty* hours; are they the same as the lit-empty ones?
3. **Better policy:** in Step 7, replace the deadband with a *prediction*: send only when |measured − linear extrapolation of the last two sent values| > 0.2 °C. Where does it land on the trade-off plot?
4. **Heating:** download outdoor temperature (KNMI Twenthe), and check whether heat use still looks occupancy-independent after accounting for weather.
5. **Other building:** set `BUILDING = "vrijhof"` in Step 8, and try `heat` instead of `electricity`.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={
    "kernelspec": {"name": "python3", "display_name": "Python 3 (analysis venv)", "language": "python"}})
nbf.write(nb, sys.argv[1])
print("written", sys.argv[1], len(cells), "cells")

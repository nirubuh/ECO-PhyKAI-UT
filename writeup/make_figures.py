"""Diagrams for the week write-up (2026-11-26, user request: diagrams made with Python).
Only boxes, arrows and text: no data is read or generated. Output: writeup/figures/*.png
Run from the project root: .venv\\Scripts\\python.exe writeup\\make_figures.py
"""
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).parent / "figures"
OUT.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})

# colours: one hue per role, light fills, dark text
C = {"sensor": ("#E8F1FB", "#2F6DB3"), "pi": ("#E9F6EC", "#2E7D45"), "bms": ("#FDF1E4", "#B7651C"),
     "data": ("#F2EEF9", "#6A4C9C"), "grey": ("#F3F3F3", "#6B6B6B"), "warn": ("#FDECEC", "#B3383A")}


def canvas(w, h, size):
    fig, ax = plt.subplots(figsize=size)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, title, body="", role="grey", title_size=10, body_size=8.5, align="center"):
    fill, edge = C[role]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=1.2", fc=fill, ec=edge, lw=1.4))
    if body:
        ax.text(x + w / 2, y + h - 1.6, title, ha="center", va="top", fontsize=title_size, weight="bold", color=edge)
        tx = x + w / 2 if align == "center" else x + 1.5
        ax.text(tx, y + h - 5.0, body, ha=align, va="top", fontsize=body_size, color="#222222", linespacing=1.45)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=title_size, weight="bold", color=edge)


def arrow(ax, p, q, label="", color="#444444", style="-|>", ls="-", label_xy=None, label_size=8):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=12, color=color, lw=1.3, linestyle=ls,
                                 shrinkA=2, shrinkB=2))
    if label:
        lx, ly = label_xy if label_xy else ((p[0] + q[0]) / 2 + 1, (p[1] + q[1]) / 2)
        ax.text(lx, ly, label, fontsize=label_size, color=color, ha="left", va="center", style="italic")


def save(fig, name):
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("written", OUT / name)


# ------------------------------------------------------------------ 1. current workflow
fig, ax = canvas(100, 52, (11, 5.4))
ax.text(1, 51, "A. How it works today", fontsize=11, weight="bold", va="top")
box(ax, 1, 31, 27, 17, "Room sensors (LoRaWAN)",
    "108 sensors, about 90 rooms\ntemperature, humidity, light,\npresence / motion\nread + sent every 5 min, 24/7", "sensor")
box(ax, 36, 31, 27, 17, "UT data platform",
    "energydata.utwente.nl\nstores the readings\n(12.5 M messages,\nAug 2024 – Mar 2026)", "data")
box(ax, 71, 31, 28, 17, "Building heating (CFM)",
    "fixed time schedule\nheats rooms whether\nor not anyone is there\nno link to the sensors", "bms")
arrow(ax, (28, 39.5), (36, 39.5))
ax.text(67, 41.5, "no link", ha="center", va="center", fontsize=8.5, color=C["warn"][1], weight="bold")
ax.plot([63.5, 70.5], [39.5, 39.5], color=C["warn"][1], lw=1.2, ls=(0, (3, 2)))

ax.text(1, 27, "B. The study this week (existing data only, no hardware changes)", fontsize=11,
        weight="bold", va="top")
steps = [("1. Data", "sensor export,\nbuilding heat\nmeters, KNMI\nweather"),
         ("2. Cleaning", "impossible values\nblanked;\noccupancy per\n5-min slot"),
         ("3. Room model", "per room: cool-down\ntime τ, warm-up\nspeed, comfort\ntemperature"),
         ("4. Planners", "rules, statistics,\ntime-series,\nAI language\nmodels, new method"),
         ("5. Simulation", "hour by hour\nper room: tuned\n2024-25, tested\nonce 2025-26"),
         ("6. Results", "energy saved,\ncold hours,\nkWh + robustness")]
w, gap, x0 = 14.6, 2.2, 1
for i, (t, b) in enumerate(steps):
    x = x0 + i * (w + gap)
    box(ax, x, 1, w, 20, t, b, "pi" if i in (3, 4) else "data", title_size=9.5, body_size=8)
    if i < len(steps) - 1:
        arrow(ax, (x + w, 11), (x + w + gap, 11))
save(fig, "fig1_current_workflow.png")

# ------------------------------------------------------------------ 2. proposed system
fig, ax = canvas(100, 80, (10, 8))
box(ax, 2, 65, 96, 12, "Room sensors (existing) and Thingy:53 lab node",
    "measure temperature, humidity, light, presence   •   reactive quiet mode (30 min empty → 30 min reads, 1 h heartbeat)\n"
    "(−50 % climate reads, 12.8 % of always-on messages in 5-month replay; verified live on Thingy:53 over BLE)", "sensor")
arrow(ax, (50, 64), (50, 58.5), "LoRaWAN network feed  /  BLE for Thingy:53", label_xy=(51.5, 61.3))
box(ax, 2, 18, 96, 40, "", "", "pi")
ax.text(50, 56.6, "Raspberry Pi 5 gateway  —  one per building, 1.62 W PMIC idle measured (0.14 J / winter)", ha="center", va="top",
        fontsize=10.2, weight="bold", color=C["pi"][1])
box(ax, 4, 31, 29, 21, "Every Monday",
    "1. Which days will the room\n    be used? (last 8 weeks +\n    university closure dates)\n2. Expected arrival time\n"
    "3. Two-way Wilson wait:\n    steps up (28 d) & down (42 d)", "grey", body_size=8.2, align="left")
box(ax, 35.5, 31, 29, 21, "Every hour",
    "4. Start warming up in time\n    (room speed + weather\n    forecast with −2 °C buffer)\n5. Unified after 17:00: any\n"
    "    heated room empty for k h\n    → set back until midnight", "grey", body_size=8.2, align="left")
box(ax, 67, 31, 29, 21, "At once",
    "6. Safety rule: someone in a\n    set-back room → heating\n    back on at once\n\n"
    "Unknown sensor data never\ncounts as 'empty'", "warn", body_size=8.2, align="left")
box(ax, 4, 20.5, 44, 8.5, "Monitoring & T3 orchestration",
    "PMIC power, cold h, sensor health; local/offload/defer", "grey", body_size=8)
box(ax, 52, 20.5, 44, 8.5, "Optional AI advisor (off control loop)",
    "weekly CFM brief; Python owns numbers (0.61 Wh/winter)", "grey", body_size=8)
arrow(ax, (50, 18), (50, 12.5), "per room, per hour:  comfort  or  setback (16 °C; optional 15 °C closures)", label_xy=(51.5, 15.3))
box(ax, 2, 1, 96, 11.5, "Building heating control (CFM, existing)",
    "comfort = today's schedule     •     setback = 16 °C floor     •     if the Pi stops, the building keeps "
    "today's schedule", "bms")
save(fig, "fig2_system_design.png")

# ------------------------------------------------------------------ 3. one day of the rules (illustration only)
fig, ax = canvas(100, 34, (10, 3.6))
ax.text(1, 33, "Illustration of the rules on one heat day (not measured data)", fontsize=10, weight="bold", va="top")
x0, x1 = 8, 98


def hx(hour):
    return x0 + (x1 - x0) * hour / 24


for h in range(0, 25, 3):
    ax.text(hx(h), 0.8, f"{h:02d}:00", ha="center", fontsize=7.5, color="#555555")
    ax.plot([hx(h), hx(h)], [3, 25], color="#DDDDDD", lw=0.6, zorder=0)
lanes = [(19, "Heating"), (11, "People")]
for y, name in lanes:
    ax.text(1, y + 2.5, name, fontsize=9, weight="bold", va="center")
segs = [(0, 6, "set back", "grey"), (6, 8, "warm-up", "bms"), (8, 18, "comfort", "pi"), (18, 20, "set back", "grey"),
        (20, 22, "comfort", "warn"), (22, 24, "", "grey")]
for a, b, lab, role in segs:
    fill, edge = C[role]
    ax.add_patch(FancyBboxPatch((hx(a), 19), hx(b) - hx(a), 5, boxstyle="square,pad=0", fc=fill, ec=edge, lw=1))
    if lab:
        ax.text((hx(a) + hx(b)) / 2, 21.5, lab, ha="center", va="center", fontsize=7.8, color=edge)
for a, b in [(8.5, 12), (13, 17)]:
    ax.add_patch(FancyBboxPatch((hx(a), 11), hx(b) - hx(a), 5, boxstyle="square,pad=0", fc=C["sensor"][0],
                                ec=C["sensor"][1], lw=1))
    ax.text((hx(a) + hx(b)) / 2, 13.5, "present", ha="center", va="center", fontsize=7.8, color=C["sensor"][1])
ax.add_patch(FancyBboxPatch((hx(20), 11), hx(21) - hx(20), 5, boxstyle="square,pad=0", fc=C["sensor"][0],
                            ec=C["sensor"][1], lw=1))
ax.text(hx(20.5), 13.5, "back", ha="center", va="center", fontsize=7.8, color=C["sensor"][1])
notes = [(7, 24.2, 29.5, "center", "warm-up starts\nbefore expected arrival"),
         (18, 24.2, 29.5, "right", "1 h empty after 17:00 → timeout "),
         (20, 10.8, 6.2, "center", "return → safety rule heats again"),
         (22, 24.2, 29.5, "left", " 1 h empty → timeout")]
for h, y0, y1, ha, t in notes:
    ax.annotate(t, xy=(hx(h), y0), xytext=(hx(h), y1), ha=ha, va="center", fontsize=7.2,
                arrowprops=dict(arrowstyle="-", color="#888888", lw=0.8))
save(fig, "fig3_rules_one_day.png")

# ------------------------------------------------------------------ 4. future ideal case
fig, ax = canvas(100, 58, (10, 5.8))
box(ax, 32, 36, 36, 20, "Pi 5 gateway (building brain)",
    "heating plan per room (this design)\n+ sensing plan per room:\nwhich sensors are on, how often\n"
    "they read, when they send", "pi")
box(ax, 2, 36, 22, 20, "Building heating",
    "per-room setpoints or\nsmart radiator valves\n(needs CFM)", "bms")
box(ax, 76, 36, 22, 20, "Energy monitor",
    "Pi power (PMIC),\nnode energy per day,\nbuilding heat meters", "data")
arrow(ax, (32, 46), (24, 46), "", style="-|>")
ax.text(28, 47.5, "setpoints", ha="center", fontsize=7.8, style="italic", color="#444444")
arrow(ax, (76, 46), (68, 46), "", style="-|>")
ax.text(72, 47.5, "kWh, J", ha="center", fontsize=7.8, style="italic", color="#444444")

box(ax, 2, 4, 96, 24, "", "", "sensor")
ax.text(50, 26.6, "In each room: Thingy:53 as a local hub (or the sensor itself) switches sensors on and off",
        ha="center", va="top", fontsize=10.5, weight="bold", color=C["sensor"][1])
nodes = [("Presence / PIR", "always on (cheap),\nwakes the others", "pi"),
         ("Temperature / RH", "every 5 min when used,\n30–60 min when empty", "grey"),
         ("Light / CO₂ / air", "only while occupied\nor when asked", "grey"),
         ("Radio", "sends on change;\nsleeps otherwise", "grey")]
for i, (t, b, role) in enumerate(nodes):
    x = 5 + i * 23.5
    box(ax, x, 6, 20, 14.5, t, b, role, title_size=9.5, body_size=8)
arrow(ax, (42, 36), (42, 28), "", style="-|>")
ax.text(40.5, 32, "sensing plan:\non / off, interval", ha="right", va="center", fontsize=7.8, style="italic")
arrow(ax, (58, 28), (58, 36), "", style="-|>")
ax.text(59.5, 32, "events: arrival, departure,\ntemperature change", ha="left", va="center", fontsize=7.8,
        style="italic")
ax.text(50, 1.2, "Goal: the heating saving of this design, plus a sensing system that uses far less energy than "
        "today's always-on 5-min readings", ha="center", fontsize=8.3, color="#333333")
save(fig, "fig4_future_ideal.png")

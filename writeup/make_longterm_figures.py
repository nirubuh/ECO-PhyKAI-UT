"""Traceable Python diagrams for the BOM-based Long-Term System Design (2026-12-07).

Boxes, arrows, and text only (matching writeup/make_figures.py style); no data read or generated.
Outputs:
  writeup/figures/fig5_longterm_bom_architecture.png
  writeup/figures/fig6_longterm_t1_t2_t3_workflow.png

Run from the project root:
  .venv\\Scripts\\python.exe writeup\\make_longterm_figures.py
"""
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).parent / "figures"
OUT.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})

# Same role colour palette as writeup/make_figures.py
C = {
    "sensor": ("#E8F1FB", "#2F6DB3"),
    "pi": ("#E9F6EC", "#2E7D45"),
    "bms": ("#FDF1E4", "#B7651C"),
    "data": ("#F2EEF9", "#6A4C9C"),
    "grey": ("#F3F3F3", "#6B6B6B"),
    "warn": ("#FDECEC", "#B3383A"),
}


def canvas(w, h, size):
    fig, ax = plt.subplots(figsize=size)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, title, body="", role="grey", title_size=9.5, body_size=8.0, align="center", header_pad=1.5, body_pad=4.4):
    fill, edge = C[role]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=1.2", fc=fill, ec=edge, lw=1.4))
    if body:
        ax.text(x + w / 2, y + h - header_pad, title, ha="center", va="top", fontsize=title_size, weight="bold", color=edge)
        tx = x + w / 2 if align == "center" else x + 1.4
        ax.text(tx, y + h - body_pad, body, ha=align, va="top", fontsize=body_size, color="#222222", linespacing=1.4)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=title_size, weight="bold", color=edge)


def arrow(ax, p, q, label="", color="#444444", style="-|>", ls="-", label_xy=None, label_size=7.8, ha="left"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=11, color=color, lw=1.3, linestyle=ls,
                                 shrinkA=2, shrinkB=2))
    if label:
        lx, ly = label_xy if label_xy else ((p[0] + q[0]) / 2 + 0.8, (p[1] + q[1]) / 2)
        ax.text(lx, ly, label, fontsize=label_size, color=color, ha=ha, va="center", style="italic")


def save(fig, name):
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("written", OUT / name)


# ------------------------------------------------------------------ Fig 5: Full 3-Tier BOM Architecture
fig, ax = canvas(108, 86, (11.5, 8.8))
ax.text(1, 85, "ECO-PhyKAI Long-Term Architecture (3 Pilot Rooms · 3 Compute Tiers · Full BOM Measurement Stack)",
        fontsize=10.8, weight="bold", va="top", color="#1F3A52")

# --- Tier 1: Room Sensing Layer (left column, top) ---
box(ax, 1, 56, 73, 26, "", "", "sensor")
ax.text(37.5, 80.8, "Tier 1 — Room Sensing Layer (3 Pilot Rooms × 4 Nodes + 1 Bench DK)",
        ha="center", va="top", fontsize=9.0, weight="bold", color=C["sensor"][1])

box(ax, 2.8, 58, 25.5, 19.2, "3× Thingy:53 / room (battery)",
    "• BME688 (T/RH/eCO₂), light, accel\n"
    "• B4 reactive quiet (1 h heartbeat)\n"
    "• T2 consensus: 1 leader + 2 peers\n"
    "• Fault/drift resilience + dropout", "grey", title_size=8.4, body_size=7.4, align="left", body_pad=4.2)

box(ax, 29.8, 58, 27.2, 19.2, "1× nRF5340 DK / room (mains)",
    "• Vented enclosure, 5 V USB supply\n"
    "• Panasonic EKMB PIR (µA occupancy)\n"
    "• Sensirion SCD41 (true CO₂, gated)\n"
    "• Sensirion SHT45 (T/RH cal. ref.)", "grey", title_size=8.4, body_size=7.4, align="left", body_pad=4.2)

box(ax, 58.5, 58, 14.0, 19.2, "1× Bench DK",
    "• Firmware dev\n"
    "• Repeatable\n  power bench\n"
    "• Built-in J-Link\n  debug out", "grey", title_size=8.4, body_size=7.4, align="left", body_pad=4.2)

# Arrow Tier 1 -> Tier 2
arrow(ax, (37.5, 56), (37.5, 50.2),
      "Thread / BLE via 2× nRF52840 Dongle\n(#1 Border Router RCP  |  #2 Packet Sniffer)",
      label_xy=(39.0, 53.1), label_size=7.6)

# --- Tier 2: Edge Gateway Layer (left column, middle) ---
box(ax, 1, 22, 73, 28.2, "", "", "pi")
ax.text(37.5, 49.0, "Tier 2 — Edge Gateway: Pi 5 + AI HAT+ 2 (Hailo-10H) + 500 GB USB SSD",
        ha="center", va="top", fontsize=9.0, weight="bold", color=C["pi"][1])

box(ax, 2.8, 24, 22.5, 21.5, "Heating Control Rules",
    "• Weekly: 8-wk day rule +\n"
    "  arrival + 2-way Wilson k\n"
    "• Hourly: −2 °C forecast\n"
    "  buffer + unified 17:00\n"
    "• Instant safety rule", "grey", title_size=8.5, body_size=7.5, align="left", body_pad=4.2)

box(ax, 26.8, 24, 22.0, 21.5, "T2 Fusion & Sensing",
    "• Multi-node consensus\n"
    "  (median + residual gate)\n"
    "• Adaptive modality:\n"
    "  PIR gates SCD41 CO₂\n"
    "• Calibration vs SHT45", "grey", title_size=8.5, body_size=7.5, align="left", body_pad=4.2)

box(ax, 50.3, 24, 22.2, 21.5, "T3 Orch. & Module F",
    "• T3 layer: local / offload\n"
    "  / low-fidelity / defer\n"
    "• Off-loop weekly LLM\n"
    "  on Hailo-10H (advisory)\n"
    "• Raw trace log → SSD", "grey", title_size=8.5, body_size=7.5, align="left", body_pad=4.2)

# Arrows Tier 2 -> BMS & Tier 3
arrow(ax, (18, 22), (18, 15.2), "comfort / setback\n(fail-safe)", label_xy=(19.2, 18.6), label_size=7.6)
arrow(ax, (55, 22), (55, 15.2), "5-port GbE Switch + Cat6\nLinux tc netem (T3)", style="<|-|>",
      label_xy=(56.2, 18.6), label_size=7.6)

# --- Bottom left: CFM BMS ---
box(ax, 1, 2, 34.5, 13.2, "Building Heating Control (CFM BMS)",
    "• Comfort = schedule; Setback = 16 °C (15 °C opt.)\n"
    "• Fail-safe: if Pi stops, building keeps CFM schedule\n"
    "• Linked to UT Energy Data Platform (heat meters)",
    "bms", title_size=8.2, body_size=7.0, align="left", body_pad=4.0)

# --- Bottom middle: Tier 3 Jetson Orin Nano ---
box(ax, 38, 2, 36, 13.2, "Tier 3 — Edge Server (Jetson Orin Nano 8 GB)",
    "• Cloud stand-in for T3 split-inference & baselines\n"
    "• Offload only when link & energy budget allow\n"
    "• Controlled latency / loss / outage via tc netem",
    "data", title_size=8.0, body_size=7.0, align="left", body_pad=4.0)

# --- Right Column: T1 Energy Observability Measurement Stack ---
box(ax, 77.5, 2, 29.5, 80, "", "", "warn")
ax.text(92.25, 80.7, "T1 Energy Observability\nMeasurement Stack (BOM)",
        ha="center", va="top", fontsize=9.4, weight="bold", color=C["warn"][1])

box(ax, 79.3, 57.5, 25.9, 17.0, "MCU Node Profilers",
    "• 2× Nordic PPK2 (µA–A)\n"
    "• 1× Otii Arc Pro (scripted\n  reproducible runs)\n"
    "• Measures: read, inference,\n  radio TX & sleep energy",
    "grey", title_size=8.6, body_size=7.5, align="left", body_pad=4.0)

box(ax, 79.3, 27.5, 25.9, 19.0, "Gateway Power Meters",
    "• 2× FNIRSI FNB58 (USB-C\n  input logging, Pi + Hailo)\n"
    "• 2× Shelly Plug S (long-run\n  wall power)\n"
    "• On-board pmic_read_adc",
    "grey", title_size=8.6, body_size=7.5, align="left", body_pad=4.0)

box(ax, 79.3, 4.0, 25.9, 13.5, "Edge Server Metering",
    "• Korad KA3005P DC bench\n  supply (USB logging)\n"
    "• On-board tegrastats\n  (INA3221 rails)",
    "grey", title_size=8.6, body_size=7.5, align="left", body_pad=4.0)

# Dashed measurement arrows from T1 stack to Tiers 1, 2, 3
arrow(ax, (79.3, 66.0), (74.0, 66.0), "", color=C["warn"][1], ls="--")
arrow(ax, (79.3, 36.5), (74.0, 36.5), "", color=C["warn"][1], ls="--")
arrow(ax, (79.3, 10.5), (74.0, 10.5), "", color=C["warn"][1], ls="--")

save(fig, "fig5_longterm_bom_architecture.png")


# ------------------------------------------------------------------ Fig 6: T1/T2/T3 Workflow & Phased Rollout
fig, ax = canvas(108, 60, (11.5, 6.2))

ax.text(1, 59, "A. Coupled T1 / T2 / T3 Runtime Workflow (Sensing, Control, Orchestration & Energy Metering)",
        fontsize=10.5, weight="bold", va="top", color="#1F3A52")

stages = [
    ("1. Sense & Gate (T2)",
     "• PIR always on (µA)\n"
     "• Thingy:53 quiet mode\n"
     "• SCD41 CO₂ woken only\n  when room occupied\n"
     "• 3× Thingy consensus", "sensor"),
    ("2. Decide & Control (T2)",
     "• Pi 5 fuses room state\n"
     "• Physics heating rules:\n  day plan, −2 °C warm-up,\n  17:00 timeout, Wilson k\n"
     "• Instant safety rule", "pi"),
    ("3. Orchestrate (T3)",
     "• Reads netem RTT/loss,\n  battery & criticality\n"
     "• Picks: local, Jetson\n  offload, low-fidelity,\n  or deferred batch", "data"),
    ("4. Measure & Verify (T1)",
     "• PPK2 / Otii → node J\n"
     "• FNB58 / Shelly → Pi W\n"
     "• Korad → Jetson W\n"
     "• UT Energy Data → MWh\n"
     "• KPI: ≥30 % pipeline", "warn"),
]

bw, gap, x0 = 24.5, 2.5, 1.0
for i, (t, b, role) in enumerate(stages):
    x = x0 + i * (bw + gap)
    box(ax, x, 33, bw, 22, t, b, role, title_size=9.0, body_size=7.7, align="left", body_pad=4.4)
    if i < len(stages) - 1:
        arrow(ax, (x + bw, 44), (x + bw + gap, 44))

# Feedback arrow from Stage 4 back to Stage 1/3
ax.plot([94.2, 94.2, 13.2, 13.2], [33, 29.8, 29.8, 33], color="#666666", lw=1.1, ls="--")
arrow(ax, (13.2, 30.2), (13.2, 33.0), "", color="#666666")
ax.text(53.7, 30.7, "Energy budget & anomaly feedback (updates T3 policy, node sensing modes & weekly CFM brief)",
        ha="center", va="bottom", fontsize=7.6, style="italic", color="#555555")

ax.text(1, 26.5, "B. Phased Rollout & Refinement Plan (Bench → Single Room → Full 3-Room Pilot)",
        fontsize=10.5, weight="bold", va="top", color="#1F3A52")

phases = [
    ("Phase 1: Bench Calibration",
     "• Profile Thingy:53 & DK on PPK2/Otii\n"
     "• Measure Pi+Hailo (FNB58) & Jetson (Korad)\n"
     "• Calibrate BME688 vs SHT45 & eCO₂ vs SCD41\n"
     "• Validate kernel tc netem Pi ↔ Jetson T3\n"
     "Exit: real hardware ≥30 % T1 benchmark", "grey"),
    ("Phase 2: 1-Room Pilot",
     "• Mount 3× Thingy:53 + 1× DK in 1 CFM room\n"
     "• Verify Thread/BLE via nRF52840 Dongle\n"
     "• Validate T2 consensus (dropout & drift)\n"
     "• Verify PIR-gated SCD41 CO₂ + B4 live\n"
     "Exit: 2-week stable logging + consensus", "sensor"),
    ("Phase 3: 3-Room Pilot (2026-27)",
     "• Scale to 3 rooms (library + 2 Ravelijn)\n"
     "• Connect CFM BMS setback (or advisory)\n"
     "• Run full winter 2026-27 heating trial\n"
     "• Link to UT Energy Data heat meters\n"
     "Exit: full T1/T2/T3 paper & UT benchmark", "pi"),
]

pw, pgap = 33.6, 2.6
for i, (t, b, role) in enumerate(phases):
    x = 1.0 + i * (pw + pgap)
    box(ax, x, 2, pw, 21.0, t, b, role, title_size=9.0, body_size=7.6, align="left", body_pad=4.4)
    if i < len(phases) - 1:
        arrow(ax, (x + pw, 12.5), (x + pw + pgap, 12.5))

save(fig, "fig6_longterm_t1_t2_t3_workflow.png")

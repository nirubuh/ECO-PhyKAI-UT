"""Room plant model for the setback simulation (design: analysis/sim/DESIGN-simulation.md, section 4).

Written in a C-portable style on purpose: plain floats and loops, no pandas, no numpy inside the control path,
so the same logic can be ported line by line to C/C++ on the Pi. One call = one room, one hour.

Modes
-----
    comfort   the room follows today's operation:            T = T_S0(h)
    setback   heating off, free cooling with tau, floor F:   T' = max(F, T - (1 - exp(-1/tau)) * (T - T_out))
    recovery  heating back on at the room's warm-up speed:   T' = min(T + rate, T_S0(h+1))  (rejoins today's curve)

All temperatures in °C, tau in hours, rate in °C per hour.
"""
import math


def free_cooling_step(t_in, t_out, tau_h):
    """One hour of free cooling of a 1R1C room towards outdoors."""
    return t_in - (1.0 - math.exp(-1.0 / tau_h)) * (t_in - t_out)


def setback_step(t_in, t_out, tau_h, floor_c):
    """One hour in setback: free cooling, but the heating holds the floor temperature.
    If the room is already below the floor (rare: only when today's room was colder than the floor),
    the heating brings it to the floor in that hour (conservative: it costs heat)."""
    nxt = free_cooling_step(t_in, t_out, tau_h)
    return nxt if nxt > floor_c else floor_c


def recovery_step(t_in, rate_c_per_h, t_target):
    """One hour of warm-up at the room's measured speed, never overshooting today's temperature."""
    nxt = t_in + rate_c_per_h
    return nxt if nxt < t_target else t_target


def lead_hours(t_now, comfort_c, rate_c_per_h, tolerance_c=0.5):
    """Whole hours of warm-up needed to reach comfort - tolerance from t_now (0 if already there)."""
    need = (comfort_c - tolerance_c) - t_now
    if need <= 0.0:
        return 0
    return int(math.ceil(need / rate_c_per_h))


def predict_setback_end(t_start, t_out_list, tau_h, floor_c, forecast_buffer_c=0.0):
    """Temperature after a setback window (t_out_list = outdoor temperature for each hour of the window).
    Used by the on-day controller to decide when recovery must start.
    v4 (s21): forecast_buffer_c (default 0.0 for legacy callers; 2.0 C in v4 deployment) subtracts a
    conservative safety margin from forecasted outdoor temperatures so warm forecast misses do not delay warm-up."""
    t = t_start
    for t_out in t_out_list:
        t = setback_step(t, t_out - forecast_buffer_c, tau_h, floor_c)
    return t


def weather_fallback_tout(recent_tout_24h, default_c=0.0):
    """v4 fallback when live weather forecast is unavailable: min(last 24 h outdoor temp), C-portable."""
    vals = [x for x in recent_tout_24h if x is not None and not math.isnan(x)]
    return min(vals) if vals else default_c

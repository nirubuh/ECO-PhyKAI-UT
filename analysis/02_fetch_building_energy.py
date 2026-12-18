"""Download hourly building energy (electricity, heat, cold) from the open UT Energy API.

The CFM room-sensor export has no energy readings; these series give the energy context
needed to relate occupancy/climate to consumption.
"""
import json
import time
import urllib.request
from datetime import date

import polars as pl

API = "https://energyapi.utwente.nl/api/Energy/{resource}/{energy_type}?resolution=hour&from={start}%2000:00&to={end}%2000:00"
# Building names as the API spells them (list all with https://energyapi.utwente.nl/api/Energy).
# Not "campus": that resource is the total of all buildings.
BUILDINGS = ["zilverling", "carre", "ravelijn", "horst", "citadel", "technohal", "cubicus", "vrijhof"]
# BUILDINGS = ["ravelijn", "vrijhof"]
ENERGY_TYPES = ["electricity", "heat", "cold"]
PERIOD_START, PERIOD_END = date(2024, 8, 1), date(2026, 3, 5)


def month_starts(start, end):
    current = start.replace(day=1)
    while current < end:
        yield current
        current = date(current.year + current.month // 12, current.month % 12 + 1, 1)


def fetch(resource, energy_type, start, end):
    url = API.format(resource=resource, energy_type=energy_type, start=start, end=end)
    with urllib.request.urlopen(url, timeout=60) as response:
        payload = json.load(response)
    results = payload.get("results") or {}
    return results.get("unit"), results.get("data") or []


rows = []
for building in BUILDINGS:
    for energy_type in ENERGY_TYPES:
        months = list(month_starts(PERIOD_START, PERIOD_END)) + [PERIOD_END]
        count = 0
        for start, end in zip(months[:-1], months[1:]):
            try:
                unit, points = fetch(building, energy_type, start, end)
            except Exception as error:  # network hiccup: record and continue
                print("failed", building, energy_type, start, error)
                continue
            for point in points:
                rows.append((building, energy_type, unit, point["timestamp"], point["value"], point["corrected"]))
            count += len(points)
            time.sleep(0.2)
        print(f"{building:12s} {energy_type:12s} {count} hourly points")

frame = pl.DataFrame(rows, schema=["building", "energy_type", "unit", "ts", "value", "corrected"], orient="row")
frame = frame.with_columns(pl.col("ts").str.to_datetime(time_zone="UTC"))
frame.write_parquet("data/building_energy_hourly.parquet")
frame_summary = frame.group_by("building", "energy_type", "unit").agg(pl.len(), pl.col("value").mean()).sort("building")
print(frame_summary)

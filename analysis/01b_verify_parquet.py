"""Check that the Parquet file holds exactly what the raw JSON-lines export holds.

1. same number of rows as raw lines
2. for every key: number of lines containing it == number of non-null values in its column
3. 2,000 random lines: every field value identical after reading back from Parquet
"""
import json
import random
import sys
from collections import Counter
from datetime import datetime

import duckdb

RAW = sys.argv[1] if len(sys.argv) > 1 else "data/eemcs-ecokai.json/eemcs-ecokai.json"
FULL = sys.argv[2] if len(sys.argv) > 2 else "data/eemcs-ecokai.parquet"
RENAMED = {"Sensor": "SensorType"}

key_counts, lines = Counter(), []
with open(RAW, encoding="utf8") as source:
    for line in source:
        key_counts.update(json.loads(line).keys())
        lines.append(None)
raw_lines = len(lines)

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
rows = con.execute(f"SELECT count(*) FROM '{FULL}'").fetchone()[0]
print(f"1. rows: raw {raw_lines:,} vs parquet {rows:,} -> {'OK' if rows == raw_lines else 'MISMATCH'}")

problems = []
for key, count in key_counts.items():
    column = RENAMED.get(key, key)
    filled = con.execute(f'SELECT count("{column}") FROM \'{FULL}\'').fetchone()[0]
    if filled != count:
        problems.append((key, count, filled))
print(f"2. {len(key_counts)} keys checked, mismatches: {problems or 'none'}")

random.seed(7)
picks = set(random.sample(range(1, raw_lines + 1), 2000))
picked = {}
with open(RAW, encoding="utf8") as source:
    for number, line in enumerate(source, start=1):
        if number in picks:
            picked[number] = json.loads(line)
table = con.execute(f"SELECT * FROM '{FULL}' WHERE line_no IN ({','.join(map(str, picks))})").df()
differences = 0
for row in table.to_dict("records"):
    record = picked[row["line_no"]]
    for key, value in record.items():
        stored = row[RENAMED.get(key, key)]
        if key == "time_received":
            same = stored.to_pydatetime() == datetime.fromisoformat(value)
        elif isinstance(value, float) or isinstance(value, int) and not isinstance(value, bool):
            same = float(stored) == float(value)
        else:
            same = stored == value
        if not same:
            differences += 1
            if differences <= 5:
                print("   diff", row["line_no"], key, value, stored)
print(f"3. {len(table)} random lines compared field by field, differences: {differences}")

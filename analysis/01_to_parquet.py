"""Convert the raw CFM JSON-lines export into a lossless Parquet file.

Every key that appears anywhere in the export becomes a column and every line becomes a row.
Pass 1 discovers the keys and their value types; pass 2 writes the Parquet file in batches.

Column naming
- All keys keep their original name, except the config key `Sensor` (a device type code),
  which becomes `SensorType`: it differs from `sensor` (the device ID) only by letter case,
  and case-insensitive tools such as DuckDB/SQL would otherwise merge the two.
- `time_received` is stored as a UTC timestamp.
- `line_no` (1-based line number in the raw file) is added so every row can be traced back.

Usage: python analysis/01_to_parquet.py [source.jsonl] [target.parquet]
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime

import pyarrow as pa
import pyarrow.parquet as pq

SOURCE = sys.argv[1] if len(sys.argv) > 1 else "data/eemcs-ecokai.json/eemcs-ecokai.json"
TARGET = sys.argv[2] if len(sys.argv) > 2 else "data/eemcs-ecokai.parquet"
BATCH_ROWS = 500_000
RENAMED = {"Sensor": "SensorType"}


def discover_schema(path):
    """Pass 1: every key, the Python value types seen for it, and how many lines contain it."""
    value_types = defaultdict(Counter)
    lines = 0
    with open(path, encoding="utf8") as source:
        for line in source:
            lines += 1
            for key, value in json.loads(line).items():
                value_types[key][type(value).__name__] += 1
    return lines, value_types


def arrow_type(key, types):
    if key == "time_received":
        return pa.timestamp("us", tz="UTC")
    kinds = set(types) - {"NoneType"}
    if kinds <= {"bool"}:
        return pa.bool_()
    if kinds <= {"int"}:
        return pa.int64()
    if kinds <= {"int", "float"}:
        return pa.float64()
    return pa.string()  # strings, or a mix that can't be numeric: keep the text as-is


def convert(path, target, schema):
    raw_keys = [RENAMED_BACK.get(name, name) for name in schema.names if name != "line_no"]
    writer = pq.ParquetWriter(target, schema, compression="zstd")
    columns = {key: [] for key in raw_keys}
    line_numbers = []

    def flush():
        arrays = [pa.array(line_numbers, pa.int64())]
        for field, key in zip(list(schema)[1:], raw_keys):
            values = columns[key]
            if field.name == "time_received":
                # fromisoformat handles both '...:11.866855+00:00' and '...:11+00:00' (zero microseconds)
                arrays.append(pa.array([None if v is None else datetime.fromisoformat(v) for v in values],
                                       field.type))
            elif field.type == pa.string():
                arrays.append(pa.array([None if v is None else (v if isinstance(v, str) else json.dumps(v))
                                        for v in values], pa.string()))
            else:
                arrays.append(pa.array(values, field.type))
        writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
        for key in raw_keys:
            columns[key].clear()
        line_numbers.clear()

    with open(path, encoding="utf8") as source:
        for number, line in enumerate(source, start=1):
            record = json.loads(line)
            line_numbers.append(number)
            for key in raw_keys:
                columns[key].append(record.get(key))
            if len(line_numbers) == BATCH_ROWS:
                flush()
    if line_numbers:
        flush()
    writer.close()


lines, value_types = discover_schema(SOURCE)
print(f"pass 1: {lines:,} lines, {len(value_types)} distinct keys")
for key, types in sorted(value_types.items(), key=lambda kv: -sum(kv[1].values())):
    print(f"  {key:18s} {sum(types.values()):>11,}  {dict(types)}")

ordered = ["sensor", "time_received"] + sorted(k for k in value_types if k not in ("sensor", "time_received"))
RENAMED_BACK = {new: old for old, new in RENAMED.items()}
schema = pa.schema([pa.field("line_no", pa.int64())] +
                   [pa.field(RENAMED.get(k, k), arrow_type(k, value_types[k])) for k in ordered])
convert(SOURCE, TARGET, schema)
print(f"pass 2: wrote {pq.ParquetFile(TARGET).metadata.num_rows:,} rows x {len(schema)} columns to {TARGET}")

"""Describe every column and every row of the CFM sensor data (no filtering).

Outputs
- analysis/out/schema_columns.csv        one line per column: type, fill, sensors, range, examples
- analysis/out/schema_message_layouts.csv one line per distinct set of keys (message layout), covering all rows
- analysis/out/SCHEMA-REPORT.md           both tables, readable
"""
import duckdb
import pandas as pd

FULL = "data/eemcs-ecokai.parquet"
RAW = "data/eemcs-ecokai.json/eemcs-ecokai.json"

con = duckdb.connect()
con.execute("SET TimeZone='UTC'")
con.execute(f"CREATE VIEW data AS SELECT * FROM '{FULL}'")
schema = con.execute("DESCRIBE data").df()[["column_name", "column_type"]]
total_rows = con.execute("SELECT count(*) FROM data").fetchone()[0]
family_sql = """CASE WHEN sensor LIKE 'A81758FFFE%' THEN 'Elsys'
                     WHEN sensor LIKE '0004A30B00%' THEN 'RN2483'
                     WHEN sensor LIKE '35343136%'   THEN 'ASCII-EUI' ELSE 'other' END"""

columns = []
for name, kind in schema.itertuples(index=False):
    col = f'"{name}"'
    numeric = any(t in kind for t in ("INT", "DOUBLE", "FLOAT", "DECIMAL"))
    stats = con.execute(f"""
        SELECT count({col}) AS rows_filled,
               count(DISTINCT sensor) FILTER ({col} IS NOT NULL) AS sensors,
               string_agg(DISTINCT {family_sql}, ', ' ORDER BY {family_sql}) FILTER ({col} IS NOT NULL) AS families,
               count(DISTINCT {col}) AS distinct_values,
               min({col})::VARCHAR AS min_value, max({col})::VARCHAR AS max_value,
               min(time_received) FILTER ({col} IS NOT NULL)::DATE::VARCHAR AS first_seen,
               max(time_received) FILTER ({col} IS NOT NULL)::DATE::VARCHAR AS last_seen
        FROM data""").df().iloc[0].to_dict()
    top = con.execute(f"""
        SELECT {col}::VARCHAR AS v, count(*) AS n FROM data WHERE {col} IS NOT NULL
        GROUP BY 1 ORDER BY n DESC LIMIT 5""").df()
    stats["most_common_values"] = "; ".join(f"{v} ({n:,})" for v, n in top.itertuples(index=False))
    if kind.startswith("VARCHAR"):  # alphabetical min/max of text is meaningless; examples are shown instead
        stats["min_value"] = stats["max_value"] = None
    columns.append({"column": name, "type": kind, **stats,
                    "rows_filled_%": round(100 * stats["rows_filled"] / total_rows, 3)})

column_table = pd.DataFrame(columns)[["column", "type", "rows_filled", "rows_filled_%", "sensors", "families",
                                      "distinct_values", "min_value", "max_value", "most_common_values",
                                      "first_seen", "last_seen"]]
column_table.to_csv("analysis/out/schema_columns.csv", index=False)

# Message layouts: which combination of keys each row has. Together these cover every row.
non_null_list = ", ".join(
    f"CASE WHEN \"{c}\" IS NOT NULL THEN '{c}' END" for c in schema.column_name if c not in ("line_no",))
layouts = con.execute(f"""
    SELECT array_to_string(list_filter([{non_null_list}], lambda x: x IS NOT NULL), ' + ') AS keys_present,
           {family_sql} AS family,
           count(*) AS rows, count(DISTINCT sensor) AS sensors,
           min(time_received)::DATE::VARCHAR AS first_seen, max(time_received)::DATE::VARCHAR AS last_seen
    FROM data GROUP BY 1, 2 ORDER BY rows DESC""").df()
layouts.insert(0, "layout", range(1, len(layouts) + 1))
layouts.to_csv("analysis/out/schema_message_layouts.csv", index=False)
assert layouts.rows.sum() == total_rows, "layouts must account for every row"

raw_lines = sum(1 for _ in open(RAW, encoding="utf8"))
with open("analysis/out/SCHEMA-REPORT.md", "w", encoding="utf8") as report:
    report.write("# CFM sensor data: full schema report\n\n")
    report.write(f"Source: `{RAW}` ({raw_lines:,} lines) → `{FULL}` ({total_rows:,} rows × {len(schema)} columns). ")
    report.write("Every raw key is a column; no rows are filtered. Dates are UTC.\n\n")
    report.write("`line_no` = line in the raw file. `SensorType` = the raw config key `Sensor` "
                 "(renamed: it clashes with `sensor` in case-insensitive tools).\n\n")
    report.write(f"## Columns ({len(column_table)})\n\n")
    report.write(column_table.fillna("").to_markdown(index=False))
    report.write(f"\n\n## Message layouts ({len(layouts)}, covering all {layouts.rows.sum():,} rows)\n\n")
    report.write(layouts.to_markdown(index=False))
    report.write("\n")

pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 60)
print(f"raw lines {raw_lines:,} | parquet rows {total_rows:,} | columns {len(schema)} | layouts {len(layouts)}")
print(column_table.drop(columns=["most_common_values"]).to_string(index=False))

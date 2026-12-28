from pathlib import Path
import json
import sys

from dotenv import dotenv_values
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.database.connection import engine

REPORTS = ROOT / "reports" / "ai"
REPORTS.mkdir(parents=True, exist_ok=True)

print("\n=== AI CONFIGURATION VARIABLE NAMES ===")

config = dotenv_values(ROOT / ".env.ai")

for key in sorted(config):
    print(key)

print("\n=== APPROVED AI SCHEMA DISCOVERY ===")

query = text("""
    SELECT
        c.table_name,
        c.column_name,
        c.data_type,
        c.ordinal_position
    FROM information_schema.columns c
    JOIN information_schema.views v
      ON c.table_schema = v.table_schema
     AND c.table_name = v.table_name
    WHERE c.table_schema = 'ai_mart'
    ORDER BY
        c.table_name,
        c.ordinal_position
""")

schema = {}

with engine.connect() as connection:

    for row in connection.execute(query).mappings():

        name = f"ai_mart.{row['table_name']}"

        schema.setdefault(name, []).append({
            "column": row["column_name"],
            "type": row["data_type"]
        })

if len(schema) != 19:
    raise RuntimeError(
        f"Expected 19 approved views, found {len(schema)}"
    )

for view, columns in schema.items():

    print(f"\n{view}")

    for column in columns:
        print(
            f"  {column['column']}: "
            f"{column['type']}"
        )

metadata = {
    "schema": "ai_mart",
    "view_count": len(schema),
    "column_count": sum(
        len(columns)
        for columns in schema.values()
    ),
    "views": schema
}

(REPORTS / "ai_schema_catalog.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== SCHEMA DISCOVERY SUMMARY ===")
print(f"Approved views: {metadata['view_count']}")
print(f"Total columns: {metadata['column_count']}")

engine.dispose()

print("\nAI SCHEMA DISCOVERY COMPLETED SUCCESSFULLY.")

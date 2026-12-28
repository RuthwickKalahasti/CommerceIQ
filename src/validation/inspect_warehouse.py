from sqlalchemy import text
from src.database.connection import engine

print("\n=== ACTUAL WAREHOUSE TABLES ===\n")

with engine.connect() as conn:

    conn.execute(text("SET TRANSACTION READ ONLY"))

    tables = conn.execute(text("""
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_schema IN ('silver', 'gold')
          AND table_type = 'BASE TABLE'
        ORDER BY table_schema, table_name
    """)).all()

    for schema, table in tables:

        preparer = conn.dialect.identifier_preparer

        qualified = (
            preparer.quote_identifier(schema)
            + "."
            + preparer.quote_identifier(table)
        )

        count = conn.execute(
            text(f"SELECT COUNT(*) FROM {qualified}")
        ).scalar_one()

        print(f"{schema}.{table}: {count:,}")

    conn.rollback()

    print(f"\nTotal warehouse tables: {len(tables)}")

print("\nWAREHOUSE INSPECTION COMPLETE.")

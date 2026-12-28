from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
from psycopg import sql
import psycopg
import pandas as pd
import json
import time
import os

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

start = time.perf_counter()

connection = psycopg.connect(
    host=os.environ["POSTGRES_HOST"],
    port=int(os.environ["POSTGRES_PORT"]),
    dbname=os.environ["POSTGRES_DB"],
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"]
)

audit = []

try:
    with connection.transaction():
        with connection.cursor() as cur:

            script = (
                ROOT / "sql" / "02_analytics_views.sql"
            ).read_text(encoding="utf-8-sig")

            cur.execute(script)

            print("\n=== ANALYTICAL VIEWS ===")

            cur.execute("""
                SELECT table_name
                FROM information_schema.views
                WHERE table_schema = 'analytics'
                ORDER BY table_name
            """)

            views = [row[0] for row in cur.fetchall()]

            for view in views:

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM analytics.{}"
                    ).format(sql.Identifier(view))
                )

                count = cur.fetchone()[0]

                audit.append({
                    "view": view,
                    "rows": count
                })

                print(f"[PASS] {view}: {count:,} rows")

            print("\n=== ANALYTICAL INTEGRITY ===")

            checks = [
                (
                    "Order grain",
                    "SELECT COUNT(*) FROM gold.fact_orders",
                    "SELECT COUNT(*) FROM analytics.v_orders"
                ),
                (
                    "Item grain",
                    "SELECT COUNT(*) FROM gold.fact_order_items",
                    "SELECT COUNT(*) FROM analytics.v_order_items"
                ),
                (
                    "Monthly delivered GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(delivered_gmv) FROM analytics.v_monthly_sales"
                ),
                (
                    "Category delivered GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(delivered_gmv) FROM analytics.v_category_performance"
                ),
                (
                    "Seller delivered GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(delivered_gmv) FROM analytics.v_seller_performance"
                ),
                (
                    "Customer delivered GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(historical_merchandise_value) FROM analytics.v_customer_performance"
                ),
                (
                    "Payment value",
                    "SELECT total_recorded_payments FROM analytics.v_executive_kpis",
                    "SELECT SUM(recorded_payment_value) FROM analytics.v_payment_performance"
                )
            ]

            for name, source_query, target_query in checks:

                cur.execute(source_query)
                source = cur.fetchone()[0]

                cur.execute(target_query)
                target = cur.fetchone()[0]

                if source != target:
                    raise RuntimeError(
                        f"{name}: {source} != {target}"
                    )

                print(f"[PASS] {name}: {target}")

            print("\n=== EXECUTIVE KPIs ===")

            cur.execute(
                "SELECT * FROM analytics.v_executive_kpis"
            )

            columns = [c.name for c in cur.description]
            kpis = dict(zip(columns, cur.fetchone()))

            for metric, value in kpis.items():
                print(f"{metric}: {value}")

            print("\n=== TOP 10 PRODUCT CATEGORIES ===")

            cur.execute("""
                SELECT category, delivered_gmv, items_sold
                FROM analytics.v_category_performance
                ORDER BY delivered_gmv DESC
                LIMIT 10
            """)

            for row in cur.fetchall():
                print(row)

            print("\n=== CUSTOMER RETENTION SUMMARY ===")

            cur.execute("""
                SELECT
                    COUNT(*) AS customers,
                    COUNT(*) FILTER (
                        WHERE is_repeat_customer
                    ) AS repeat_customers,
                    ROUND(
                        100.0 * COUNT(*) FILTER (
                            WHERE is_repeat_customer
                        ) / NULLIF(COUNT(*), 0), 2
                    ) AS repeat_customer_rate_pct
                FROM analytics.v_customer_performance
            """)

            customer_summary = dict(
                zip(
                    [c.name for c in cur.description],
                    cur.fetchone()
                )
            )

            print(customer_summary)

    pd.DataFrame(audit).to_csv(
        ROOT / "reports" / "analytics_view_audit.csv",
        index=False
    )

    metadata = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "views_created": len(audit),
        "integrity_checks_passed": len(checks),
        "executive_kpis": kpis,
        "customer_summary": customer_summary,
        "execution_seconds": round(
            time.perf_counter() - start, 2
        )
    }

    (ROOT / "reports" / "analytics_metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str),
        encoding="utf-8"
    )

    print("\n=== ANALYTICS METADATA ===")
    print(json.dumps(metadata, indent=2, default=str))

    print("\nANALYTICAL VIEWS COMPLETED SUCCESSFULLY.")

finally:
    connection.close()

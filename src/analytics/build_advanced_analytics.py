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

views = [
    "v_customer_rfm",
    "v_rfm_summary",
    "v_cohort_retention",
    "v_category_pareto",
    "v_seller_concentration",
    "v_delivery_review_impact",
    "v_payment_installments",
    "v_geographic_logistics",
    "v_customer_value_distribution",
    "v_delivery_correlation"
]

audit = []
results = {}

try:
    with connection.transaction():
        with connection.cursor() as cur:

            script = (
                ROOT / "sql" / "03_advanced_analytics.sql"
            ).read_text(encoding="utf-8-sig")

            cur.execute(script)

            print("\n=== ADVANCED ANALYTICAL VIEWS ===")

            for view in views:

                cur.execute(
                    sql.SQL(
                        "SELECT COUNT(*) FROM analytics.{}"
                    ).format(sql.Identifier(view))
                )

                count = cur.fetchone()[0]

                if count == 0:
                    raise RuntimeError(f"Empty view: {view}")

                audit.append({
                    "view": view,
                    "rows": count
                })

                print(f"[PASS] {view}: {count:,} rows")

            checks = [
                (
                    "RFM customer count",
                    "SELECT COUNT(*) FROM analytics.v_customer_performance",
                    "SELECT COUNT(*) FROM analytics.v_customer_rfm"
                ),
                (
                    "RFM segment coverage",
                    "SELECT COUNT(*) FROM analytics.v_customer_rfm",
                    "SELECT SUM(customer_count) FROM analytics.v_rfm_summary"
                ),
                (
                    "RFM monetary reconciliation",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(total_monetary_value) FROM analytics.v_rfm_summary"
                ),
                (
                    "Cohort month zero",
                    "SELECT 0",
                    "SELECT COUNT(*) FROM analytics.v_cohort_retention WHERE month_number = 0 AND active_customers <> cohort_size"
                ),
                (
                    "Cohort bounds",
                    "SELECT 0",
                    "SELECT COUNT(*) FROM analytics.v_cohort_retention WHERE active_customers > cohort_size OR month_number < 0"
                ),
                (
                    "Category Pareto GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(delivered_gmv) FROM analytics.v_category_pareto"
                ),
                (
                    "Seller concentration GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(delivered_gmv) FROM analytics.v_seller_concentration"
                ),
                (
                    "Geographic GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(delivered_gmv) FROM analytics.v_geographic_logistics"
                ),
                (
                    "Customer decile GMV",
                    "SELECT delivered_gmv FROM analytics.v_executive_kpis",
                    "SELECT SUM(merchandise_value) FROM analytics.v_customer_value_distribution"
                ),
                (
                    "Installment payment value",
                    "SELECT total_recorded_payments FROM analytics.v_executive_kpis",
                    "SELECT SUM(recorded_payment_value) FROM analytics.v_payment_installments"
                )
            ]

            print("\n=== ADVANCED INTEGRITY CHECKS ===")

            for name, query_a, query_b in checks:

                cur.execute(query_a)
                a = cur.fetchone()[0]

                cur.execute(query_b)
                b = cur.fetchone()[0]

                if a != b:
                    raise RuntimeError(
                        f"FAILED: {name}: {a} != {b}"
                    )

                print(f"[PASS] {name}: {b}")

            queries = {
                "RFM SEGMENTS": """
                    SELECT *
                    FROM analytics.v_rfm_summary
                    ORDER BY total_monetary_value DESC
                """,
                "CATEGORY PARETO SUMMARY": """
                    SELECT
                        abc_class,
                        COUNT(*) AS categories,
                        SUM(delivered_gmv) AS delivered_gmv,
                        ROUND(
                            100.0 * SUM(delivered_gmv)
                            / NULLIF(MAX(total_gmv), 0), 2
                        ) AS gmv_share_pct
                    FROM analytics.v_category_pareto
                    GROUP BY abc_class
                    ORDER BY abc_class
                """,
                "DELIVERY REVIEW IMPACT": """
                    SELECT *
                    FROM analytics.v_delivery_review_impact
                    ORDER BY sort_order
                """,
                "DELIVERY CORRELATION": """
                    SELECT *
                    FROM analytics.v_delivery_correlation
                """,
                "CUSTOMER VALUE DECILES": """
                    SELECT *
                    FROM analytics.v_customer_value_distribution
                    ORDER BY value_decile
                """,
                "SELLER CONCENTRATION": """
                    SELECT
                        COUNT(*) AS sellers,
                        ROUND(
                            100.0 * SUM(delivered_gmv) FILTER (
                                WHERE seller_rank <= 10
                            ) / NULLIF(SUM(delivered_gmv), 0), 2
                        ) AS top_10_seller_share_pct,
                        ROUND(
                            100.0 * SUM(delivered_gmv) FILTER (
                                WHERE seller_rank <= 100
                            ) / NULLIF(SUM(delivered_gmv), 0), 2
                        ) AS top_100_seller_share_pct
                    FROM analytics.v_seller_concentration
                """,
                "COHORT RETENTION SUMMARY": """
                    SELECT
                        month_number,
                        COUNT(*) AS observed_cohorts,
                        SUM(cohort_size) AS eligible_customers,
                        SUM(active_customers) AS active_customers,
                        ROUND(
                            100.0 * SUM(active_customers)
                            / NULLIF(SUM(cohort_size), 0), 2
                        ) AS weighted_retention_pct
                    FROM analytics.v_cohort_retention
                    WHERE month_number <= 6
                        AND NOT boundary_month
                    GROUP BY month_number
                    ORDER BY month_number
                """
            }

            for title, query in queries.items():

                cur.execute(query)

                columns = [c.name for c in cur.description]
                rows = cur.fetchall()

                results[title] = [
                    dict(zip(columns, row))
                    for row in rows
                ]

                print(f"\n=== {title} ===")

                print(
                    pd.DataFrame(
                        rows, columns=columns
                    ).to_string(index=False)
                )

            cur.execute("""
                SELECT COUNT(*)
                FROM information_schema.views
                WHERE table_schema = 'analytics'
            """)

            total_views = cur.fetchone()[0]

    pd.DataFrame(audit).to_csv(
        ROOT / "reports" / "advanced_analytics_audit.csv",
        index=False
    )

    metadata = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "advanced_views": len(views),
        "total_analytical_views": total_views,
        "integrity_checks_passed": len(checks),
        "execution_seconds": round(
            time.perf_counter() - start, 2
        ),
        "business_insights": results
    }

    (ROOT / "reports" / "advanced_analytics_metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str),
        encoding="utf-8"
    )

    print("\n=== ADVANCED ANALYTICS METADATA ===")
    print(f"Advanced views: {len(views)}")
    print(f"Total analytical views: {total_views}")
    print(f"Integrity checks passed: {len(checks)}")
    print(f"Execution seconds: {metadata['execution_seconds']}")

    print("\nADVANCED ANALYTICS COMPLETED SUCCESSFULLY.")

finally:
    connection.close()

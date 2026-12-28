from pathlib import Path
from datetime import datetime, timezone
from dotenv import dotenv_values

import json
import secrets
import time
import psycopg

from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]

ENV_FILE = ROOT / ".env"
AI_ENV_FILE = ROOT / ".env.ai"
REPORT_DIR = ROOT / "reports" / "ai"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

ROLE = "commerceiq_ai_reader"
SCHEMA = "ai_mart"

start = time.perf_counter()

admin_config = dotenv_values(ENV_FILE)

required = [
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD"
]

for key in required:
    if not admin_config.get(key):
        raise RuntimeError(
            f"Missing database configuration: {key}"
        )

db_config = {
    "host": admin_config["POSTGRES_HOST"],
    "port": int(admin_config["POSTGRES_PORT"]),
    "dbname": admin_config["POSTGRES_DB"]
}

APPROVED_VIEWS = [
    "v_executive_kpis",
    "v_monthly_sales",
    "v_daily_sales",
    "v_category_performance",
    "v_state_performance",
    "v_monthly_logistics",
    "v_payment_performance",
    "v_reconciliation",
    "v_review_performance",
    "v_rfm_summary",
    "v_cohort_retention",
    "v_category_pareto",
    "v_delivery_review_impact",
    "v_payment_installments",
    "v_geographic_logistics",
    "v_customer_value_distribution",
    "v_delivery_correlation"
]

extra_views = [
    "v_daily_state",
    "v_category_month_state"
]

all_views = APPROVED_VIEWS + extra_views

print("\n=== AI DATABASE SECURITY SETUP ===")

with psycopg.connect(
    **db_config,
    user=admin_config["POSTGRES_USER"],
    password=admin_config["POSTGRES_PASSWORD"]
) as connection:

    with connection.cursor() as cur:

        cur.execute(
            "SELECT EXISTS("
            "SELECT 1 FROM pg_roles WHERE rolname = %s"
            ")",
            (ROLE,)
        )

        role_exists = cur.fetchone()[0]

        if AI_ENV_FILE.exists():

            ai_config = dotenv_values(AI_ENV_FILE)

            password = ai_config.get("AI_DB_PASSWORD")

            if not password:
                raise RuntimeError(
                    "AI database password is missing."
                )

            if ai_config.get("AI_DB_USER") != ROLE:
                raise RuntimeError(
                    "Unexpected AI database identity."
                )

        else:

            if role_exists:
                raise RuntimeError(
                    "AI role already exists but local "
                    "credentials are missing. "
                    "Stopping to protect existing configuration."
                )

            password = secrets.token_hex(32)

            AI_ENV_FILE.write_text(
                f"AI_DB_USER={ROLE}\n"
                f"AI_DB_PASSWORD={password}\n"
                "AI_PROVIDER=\n"
                "AI_MODEL=\n"
                "OPENAI_API_KEY=\n"
                "GEMINI_API_KEY=\n",
                encoding="utf-8"
            )

        if not role_exists:

            cur.execute(
                sql.SQL("""
                    CREATE ROLE {}
                    LOGIN
                    NOSUPERUSER
                    NOCREATEDB
                    NOCREATEROLE
                    NOINHERIT
                    NOREPLICATION
                    NOBYPASSRLS
                    PASSWORD {}
                """).format(
                    sql.Identifier(ROLE),
                    sql.Literal(password)
                )
            )

            print("[PASS] Dedicated AI role created.")

        else:

            cur.execute(
                sql.SQL("""
                    ALTER ROLE {}
                    LOGIN
                    NOSUPERUSER
                    NOCREATEDB
                    NOCREATEROLE
                    NOINHERIT
                    NOREPLICATION
                    NOBYPASSRLS
                    PASSWORD {}
                """).format(
                    sql.Identifier(ROLE),
                    sql.Literal(password)
                )
            )

            print("[PASS] Existing AI role configured.")

        cur.execute("""
            SELECT COUNT(*)
            FROM pg_auth_members m
            JOIN pg_roles r
                ON r.oid = m.member
            WHERE r.rolname = %s
        """, (ROLE,))

        if cur.fetchone()[0] != 0:
            raise RuntimeError(
                "AI role has unexpected role memberships."
            )

        settings = [
            "default_transaction_read_only TO on",
            "statement_timeout TO '8s'",
            "lock_timeout TO '2s'",
            "idle_in_transaction_session_timeout TO '15s'",
            "search_path TO pg_catalog, ai_mart"
        ]

        for setting in settings:

            cur.execute(
                sql.SQL(
                    "ALTER ROLE {} SET "
                ).format(
                    sql.Identifier(ROLE)
                ) + sql.SQL(setting)
            )

        cur.execute(
            sql.SQL(
                "GRANT CONNECT ON DATABASE {} TO {}"
            ).format(
                sql.Identifier(db_config["dbname"]),
                sql.Identifier(ROLE)
            )
        )

        cur.execute(
            "CREATE SCHEMA IF NOT EXISTS ai_mart"
        )

        cur.execute(
            "REVOKE ALL ON SCHEMA ai_mart FROM PUBLIC"
        )

        cur.execute(
            sql.SQL(
                "REVOKE ALL ON SCHEMA ai_mart FROM {}"
            ).format(
                sql.Identifier(ROLE)
            )
        )

        cur.execute(
            sql.SQL(
                "GRANT USAGE ON SCHEMA ai_mart TO {}"
            ).format(
                sql.Identifier(ROLE)
            )
        )

        print("[PASS] Dedicated AI schema configured.")

        print("\n=== APPROVED ANALYTICAL VIEWS ===")

        for view in APPROVED_VIEWS:

            cur.execute(
                sql.SQL("""
                    CREATE OR REPLACE VIEW ai_mart.{} AS
                    SELECT *
                    FROM analytics.{}
                """).format(
                    sql.Identifier(view),
                    sql.Identifier(view)
                )
            )

            print(f"[CREATED] ai_mart.{view}")

        # Combined date and geography analysis.
        # No order or customer identifiers are exposed.

        cur.execute("""
            CREATE OR REPLACE VIEW ai_mart.v_daily_state AS
            SELECT
                purchase_date,
                customer_state,
                order_status,
                COUNT(*) AS total_orders,

                COUNT(*) FILTER (
                    WHERE is_delivered
                ) AS delivered_orders,

                COALESCE(
                    SUM(merchandise_value) FILTER (
                        WHERE is_delivered
                    ), 0
                ) AS delivered_gmv,

                COALESCE(
                    SUM(payment_total), 0
                ) AS recorded_payments,

                COALESCE(
                    SUM(freight_value) FILTER (
                        WHERE is_delivered
                    ), 0
                ) AS delivered_freight,

                COUNT(*) FILTER (
                    WHERE delivery_performance = 'on_time'
                ) AS on_time_orders,

                COUNT(*) FILTER (
                    WHERE delivery_performance = 'late'
                ) AS late_orders,

                SUM(delivery_days) AS delivery_days_sum,
                COUNT(delivery_days) AS delivery_days_count,

                SUM(avg_review_score) AS review_score_sum,
                COUNT(avg_review_score) AS reviewed_orders

            FROM analytics.v_orders
            GROUP BY
                purchase_date,
                customer_state,
                order_status
        """)

        cur.execute("""
            CREATE OR REPLACE VIEW ai_mart.v_category_month_state AS
            SELECT
                DATE_TRUNC(
                    'month', purchase_date
                )::date AS month_start,

                customer_state,
                category,

                COUNT(*) AS items_sold,

                COUNT(DISTINCT order_id)
                    AS distinct_orders,

                SUM(merchandise_value)
                    AS delivered_gmv,

                SUM(freight_value)
                    AS freight_value

            FROM analytics.v_order_items

            WHERE is_delivered

            GROUP BY
                1,
                customer_state,
                category
        """)

        print("[CREATED] ai_mart.v_daily_state")
        print("[CREATED] ai_mart.v_category_month_state")

        cur.execute("""
            REVOKE ALL ON ALL TABLES
            IN SCHEMA ai_mart FROM PUBLIC
        """)

        cur.execute(
            sql.SQL("""
                REVOKE ALL ON ALL TABLES
                IN SCHEMA ai_mart FROM {}
            """).format(
                sql.Identifier(ROLE)
            )
        )

        for view in all_views:

            cur.execute(
                sql.SQL("""
                    GRANT SELECT ON ai_mart.{} TO {}
                """).format(
                    sql.Identifier(view),
                    sql.Identifier(ROLE)
                )
            )

        # Do not modify permissions of other projects
        # or globally revoke privileges from PUBLIC.

        for restricted in [
            "silver",
            "gold",
            "analytics"
        ]:

            cur.execute(
                sql.SQL(
                    "REVOKE ALL ON SCHEMA {} FROM {}"
                ).format(
                    sql.Identifier(restricted),
                    sql.Identifier(ROLE)
                )
            )

        print("[PASS] Explicit view access granted.")

print("\n=== AI ROLE SECURITY VERIFICATION ===")

audit = []

with psycopg.connect(
    **db_config,
    user=ROLE,
    password=password
) as connection:

    with connection.cursor() as cur:

        cur.execute("""
            SELECT
                current_user,
                current_setting(
                    'transaction_read_only'
                ),
                current_setting(
                    'statement_timeout'
                )
        """)

        username, read_only, timeout = cur.fetchone()

        if username != ROLE or read_only != "on":
            raise RuntimeError(
                "AI session security configuration failed."
            )

        print(f"[PASS] Current user: {username}")
        print(f"[PASS] Read-only transaction: {read_only}")
        print(f"[PASS] Statement timeout: {timeout}")

        cur.execute("""
            SELECT
                rolsuper,
                rolcreatedb,
                rolcreaterole,
                rolreplication,
                rolbypassrls
            FROM pg_roles
            WHERE rolname = current_user
        """)

        if any(cur.fetchone()):
            raise RuntimeError(
                "Unexpected privileged AI role."
            )

        print("[PASS] No elevated role privileges.")

        cur.execute("""
            SELECT
                n.nspname,
                c.relname
            FROM pg_class c
            JOIN pg_namespace n
                ON n.oid = c.relnamespace
            WHERE n.nspname IN (
                'silver',
                'gold',
                'analytics'
            )
              AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
              AND has_table_privilege(
                  c.oid, 'SELECT'
              )
              AND has_schema_privilege(
                  n.oid, 'USAGE'
              )
        """)

        unexpected = cur.fetchall()

        if unexpected:
            raise RuntimeError(
                f"Unexpected accessible objects: {unexpected}"
            )

        print("[PASS] Direct warehouse access denied.")

        cur.execute("""
            SELECT c.relname
            FROM pg_class c
            JOIN pg_namespace n
                ON n.oid = c.relnamespace
            WHERE n.nspname = 'ai_mart'
              AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
              AND (
                  has_table_privilege(c.oid, 'INSERT')
                  OR has_table_privilege(c.oid, 'UPDATE')
                  OR has_table_privilege(c.oid, 'DELETE')
                  OR has_table_privilege(c.oid, 'TRUNCATE')
              )
        """)

        if cur.fetchall():
            raise RuntimeError(
                "Unexpected write privileges detected."
            )

        print("[PASS] AI mart write permissions denied.")

        for view in all_views:

            cur.execute(
                sql.SQL(
                    "SELECT * FROM ai_mart.{} LIMIT 1"
                ).format(
                    sql.Identifier(view)
                )
            )

            row = cur.fetchone()

            if row is None:
                raise RuntimeError(
                    f"Empty approved view: {view}"
                )

            columns = [
                {
                    "name": col.name,
                    "type_oid": col.type_code
                }
                for col in cur.description
            ]

            forbidden_columns = {
                "order_id",
                "customer_id",
                "customer_unique_id",
                "review_id"
            }

            if forbidden_columns.intersection(
                c["name"] for c in columns
            ):
                raise RuntimeError(
                    f"Unexpected identifiers in {view}"
                )

            audit.append({
                "view": f"ai_mart.{view}",
                "columns": columns,
                "read_test": "PASS"
            })

            print(f"[PASS] ai_mart.{view}")

        cur.execute("""
            SELECT
                total_orders,
                delivered_orders,
                delivered_gmv
            FROM ai_mart.v_executive_kpis
        """)

        executive = cur.fetchone()

        print("\n=== AI BUSINESS METRIC VERIFICATION ===")
        print(f"Total orders: {executive[0]:,}")
        print(f"Delivered orders: {executive[1]:,}")
        print(f"Delivered GMV: R$ {executive[2]:,.2f}")

metadata = {
    "executed_at": datetime.now(timezone.utc).isoformat(),
    "database_role": ROLE,
    "schema": SCHEMA,
    "approved_views": len(all_views),
    "read_only_transaction": read_only,
    "statement_timeout": timeout,
    "direct_warehouse_access": "denied",
    "ai_mart_write_access": "denied",
    "verified_views": audit,
    "execution_seconds": round(
        time.perf_counter() - start, 2
    )
}

(REPORT_DIR / "ai_security_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

print("\n=== AI SECURITY SUMMARY ===")
print(f"Approved views: {len(all_views)}")
print(f"Verified views: {len(audit)}")
print(f"Execution seconds: {metadata['execution_seconds']}")

print("\nAI DATABASE SECURITY SETUP COMPLETED SUCCESSFULLY.")

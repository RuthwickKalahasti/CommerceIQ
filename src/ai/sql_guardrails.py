from pathlib import Path
import json

import sqlglot
from sqlglot import exp

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "reports" / "ai" / "ai_schema_catalog.json"

MAX_SQL_LENGTH = 8000
MAX_ROWS = 200

APPROVED_VIEWS = {
    "ai_mart.v_category_month_state",
    "ai_mart.v_category_pareto",
    "ai_mart.v_category_performance",
    "ai_mart.v_cohort_retention",
    "ai_mart.v_customer_value_distribution",
    "ai_mart.v_daily_sales",
    "ai_mart.v_daily_state",
    "ai_mart.v_delivery_correlation",
    "ai_mart.v_delivery_review_impact",
    "ai_mart.v_executive_kpis",
    "ai_mart.v_geographic_logistics",
    "ai_mart.v_monthly_logistics",
    "ai_mart.v_monthly_sales",
    "ai_mart.v_payment_installments",
    "ai_mart.v_payment_performance",
    "ai_mart.v_reconciliation",
    "ai_mart.v_review_performance",
    "ai_mart.v_rfm_summary",
    "ai_mart.v_state_performance",
}

ALLOWED_FUNCTIONS = {
    "SUM", "AVG", "COUNT", "MIN", "MAX",
    "ROUND", "COALESCE", "NULLIF", "ABS",
    "LOWER", "UPPER", "LENGTH",
    "DATE_TRUNC", "EXTRACT",
    "CAST", "CASE", "IF"
}

ALLOWED_CAST_TYPES = {
    "INT", "BIGINT", "SMALLINT",
    "DECIMAL", "NUMERIC", "FLOAT",
    "DOUBLE", "REAL", "DATE",
    "TEXT", "VARCHAR", "BOOLEAN",
    "TIMESTAMP"
}

ALLOWED_NODE_TYPES = {
    "Select", "From", "Table", "Identifier",
    "Column", "Star", "Alias", "TableAlias",
    "Literal", "Null", "Boolean",
    "Where", "Group", "Having", "Order",
    "Ordered", "Limit", "Distinct",
    "And", "Or", "Not",
    "EQ", "NEQ", "GT", "GTE", "LT", "LTE",
    "Between", "In", "Is", "Like", "ILike",
    "Add", "Sub", "Mul", "Div", "Mod", "Neg",
    "Paren", "DataType", "DataTypeParam",
    "Var"
}


class SQLGuardrailError(ValueError):
    pass


class SQLGuardrails:

    def __init__(self):

        catalog = json.loads(
            CATALOG.read_text(encoding="utf-8")
        )

        self.views = {
            name.lower(): {
                c["column"].lower()
                for c in columns
            }
            for name, columns in catalog["views"].items()
        }

    def validate(self, sql):

        if not isinstance(sql, str):
            raise SQLGuardrailError("SQL must be text.")

        sql = sql.strip()

        if not sql:
            raise SQLGuardrailError("Empty SQL.")

        if len(sql) > MAX_SQL_LENGTH:
            raise SQLGuardrailError("SQL exceeds length limit.")

        if any(token in sql for token in [
            "--", "/*", "*/", "\x00", "$", "\\"
        ]):
            raise SQLGuardrailError(
                "Unsupported SQL syntax or comments."
            )

        try:
            statements = sqlglot.parse(
                sql,
                read="postgres"
            )
        except Exception:
            raise SQLGuardrailError(
                "SQL parsing failed."
            ) from None

        if len(statements) != 1:
            raise SQLGuardrailError(
                "Exactly one SQL statement is required."
            )

        tree = statements[0]

        if not isinstance(tree, exp.Select):
            raise SQLGuardrailError(
                "Only SELECT queries are allowed."
            )

        allowed_select_args = {
            "expressions", "from_", "from",
            "where", "group", "having",
            "order", "limit", "distinct"
        }

        for key, value in tree.args.items():
            if value and key not in allowed_select_args:
                raise SQLGuardrailError(
                    f"Unsupported SELECT clause: {key}"
                )

        tables = list(tree.find_all(exp.Table))

        if len(tables) != 1:
            raise SQLGuardrailError(
                "Exactly one approved view is required."
            )

        table = tables[0]

        if table.catalog:
            raise SQLGuardrailError(
                "Catalog-qualified tables are prohibited."
            )

        if not isinstance(table.this, exp.Identifier):
            raise SQLGuardrailError(
                "Table functions are prohibited."
            )

        if table.db != "ai_mart":
            raise SQLGuardrailError(
                "Only ai_mart views are allowed."
            )

        view = f"{table.db}.{table.name}"

        if view not in self.views:
            raise SQLGuardrailError(
                "View is not approved."
            )

        if len(list(tree.find_all(exp.Select))) != 1:
            raise SQLGuardrailError(
                "Nested SELECT queries are prohibited."
            )

        source = tree.args.get("from_") or tree.args.get("from")

        if (
            source is None
            or not isinstance(source.this, exp.Table)
            or source.this is not table
        ):
            raise SQLGuardrailError(
                "A direct approved view is required."
            )

        if view not in APPROVED_VIEWS:
            raise SQLGuardrailError(
                "View is outside the fixed allowlist."
            )

        if table.args.get("alias"):
            if table.args["alias"].args.get("columns"):
                raise SQLGuardrailError(
                    "Table column renaming is prohibited."
                )

        for node in tree.walk():

            if type(node).__name__ in {"And", "Or", "Not"}:
                pass

            elif isinstance(node, exp.Anonymous):
                raise SQLGuardrailError(
                    "Unrecognized SQL functions are prohibited."
                )

            elif isinstance(node, exp.Func):

                if isinstance(node, exp.Anonymous):
                    function = node.name.upper()
                else:
                    function = node.sql_name().upper()

                if function not in ALLOWED_FUNCTIONS:
                    raise SQLGuardrailError(
                        f"Function not allowed: {function}"
                    )

            elif type(node).__name__ not in ALLOWED_NODE_TYPES:
                raise SQLGuardrailError(
                    f"Unsupported SQL operation: "
                    f"{type(node).__name__}"
                )

            if isinstance(node, exp.DataType):

                dtype = str(node.this).split(".")[-1]

                if dtype not in ALLOWED_CAST_TYPES:
                    raise SQLGuardrailError(
                        "Unsupported cast type."
                    )

        output_names = []

        for projection in tree.expressions:

            if isinstance(projection, exp.Star):
                output_names.extend(
                    sorted(self.views[view])
                )

            elif isinstance(projection, exp.Column) and projection.is_star:
                output_names.extend(
                    sorted(self.views[view])
                )

            elif projection.alias_or_name:
                output_names.append(
                    projection.alias_or_name.lower()
                )

        if len(output_names) != len(set(output_names)):
            raise SQLGuardrailError(
                "Duplicate output column names are prohibited."
            )

        aliases = {
            alias.alias.lower()
            for alias in tree.find_all(exp.Alias)
        }

        for column in tree.find_all(exp.Column):

            if column.is_star:
                continue

            if column.db or column.catalog:
                raise SQLGuardrailError(
                    "Qualified column schema not allowed."
                )

            if column.table and column.table not in {
                table.name,
                table.alias_or_name
            }:
                raise SQLGuardrailError(
                    "Unknown table alias."
                )

            if column.name.lower() not in (
                self.views[view] | aliases
            ):
                raise SQLGuardrailError(
                    f"Unknown column: {column.name}"
                )

        limit = tree.args.get("limit")

        if limit:

            value = limit.expression

            if (
                not isinstance(value, exp.Literal)
                or not value.is_int
            ):
                raise SQLGuardrailError(
                    "LIMIT must be an integer."
                )

            requested_limit = int(value.this)

            if requested_limit < 1:
                raise SQLGuardrailError(
                    "LIMIT must be positive."
                )

            row_limit = min(
                requested_limit,
                MAX_ROWS
            )

        else:
            row_limit = MAX_ROWS

        tree = tree.limit(row_limit)

        normalized_sql = tree.sql(
            dialect="postgres"
        )

        return {
            "sql": normalized_sql,
            "view": view,
            "row_limit": row_limit
        }

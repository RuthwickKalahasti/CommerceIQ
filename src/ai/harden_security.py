from pathlib import Path
import shutil

ROOT = Path.cwd()

guard_path = ROOT / "src/ai/sql_guardrails.py"
engine_path = ROOT / "src/ai/query_engine.py"
report_dir = ROOT / "reports/ai"

guard = guard_path.read_text(encoding="utf-8-sig")
engine = engine_path.read_text(encoding="utf-8-sig")

def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError(
            "Patch anchor missing or ambiguous: "
            + old[:80]
        )
    return source.replace(old, new, 1)

approved_views = {
    "v_category_month_state",
    "v_category_pareto",
    "v_category_performance",
    "v_cohort_retention",
    "v_customer_value_distribution",
    "v_daily_sales",
    "v_daily_state",
    "v_delivery_correlation",
    "v_delivery_review_impact",
    "v_executive_kpis",
    "v_geographic_logistics",
    "v_monthly_logistics",
    "v_monthly_sales",
    "v_payment_installments",
    "v_payment_performance",
    "v_reconciliation",
    "v_review_performance",
    "v_rfm_summary",
    "v_state_performance"
}

allowlist = (
    "\nAPPROVED_VIEWS = {\n"
    + "".join(
        f'    "ai_mart.{name}",\n'
        for name in sorted(approved_views)
    )
    + "}\n"
)

guard = replace_once(
    guard,
    "MAX_ROWS = 200\n",
    "MAX_ROWS = 200\n" + allowlist
)

guard = replace_once(
    guard,
    '        for node in tree.walk():',
    '''        if len(list(tree.find_all(exp.Select))) != 1:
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

        for node in tree.walk():'''
)

guard = replace_once(
    guard,
    '        aliases = {',
    '''        output_names = []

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

        aliases = {'''
)

engine = replace_once(
    engine,
    '                    rows = cursor.fetchmany(',
    '''                    if len(columns) != len(set(columns)):
                        raise RuntimeError(
                            "Duplicate database result columns."
                        )

                    rows = cursor.fetchmany('''
)

# Validate both modified sources before writing.
compile(guard, str(guard_path), "exec")
compile(engine, str(engine_path), "exec")

backups = [
    (
        guard_path,
        report_dir / "sql_guardrails_before_final_hardening.py.txt"
    ),
    (
        engine_path,
        report_dir / "query_engine_before_final_hardening.py.txt"
    )
]

for source, backup in backups:
    if backup.exists():
        raise RuntimeError(
            f"Backup already exists: {backup.name}"
        )

for source, backup in backups:
    shutil.copy2(source, backup)

guard_path.write_text(guard, encoding="utf-8")
engine_path.write_text(engine, encoding="utf-8")

print("[PASS] Original implementations preserved.")
print("[PASS] Fixed 19-view allowlist added.")
print("[PASS] Nested SELECT rejection added.")
print("[PASS] Direct FROM validation added.")
print("[PASS] Table column renaming restricted.")
print("[PASS] Duplicate output protection added.")
print("[PASS] Database result column verification added.")
print("[PASS] Python syntax verified.")


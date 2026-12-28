import streamlit as st
from dashboard.components.database import query_data
from dashboard.components.filters import build_filter_clause
from dashboard.components.theme import page_header
from dashboard.components.metrics import (
    currency,
    number,
    percentage,
    decimal,
    metric_row,
    export_csv
)
from dashboard.components.charts import (
    line_chart,
    donut_chart,
    bar_chart,
    show_chart
)


def render(filters):

    page_header(
        "Executive Overview",
        "Historical e-commerce performance and operational intelligence"
    )

    where, params = build_filter_clause(filters)

    kpis = query_data(f"""
        SELECT
            COUNT(*) AS total_orders,
            COUNT(*) FILTER (
                WHERE is_delivered
            ) AS delivered_orders,
            COUNT(DISTINCT customer_unique_id)
                AS unique_customers,
            SUM(merchandise_value) FILTER (
                WHERE is_delivered
            ) AS delivered_gmv,
            SUM(payment_total) AS recorded_payments,
            AVG(merchandise_value) FILTER (
                WHERE is_delivered
            ) AS average_order_value,
            100.0 * COUNT(*) FILTER (
                WHERE delivery_performance = 'on_time'
            ) / NULLIF(
                COUNT(*) FILTER (
                    WHERE delivery_performance IN (
                        'on_time', 'late'
                    )
                ), 0
            ) AS on_time_pct,
            AVG(delivery_days) AS average_delivery_days,
            AVG(avg_review_score) AS average_review_score,
            COUNT(*) FILTER (
                WHERE reconciliation_status <> 'matched'
            ) AS reconciliation_exceptions
        FROM analytics.v_orders
        WHERE {where}
    """, params).iloc[0]

    if kpis["total_orders"] == 0:
        st.warning("No orders match the selected filters.")
        return

    metric_row([
        {
            "label": "Delivered GMV",
            "value": currency(kpis["delivered_gmv"]),
            "help": "Delivered merchandise value excluding freight."
        },
        {
            "label": "Total orders",
            "value": number(kpis["total_orders"])
        },
        {
            "label": "Unique customers",
            "value": number(kpis["unique_customers"])
        },
        {
            "label": "Average order value",
            "value": currency(kpis["average_order_value"])
        }
    ])

    metric_row([
        {
            "label": "Recorded payments",
            "value": currency(kpis["recorded_payments"])
        },
        {
            "label": "On-time delivery",
            "value": percentage(kpis["on_time_pct"])
        },
        {
            "label": "Average delivery",
            "value": decimal(
                kpis["average_delivery_days"], " days"
            )
        },
        {
            "label": "Average review",
            "value": decimal(
                kpis["average_review_score"], " / 5"
            )
        }
    ])

    monthly = query_data(f"""
        SELECT
            DATE_TRUNC(
                'month', purchase_date
            )::date AS month,
            COALESCE(
                SUM(merchandise_value) FILTER (
                    WHERE is_delivered
                ), 0
            ) AS delivered_gmv
        FROM analytics.v_orders
        WHERE {where}
        GROUP BY 1
        ORDER BY 1
    """, params)

    statuses = query_data(f"""
        SELECT
            order_status,
            COUNT(*) AS orders
        FROM analytics.v_orders
        WHERE {where}
        GROUP BY order_status
        ORDER BY orders DESC
    """, params)

    left, right = st.columns([2, 1])

    with left:

        fig = line_chart(
            monthly,
            "month",
            "delivered_gmv",
            "Monthly delivered merchandise value"
        )

        fig.update_yaxes(title="GMV (BRL)")
        fig.update_xaxes(title="Purchase month")

        show_chart(fig, "executive_monthly")

    with right:

        fig = donut_chart(
            statuses,
            "order_status",
            "orders",
            "Order status distribution"
        )

        completion = (
            100 * kpis["delivered_orders"]
            / kpis["total_orders"]
        )

        fig.add_annotation(
            text=f"<b>{completion:.2f}%</b><br>Delivered",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=18)
        )

        show_chart(fig, "executive_status")

    categories = query_data(f"""
        SELECT
            category,
            SUM(merchandise_value) AS delivered_gmv
        FROM analytics.v_order_items
        WHERE {where}
            AND is_delivered
        GROUP BY category
        ORDER BY delivered_gmv DESC
        LIMIT 10
    """, params)

    categories["category"] = (
        categories["category"]
        .str.replace("_", " ", regex=False)
        .str.title()
    )

    fig = bar_chart(
        categories.sort_values("delivered_gmv"),
        "delivered_gmv",
        "category",
        "Top 10 product categories",
        horizontal=True
    )

    fig.update_xaxes(title="Delivered GMV (BRL)")
    fig.update_yaxes(title="")

    show_chart(fig, "executive_categories", height=420)

    st.caption(
        "Historical dataset: boundary months may be "
        "incomplete or contain limited delivered orders. "
        "The final decline does not necessarily indicate "
        "a business downturn."
    )

    st.subheader("Operational summary")

    st.write(
        f"Delivered orders: "
        f"{number(kpis['delivered_orders'])}"
    )

    st.write(
        f"Financial reconciliation exceptions: "
        f"{number(kpis['reconciliation_exceptions'])}"
    )

    with st.expander("Monthly sales data"):

        st.dataframe(
            monthly,
            width="stretch",
            hide_index=True
        )

        export_csv(
            monthly,
            "commerceiq_monthly_sales.csv",
            "executive_export"
        )

    st.caption(
        "GMV and recorded payments are not net revenue or profit. "
        "Delivery metrics use eligible delivered orders."
    )

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

from dashboard.components.theme import page_header
from dashboard.components.metrics import (
    currency, number, percentage, metric_row
)
from dashboard.components.charts import show_chart, COLORS
from dashboard.components.analytics import (
    filtered_query, display_table
)


def render(filters):

    page_header(
        "Sales and Revenue",
        "Merchandise value, growth trends and geographic performance"
    )

    summary = filtered_query("""
        SELECT
            COUNT(*) AS orders,
            COUNT(*) FILTER (
                WHERE is_delivered
            ) AS delivered_orders,
            SUM(merchandise_value) FILTER (
                WHERE is_delivered
            ) AS gmv,
            SUM(payment_total) AS payments,
            SUM(freight_value) FILTER (
                WHERE is_delivered
            ) AS freight,
            AVG(merchandise_value) FILTER (
                WHERE is_delivered
            ) AS aov
        FROM analytics.v_orders
        WHERE __FILTER__
    """, filters).iloc[0]

    if summary["orders"] == 0:
        st.warning("No orders match the selected filters.")
        return

    metric_row([
        {"label": "Delivered GMV",
         "value": currency(summary["gmv"])},
        {"label": "Recorded payments",
         "value": currency(summary["payments"])},
        {"label": "Delivered orders",
         "value": number(summary["delivered_orders"])},
        {"label": "Average order value",
         "value": currency(summary["aov"])}
    ])

    monthly = filtered_query("""
        SELECT
            DATE_TRUNC(
                'month', purchase_date
            )::date AS month,
            COUNT(*) AS orders,
            COUNT(*) FILTER (
                WHERE is_delivered
            ) AS delivered_orders,
            COALESCE(SUM(merchandise_value) FILTER (
                WHERE is_delivered
            ), 0) AS delivered_gmv,
            COALESCE(SUM(payment_total), 0)
                AS recorded_payments,
            COALESCE(SUM(freight_value) FILTER (
                WHERE is_delivered
            ), 0) AS freight
        FROM analytics.v_orders
        WHERE __FILTER__
        GROUP BY 1
        ORDER BY 1
    """, filters)

    monthly["month"] = pd.to_datetime(monthly["month"])

    calendar = pd.date_range(
        pd.Timestamp(filters["start_date"]).replace(day=1),
        pd.Timestamp(filters["end_date"]).replace(day=1),
        freq="MS"
    )

    monthly = (
        monthly.set_index("month")
        .reindex(calendar, fill_value=0)
        .rename_axis("month")
        .reset_index()
    )

    monthly["delivered_gmv"] = (
        monthly["delivered_gmv"].astype(float)
    )

    gmv = monthly["delivered_gmv"]

    previous = gmv.shift(1).replace(0, np.nan)
    previous_year = gmv.shift(12).replace(0, np.nan)

    monthly["mom_growth_pct"] = (
        (gmv / previous - 1) * 100
    )

    monthly["yoy_growth_pct"] = (
        (gmv / previous_year - 1) * 100
    )

    monthly["rolling_3m_gmv"] = (
        gmv.rolling(3, min_periods=3).mean()
    )

    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=monthly["month"],
        y=monthly["delivered_gmv"],
        name="Delivered GMV",
        marker_color=COLORS[0]
    ))

    fig.add_trace(go.Scatter(
        x=monthly["month"],
        y=monthly["rolling_3m_gmv"],
        name="3-month rolling average",
        mode="lines",
        line=dict(color=COLORS[3], width=3)
    ))

    fig.update_layout(
        title="Monthly sales and rolling average",
        yaxis_title="BRL"
    )

    show_chart(fig, "sales_monthly", 420)

    st.caption(
        "Months without matching orders are represented "
        "as zero. Growth is undefined when the comparison "
        "period is zero or unavailable. Partial boundary "
        "months can distort growth rates."
    )

    left, right = st.columns(2)

    with left:

        fig = px.bar(
            monthly,
            x="month",
            y="mom_growth_pct",
            title="Month-over-month growth (%)"
        )

        fig.update_traces(
            marker_color=[
                "#2DD4BF" if v >= 0 else "#F87171"
                for v in monthly["mom_growth_pct"]
            ]
        )

        show_chart(fig, "sales_mom")

    with right:

        fig = px.line(
            monthly,
            x="month",
            y="yoy_growth_pct",
            markers=True,
            title="Year-over-year growth (%)"
        )

        show_chart(fig, "sales_yoy")

    states = filtered_query("""
        SELECT
            customer_state AS state,
            COUNT(*) AS orders,
            COUNT(DISTINCT customer_unique_id)
                AS customers,
            COALESCE(SUM(merchandise_value) FILTER (
                WHERE is_delivered
            ), 0) AS delivered_gmv
        FROM analytics.v_orders
        WHERE __FILTER__
        GROUP BY customer_state
        ORDER BY delivered_gmv DESC
    """, filters)

    fig = px.bar(
        states.head(15).sort_values("delivered_gmv"),
        x="delivered_gmv",
        y="state",
        orientation="h",
        title="Top customer states by delivered GMV",
        color="delivered_gmv",
        color_continuous_scale="Blues"
    )

    show_chart(fig, "sales_states", 450)

    payments = filtered_query("""
        SELECT
            p.payment_type,
            COUNT(*) AS payment_records,
            COUNT(DISTINCT p.order_id) AS orders,
            SUM(p.payment_value) AS payment_value
        FROM gold.fact_payments p
        JOIN analytics.v_orders o
            ON p.order_id = o.order_id
        WHERE __FILTER__
        GROUP BY p.payment_type
        ORDER BY payment_value DESC
    """, filters, alias="o")

    st.subheader("Payment method analysis")

    fig = px.bar(
        payments,
        x="payment_type",
        y="payment_value",
        color="payment_type",
        title="Recorded payments by payment method"
    )

    show_chart(fig, "sales_payments")

    st.caption(
        "An order may use multiple payment methods. "
        "Payment-method order counts are not additive."
    )

    with st.expander("Monthly sales and growth data"):
        display_table(monthly, "sales_monthly_export")

    with st.expander("State performance data"):
        display_table(states, "sales_state_export")

    with st.expander("Payment performance data"):
        display_table(payments, "sales_payment_export")

    st.caption(
        "GMV excludes freight and represents delivered "
        "merchandise value, not net revenue or profit."
    )

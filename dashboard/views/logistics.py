import streamlit as st
import plotly.express as px

from dashboard.components.theme import page_header
from dashboard.components.metrics import (
    number, percentage, decimal, metric_row
)
from dashboard.components.charts import show_chart
from dashboard.components.analytics import (
    filtered_query, display_table
)


def render(filters):

    page_header(
        "Logistics and Operations",
        "Delivery SLAs, customer satisfaction and financial exceptions"
    )

    summary = filtered_query("""
        SELECT
            COUNT(*) AS orders,
            COUNT(*) FILTER (
                WHERE is_delivered
            ) AS delivered,
            COUNT(*) FILTER (
                WHERE delivery_performance = 'late'
            ) AS late,
            COUNT(*) FILTER (
                WHERE delivery_performance = 'on_time'
            ) AS on_time,
            AVG(delivery_days) AS avg_delivery_days,
            COUNT(*) FILTER (
                WHERE reconciliation_status <> 'matched'
            ) AS exceptions
        FROM analytics.v_orders
        WHERE __FILTER__
    """, filters).iloc[0]

    if summary["orders"] == 0:
        st.warning("No orders match the selected filters.")
        return

    evaluated = summary["late"] + summary["on_time"]

    on_time_pct = (
        100 * summary["on_time"] / evaluated
        if evaluated else None
    )

    metric_row([
        {"label": "Delivery rate",
         "value": percentage(
             100 * summary["delivered"] / summary["orders"]
         )},
        {"label": "On-time delivery",
         "value": percentage(on_time_pct)},
        {"label": "Late deliveries",
         "value": number(summary["late"])},
        {"label": "Average delivery",
         "value": decimal(
             summary["avg_delivery_days"], " days"
         )}
    ])

    monthly = filtered_query("""
        SELECT
            DATE_TRUNC(
                'month', purchase_date
            )::date AS month,
            COUNT(*) AS evaluated_orders,
            100.0 * COUNT(*) FILTER (
                WHERE delivery_performance = 'on_time'
            ) / NULLIF(COUNT(*), 0) AS on_time_pct,
            AVG(delivery_days) AS avg_delivery_days
        FROM analytics.v_orders
        WHERE __FILTER__
          AND delivery_performance IN (
              'on_time', 'late'
          )
        GROUP BY 1
        ORDER BY 1
    """, filters)

    left, right = st.columns(2)

    with left:

        fig = px.line(
            monthly,
            x="month",
            y="on_time_pct",
            markers=True,
            title="Monthly on-time delivery rate"
        )

        fig.update_yaxes(range=[0, 105])

        show_chart(fig, "logistics_ontime")

    with right:

        fig = px.line(
            monthly,
            x="month",
            y="avg_delivery_days",
            markers=True,
            title="Monthly average delivery duration"
        )

        show_chart(fig, "logistics_duration")

    impact = filtered_query("""
        WITH grouped AS (
            SELECT
                CASE
                    WHEN delivery_delay_days <= 0 THEN 1
                    WHEN delivery_delay_days <= 3 THEN 2
                    WHEN delivery_delay_days <= 7 THEN 3
                    WHEN delivery_delay_days <= 14 THEN 4
                    ELSE 5
                END AS delay_group,
                avg_review_score,
                delivery_days
            FROM analytics.v_orders
            WHERE __FILTER__
              AND is_delivered
              AND delivery_delay_days IS NOT NULL
        )
        SELECT
            delay_group,
            COUNT(*) AS delivered_orders,
            COUNT(avg_review_score) AS reviewed_orders,
            AVG(avg_review_score) AS average_review_score,
            AVG(delivery_days) AS average_delivery_days,
            100.0 * COUNT(*) FILTER (
                WHERE avg_review_score <= 2
            ) / NULLIF(
                COUNT(avg_review_score), 0
            ) AS low_rating_pct
        FROM grouped
        GROUP BY delay_group
        ORDER BY delay_group
    """, filters)

    impact["delay_label"] = impact["delay_group"].map({
        1: "On time or early",
        2: "1-3 days late",
        3: "4-7 days late",
        4: "8-14 days late",
        5: "15+ days late"
    })

    st.subheader("Delivery delays and customer satisfaction")

    left, right = st.columns(2)

    with left:

        fig = px.bar(
            impact,
            x="delay_label",
            y="average_review_score",
            title="Average review by delivery delay"
        )

        fig.update_yaxes(range=[0, 5])

        show_chart(fig, "logistics_review")

    with right:

        fig = px.bar(
            impact,
            x="delay_label",
            y="low_rating_pct",
            title="Low-rating order percentage"
        )

        fig.update_yaxes(range=[0, 100])

        show_chart(fig, "logistics_low_rating")

    correlation = filtered_query("""
        SELECT
            COUNT(*) AS paired_observations,
            CORR(
                delivery_days::double precision,
                avg_review_score::double precision
            ) AS duration_correlation,
            CORR(
                delivery_delay_days::double precision,
                avg_review_score::double precision
            ) AS delay_correlation
        FROM analytics.v_orders
        WHERE __FILTER__
          AND is_delivered
          AND delivery_days IS NOT NULL
          AND delivery_delay_days IS NOT NULL
          AND avg_review_score IS NOT NULL
    """, filters).iloc[0]

    metric_row([
        {"label": "Paired observations",
         "value": number(
             correlation["paired_observations"]
         )},
        {"label": "Duration vs review correlation",
         "value": decimal(
             correlation["duration_correlation"]
         )},
        {"label": "Delay vs review correlation",
         "value": decimal(
             correlation["delay_correlation"]
         )}
    ])

    st.caption(
        "Pearson correlation measures association, "
        "not causation. Low rating means an average "
        "order review score of two or less."
    )

    states = filtered_query("""
        SELECT
            customer_state AS state,
            COUNT(*) AS evaluated_orders,
            AVG(delivery_days) AS avg_delivery_days,
            100.0 * COUNT(*) FILTER (
                WHERE delivery_performance = 'on_time'
            ) / NULLIF(COUNT(*), 0) AS on_time_pct
        FROM analytics.v_orders
        WHERE __FILTER__
          AND delivery_performance IN (
              'on_time', 'late'
          )
        GROUP BY customer_state
        ORDER BY avg_delivery_days DESC
    """, filters)

    fig = px.bar(
        states,
        x="state",
        y="avg_delivery_days",
        color="on_time_pct",
        title="Delivery duration by customer state",
        hover_data=["evaluated_orders"],
        color_continuous_scale="Teal"
    )

    show_chart(fig, "logistics_states", 420)

    reconciliation = filtered_query("""
        SELECT
            reconciliation_status,
            COUNT(*) AS orders,
            SUM(item_total) AS item_total,
            SUM(payment_total) AS recorded_payments,
            SUM(payment_difference) AS payment_difference
        FROM analytics.v_orders
        WHERE __FILTER__
        GROUP BY reconciliation_status
        ORDER BY orders DESC
    """, filters)

    st.subheader("Financial reconciliation")

    st.metric(
        "Reconciliation exceptions",
        number(summary["exceptions"])
    )

    display_table(
        reconciliation, "reconciliation_export"
    )

    st.caption(
        "Exceptions include missing items, missing "
        "payments and mismatched amounts. They are "
        "data-quality findings, not confirmed fraud "
        "or financial loss."
    )

    with st.expander("Monthly delivery data"):
        display_table(monthly, "delivery_monthly_export")

    with st.expander("Delivery review impact data"):
        display_table(impact, "delivery_review_export")

    with st.expander("Geographic delivery data"):
        display_table(states, "delivery_state_export")

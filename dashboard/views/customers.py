import streamlit as st
import pandas as pd
import plotly.express as px

from dashboard.components.database import query_data
from dashboard.components.theme import page_header
from dashboard.components.metrics import (
    currency, number, percentage, metric_row
)
from dashboard.components.charts import show_chart
from dashboard.components.analytics import (
    filtered_query, display_table, historical_notice
)


def render(filters):

    page_header(
        "Customer Intelligence",
        "Customer behavior, value segmentation and retention"
    )

    customers = filtered_query("""
        SELECT
            customer_unique_id,
            COUNT(*) AS frequency,
            SUM(merchandise_value) AS monetary_value,
            MAX(purchase_date) AS last_purchase
        FROM analytics.v_orders
        WHERE __FILTER__
          AND is_delivered
        GROUP BY customer_unique_id
    """, filters)

    if customers.empty:
        st.warning(
            "No delivered customers match these filters."
        )
    else:

        total = len(customers)

        repeat = int(
            (customers["frequency"] > 1).sum()
        )

        monetary = customers["monetary_value"].sum()

        metric_row([
            {"label": "Delivered customers",
             "value": number(total)},
            {"label": "Repeat customers",
             "value": number(repeat)},
            {"label": "Repeat customer rate",
             "value": percentage(100 * repeat / total)},
            {"label": "Average customer value",
             "value": currency(monetary / total)}
        ])

        st.caption(
            "Repeat customer rate is measured within "
            "the selected purchase-date window."
        )

        frequency = (
            customers.assign(
                purchase_frequency=customers[
                    "frequency"
                ].clip(upper=5).astype(str)
            )
            .groupby("purchase_frequency")
            .size()
            .reset_index(name="customers")
        )

        frequency["purchase_frequency"] = (
            frequency["purchase_frequency"]
            .replace({"5": "5+"})
        )

        fig = px.bar(
            frequency,
            x="purchase_frequency",
            y="customers",
            title="Customer purchase frequency",
            log_y=True
        )

        show_chart(fig, "customer_frequency")

        st.caption(
            "Logarithmic scale is used because "
            "one-time buyers dominate the dataset."
        )

        ranked = customers.sort_values(
            "monetary_value",
            ascending=False
        ).reset_index(drop=True)

        ranked["customer_share_pct"] = (
            (ranked.index + 1) / total * 100
        )

        if monetary > 0:

            ranked["cumulative_value_pct"] = (
                ranked["monetary_value"].cumsum()
                / monetary * 100
            )

            fig = px.line(
                ranked,
                x="customer_share_pct",
                y="cumulative_value_pct",
                title="Filtered customer value concentration"
            )

            show_chart(fig, "customer_concentration")

        with st.expander("Purchase frequency data"):
            display_table(
                frequency, "customer_frequency_export"
            )

    st.divider()
    st.subheader("Historical customer segmentation")

    historical_notice()

    rfm = query_data("""
        SELECT *
        FROM analytics.v_rfm_summary
        ORDER BY total_monetary_value DESC
    """)

    left, right = st.columns(2)

    with left:

        fig = px.bar(
            rfm.sort_values("customer_count"),
            x="customer_count",
            y="customer_segment",
            orientation="h",
            title="Customers by RFM segment"
        )

        show_chart(fig, "customer_rfm_count", 440)

    with right:

        fig = px.bar(
            rfm.sort_values("total_monetary_value"),
            x="total_monetary_value",
            y="customer_segment",
            orientation="h",
            title="Historical GMV by RFM segment",
            color="monetary_share_pct",
            color_continuous_scale="Teal"
        )

        show_chart(fig, "customer_rfm_value", 440)

    st.subheader("Customer cohort retention")

    cohort = query_data("""
        SELECT *
        FROM analytics.v_cohort_retention
    """)

    # Resolve the actual retention column names.

    cohort_column = next(
        (c for c in [
            "cohort_month",
            "cohort_date",
            "cohort"
        ] if c in cohort.columns),
        None
    )

    retention_column = next(
        (c for c in [
            "retention_pct",
            "retention_rate_pct",
            "retention_rate"
        ] if c in cohort.columns),
        None
    )

    if cohort_column and retention_column:

        cohort[cohort_column] = pd.to_datetime(
            cohort[cohort_column]
        ).dt.strftime("%Y-%m")

        matrix = cohort.pivot_table(
            index=cohort_column,
            columns="month_number",
            values=retention_column,
            aggfunc="first"
        ).sort_index()

        fig = px.imshow(
            matrix,
            aspect="auto",
            color_continuous_scale="Blues",
            labels=dict(
                x="Months since first purchase",
                y="Acquisition cohort",
                color="Retention"
            ),
            title="Monthly cohort retention heatmap"
        )

        show_chart(fig, "customer_cohort", 620)

        st.caption(
            "Blank cells indicate unavailable cohort "
            "periods. Month zero is the acquisition month."
        )

    else:

        st.warning(
            "Cohort heatmap requires column mapping. "
            "The underlying cohort data is available below."
        )

    deciles = query_data("""
        SELECT *
        FROM analytics.v_customer_value_distribution
        ORDER BY value_decile
    """)

    fig = px.bar(
        deciles,
        x="value_decile",
        y="value_share_pct",
        title="GMV contribution by customer decile",
        text_auto=".2f"
    )

    show_chart(fig, "customer_deciles")

    st.caption(
        "Decile 1 contains the highest-spending customers."
    )

    with st.expander("RFM segment data"):
        display_table(rfm, "rfm_export")

    with st.expander("Cohort retention data"):
        display_table(cohort, "cohort_export")

    with st.expander("Customer decile data"):
        display_table(deciles, "decile_export")

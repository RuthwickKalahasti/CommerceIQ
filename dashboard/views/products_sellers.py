import streamlit as st
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

from plotly.subplots import make_subplots

from dashboard.components.theme import page_header
from dashboard.components.metrics import (
    currency, number, percentage, metric_row
)
from dashboard.components.charts import show_chart
from dashboard.components.analytics import (
    filtered_query, display_table, readable_names
)


def render(filters):

    page_header(
        "Product and Seller Analytics",
        "Category performance, Pareto analysis and seller concentration"
    )

    categories = filtered_query("""
        SELECT
            category,
            COUNT(*) AS items,
            COUNT(DISTINCT order_id) AS orders,
            COUNT(DISTINCT product_id) AS products,
            SUM(merchandise_value) AS delivered_gmv
        FROM analytics.v_order_items
        WHERE __FILTER__
          AND is_delivered
        GROUP BY category
        ORDER BY delivered_gmv DESC, category
    """, filters)

    if categories.empty:
        st.warning("No delivered items match these filters.")
        return

    categories["category_label"] = readable_names(
        categories["category"]
    )

    total = categories["delivered_gmv"].sum()

    if total > 0:

        categories["gmv_share_pct"] = (
            categories["delivered_gmv"] / total * 100
        )

        categories["cumulative_share_pct"] = (
            categories["gmv_share_pct"].cumsum()
        )

        previous_share = (
            categories["cumulative_share_pct"]
            - categories["gmv_share_pct"]
        )

        categories["abc_class"] = np.select(
            [
                previous_share < 80,
                previous_share < 95
            ],
            [
                "A - Core",
                "B - Supporting"
            ],
            default="C - Long Tail"
        )

    else:

        categories["gmv_share_pct"] = 0.0
        categories["cumulative_share_pct"] = 0.0
        categories["abc_class"] = "Unclassified"

    sellers = filtered_query("""
        SELECT
            seller_id,
            COUNT(*) AS items,
            COUNT(DISTINCT order_id) AS orders,
            SUM(merchandise_value) AS delivered_gmv,
            SUM(freight_value) AS freight
        FROM analytics.v_order_items
        WHERE __FILTER__
          AND is_delivered
        GROUP BY seller_id
        ORDER BY delivered_gmv DESC, seller_id
    """, filters)

    seller_share = (
        100 * sellers.head(10)["delivered_gmv"].sum()
        / total if total > 0 else None
    )

    metric_row([
        {"label": "Delivered GMV",
         "value": currency(total)},
        {"label": "Active categories",
         "value": number(len(categories))},
        {"label": "Active sellers",
         "value": number(len(sellers))},
        {"label": "Top 10 seller share",
         "value": percentage(seller_share)}
    ])

    fig = make_subplots(
        specs=[[{"secondary_y": True}]]
    )

    fig.add_trace(
        go.Bar(
            x=categories["category_label"],
            y=categories["delivered_gmv"],
            name="GMV",
            marker_color="#38BDF8"
        ),
        secondary_y=False
    )

    fig.add_trace(
        go.Scatter(
            x=categories["category_label"],
            y=categories["cumulative_share_pct"],
            name="Cumulative share",
            mode="lines",
            line=dict(color="#FBBF24", width=3)
        ),
        secondary_y=True
    )

    fig.update_layout(
        title="Category Pareto analysis"
    )

    fig.update_xaxes(
        tickangle=-65,
        nticks=20
    )

    fig.update_yaxes(
        title_text="GMV (BRL)",
        secondary_y=False
    )

    fig.update_yaxes(
        title_text="Cumulative share (%)",
        range=[0, 105],
        secondary_y=True
    )

    show_chart(fig, "product_pareto", 500)

    abc = (
        categories.groupby("abc_class")
        .agg(
            categories=("category", "count"),
            delivered_gmv=("delivered_gmv", "sum")
        )
        .reset_index()
    )

    fig = px.bar(
        abc,
        x="abc_class",
        y="delivered_gmv",
        color="abc_class",
        title="ABC category classification"
    )

    show_chart(fig, "product_abc")

    st.caption(
        "Class A covers categories through the 80% "
        "cumulative GMV threshold; B through 95%; "
        "C represents the remaining categories."
    )

    st.subheader("Category and product drilldown")

    selected = st.selectbox(
        "Select product category",
        options=categories["category"].tolist(),
        format_func=lambda x: str(x).replace(
            "_", " "
        ).title(),
        key="product_category"
    )

    from dashboard.components.filters import (
        build_filter_clause
    )
    from dashboard.components.database import query_data

    where, params = build_filter_clause(filters)
    params["category"] = selected

    products = query_data(f"""
        SELECT
            product_id,
            COUNT(*) AS items,
            COUNT(DISTINCT order_id) AS orders,
            SUM(merchandise_value) AS delivered_gmv,
            AVG(merchandise_value) AS average_item_price
        FROM analytics.v_order_items
        WHERE {where}
          AND is_delivered
          AND category = :category
        GROUP BY product_id
        ORDER BY delivered_gmv DESC
        LIMIT 100
    """, params)

    display_table(products, "product_drilldown_export")

    st.subheader("Seller performance")

    top_sellers = sellers.head(15).copy()

    top_sellers["seller_label"] = (
        top_sellers["seller_id"].str[:12] + "..."
    )

    fig = px.bar(
        top_sellers.sort_values("delivered_gmv"),
        x="delivered_gmv",
        y="seller_label",
        orientation="h",
        hover_data=["seller_id", "orders", "items"],
        title="Top 15 sellers by delivered GMV"
    )

    show_chart(fig, "seller_rankings", 480)

    with st.expander("Category and ABC data"):
        display_table(categories, "category_export")

    with st.expander("Seller performance data"):
        display_table(sellers, "seller_export")

    st.caption(
        "Seller and category order counts are not "
        "additive because orders may contain items "
        "from multiple sellers and categories."
    )

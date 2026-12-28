import streamlit as st
from sqlalchemy import bindparam
from dashboard.components.database import query_data


def render_filters():

    bounds = query_data("""
        SELECT
            MIN(purchase_date) AS min_date,
            MAX(purchase_date) AS max_date
        FROM analytics.v_orders
    """)

    states = query_data("""
        SELECT DISTINCT customer_state
        FROM analytics.v_orders
        WHERE customer_state IS NOT NULL
        ORDER BY customer_state
    """)

    statuses = query_data("""
        SELECT DISTINCT order_status
        FROM analytics.v_orders
        ORDER BY order_status
    """)

    min_date = bounds.iloc[0]["min_date"]
    max_date = bounds.iloc[0]["max_date"]

    st.sidebar.divider()
    st.sidebar.subheader("Global filters")

    dates = st.sidebar.date_input(
        "Purchase date range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
        key="global_dates"
    )

    selected_states = st.sidebar.multiselect(
        "Customer state",
        options=states["customer_state"].tolist(),
        key="global_states"
    )

    selected_statuses = st.sidebar.multiselect(
        "Order status",
        options=statuses["order_status"].tolist(),
        key="global_statuses"
    )

    if not isinstance(dates, (tuple, list)) or len(dates) != 2:
        st.info("Select both start and end dates.")
        st.stop()

    return {
        "start_date": dates[0],
        "end_date": dates[1],
        "states": selected_states,
        "statuses": selected_statuses
    }


def build_filter_clause(filters, alias=""):

    prefix = f"{alias}." if alias else ""

    conditions = [
        f"{prefix}purchase_date >= :start_date",
        f"{prefix}purchase_date <= :end_date"
    ]

    params = {
        "start_date": filters["start_date"],
        "end_date": filters["end_date"]
    }

    if filters["states"]:

        placeholders = []

        for index, state in enumerate(filters["states"]):
            key = f"state_{index}"
            placeholders.append(f":{key}")
            params[key] = state

        conditions.append(
            f"{prefix}customer_state IN "
            f"({', '.join(placeholders)})"
        )

    if filters["statuses"]:

        placeholders = []

        for index, status in enumerate(filters["statuses"]):
            key = f"status_{index}"
            placeholders.append(f":{key}")
            params[key] = status

        conditions.append(
            f"{prefix}order_status IN "
            f"({', '.join(placeholders)})"
        )

    return " AND ".join(conditions), params

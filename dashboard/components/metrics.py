import pandas as pd
import streamlit as st


def currency(value):

    if value is None or pd.isna(value):
        return "N/A"

    value = float(value)

    if abs(value) >= 1_000_000:
        return f"R$ {value / 1_000_000:,.2f}M"

    if abs(value) >= 1000:
        return f"R$ {value / 1000:,.2f}K"

    return f"R$ {value:,.2f}"


def number(value):

    if value is None or pd.isna(value):
        return "N/A"

    return f"{int(value):,}"


def percentage(value):

    if value is None or pd.isna(value):
        return "N/A"

    return f"{float(value):.2f}%"


def decimal(value, suffix=""):

    if value is None or pd.isna(value):
        return "N/A"

    return f"{float(value):.2f}{suffix}"


def metric_row(metrics):

    columns = st.columns(len(metrics))

    for column, metric in zip(columns, metrics):

        with column:
            st.metric(
                label=metric["label"],
                value=metric["value"],
                help=metric.get("help")
            )


def export_csv(dataframe, filename, key):

    st.download_button(
        label="Download CSV",
        data=dataframe.to_csv(index=False).encode("utf-8"),
        file_name=filename,
        mime="text/csv",
        key=key
    )

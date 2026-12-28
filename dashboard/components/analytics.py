import streamlit as st
import pandas as pd
from dashboard.components.database import query_data
from dashboard.components.filters import build_filter_clause
from dashboard.components.metrics import export_csv


def filtered_query(template, filters, alias=""):

    where, params = build_filter_clause(filters, alias)

    return query_data(
        template.replace("__FILTER__", where),
        params
    )


def display_table(data, key):

    display = data.copy()

    display.columns = [
        column.replace("_", " ").title()
        for column in display.columns
    ]

    st.dataframe(
        display,
        width="stretch",
        hide_index=True
    )

    export_csv(data, f"commerceiq_{key}.csv", key)


def readable_names(series):

    return (
        series.astype(str)
        .str.replace("_", " ", regex=False)
        .str.title()
    )


def safe_ratio(numerator, denominator):

    return (
        numerator / denominator
        if denominator else None
    )


def historical_notice():

    st.info(
        "Historical benchmark: this section uses the "
        "complete dataset and is independent of sidebar "
        "filters. Filtered analysis is labelled separately."
    )

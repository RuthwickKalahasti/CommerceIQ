import plotly.express as px
import streamlit as st

COLORS = [
    "#38BDF8",
    "#2DD4BF",
    "#818CF8",
    "#FBBF24",
    "#F472B6",
    "#A78BFA",
    "#94A3B8",
    "#64748B"
]


def style_chart(fig, height=360):

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#E2E8F0"),
        height=height,
        margin=dict(l=20, r=20, t=65, b=35),
        title=dict(
            x=0.02,
            font=dict(size=16)
        ),
        legend=dict(
            orientation="h",
            y=-0.15,
            x=0.5,
            xanchor="center",
            yanchor="top"
        ),
        hoverlabel=dict(
            bgcolor="#172033",
            font_color="#F8FAFC"
        )
    )

    fig.update_xaxes(
        gridcolor="#26354D", automargin=True
    )
    fig.update_yaxes(
        gridcolor="#26354D", automargin=True
    )

    if any(trace.type == "pie" for trace in fig.data):

        fig.update_traces(
            textinfo="none",
            hovertemplate=(
                "%{label}<br>"
                "Value: %{value:,.2f}<br>"
                "Share: %{percent}<extra></extra>"
            )
        )

        fig.update_layout(
            showlegend=False,
            margin=dict(l=15, r=15, t=65, b=20)
        )

    return fig


def show_chart(fig, key, height=360):

    st.plotly_chart(
        style_chart(fig, height),
        width="stretch",
        key=key,
        config={
            "displaylogo": False,
            "scrollZoom": False
        }
    )


def line_chart(data, x, y, title):

    return px.line(
        data,
        x=x,
        y=y,
        title=title,
        markers=True,
        color_discrete_sequence=COLORS
    )


def bar_chart(data, x, y, title, horizontal=False):

    return px.bar(
        data,
        x=x,
        y=y,
        title=title,
        orientation="h" if horizontal else "v",
        color_discrete_sequence=COLORS
    )


def donut_chart(data, names, values, title):

    return px.pie(
        data,
        names=names,
        values=values,
        title=title,
        hole=0.72,
        color_discrete_sequence=COLORS
    )

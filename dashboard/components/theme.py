import streamlit as st


def apply_theme():

    st.markdown("""
        <style>

        .block-container {
            padding-top: 2rem;
            padding-bottom: 2rem;
            padding-left: 1.8rem;
            padding-right: 1.8rem;
            max-width: 1600px;
        }

        [data-testid="stSidebarNav"] {
            display: none !important;
        }

        [data-testid="stMetric"] {
            background: #172033;
            border: 1px solid #26354D;
            border-radius: 10px;
            padding: 14px;
            min-height: 95px;
        }

        [data-testid="stMetricLabel"] {
            color: #94A3B8;
        }

        [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] div {
            font-size: clamp(18px, 1.5vw, 28px) !important;
            font-weight: 650;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
        }

        [data-testid="stSidebar"] {
            border-right: 1px solid #26354D;
        }

        [data-testid="stAppDeployButton"] {
            display: none !important;
        }

        h1, h2, h3 {
            letter-spacing: -0.025em;
        }

        </style>
    """, unsafe_allow_html=True)


def page_header(title, description):

    st.title(title)
    st.caption(description)
    st.divider()

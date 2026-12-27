"""Dark theme CSS injection for the Streamlit UI."""

from __future__ import annotations

import streamlit as st

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap');

/* Global font override */
html, body, [class*="css"], .stMarkdown, .stText,
div[data-testid="stAppViewContainer"] {
    font-family: 'Inter', sans-serif !important;
}

/* ---- Cards (st.container with border) ---- */
div[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: #191A1B !important;
    border: 1px solid #2A2B2D !important;
    border-radius: 8px !important;
}

/* ---- Kanban column backgrounds ---- */
div[data-testid="stColumn"] > div[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: #0F1011 !important;
}

/* ---- Metrics ---- */
div[data-testid="stMetric"] {
    background-color: #191A1B;
    border: 1px solid #2A2B2D;
    border-radius: 8px;
    padding: 12px;
}

/* ---- Primary button ---- */
button[kind="primary"], button[data-testid="stBaseButton-primary"] {
    background-color: #5E6AD2 !important;
    border-color: #5E6AD2 !important;
    border-radius: 6px !important;
}
button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover {
    background-color: #4F5ABF !important;
    border-color: #4F5ABF !important;
}

/* ---- Secondary buttons ---- */
button[kind="secondary"], button[data-testid="stBaseButton-secondary"] {
    border: 1px solid #2A2B2D !important;
    border-radius: 6px !important;
    color: #C1C2C5 !important;
}
button[kind="secondary"]:hover, button[data-testid="stBaseButton-secondary"]:hover {
    border-color: #5E6AD2 !important;
    color: #5E6AD2 !important;
}

/* ---- Tabs ---- */
button[data-baseweb="tab"] {
    color: #6B6E73 !important;
    font-family: 'Inter', sans-serif !important;
}
button[data-baseweb="tab"][aria-selected="true"] {
    color: #C1C2C5 !important;
}
div[data-baseweb="tab-highlight"] {
    background-color: #5E6AD2 !important;
}

/* ---- Expander ---- */
details {
    border: 1px solid #2A2B2D !important;
    border-radius: 8px !important;
}
details summary {
    color: #C1C2C5 !important;
}

/* ---- Text inputs / selects ---- */
div[data-baseweb="input"], div[data-baseweb="select"] {
    border-radius: 6px !important;
}
input[data-testid="stTextInput"] {
    font-family: 'Inter', sans-serif !important;
}

/* ---- Dataframe ---- */
div[data-testid="stDataFrame"] {
    border: 1px solid #2A2B2D;
    border-radius: 8px;
    overflow: hidden;
}

/* ---- Dividers ---- */
hr {
    border-color: #2A2B2D !important;
}

/* ---- Links ---- */
a {
    color: #5E6AD2 !important;
}

/* ---- Scrollbar ---- */
::-webkit-scrollbar {
    width: 6px;
    height: 6px;
}
::-webkit-scrollbar-track {
    background: #0F1011;
}
::-webkit-scrollbar-thumb {
    background: #3A3B3D;
    border-radius: 3px;
}

/* ---- Sidebar ---- */
section[data-testid="stSidebar"] {
    background-color: #0F1011 !important;
    border-right: 1px solid #2A2B2D !important;
}

/* ---- Alert / status boxes ---- */
div[data-testid="stAlert"] {
    border-radius: 8px !important;
}

/* ---- Hide Streamlit branding ---- */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
</style>
"""


def inject_theme() -> None:
    """Inject custom dark-theme CSS. Call at the top of every page function."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

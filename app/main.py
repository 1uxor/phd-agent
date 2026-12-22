"""Streamlit entry point. Run: PYTHONPATH=. python -m uv run streamlit run app/main.py"""

import streamlit as st

st.set_page_config(
    page_title="PhD Agent",
    page_icon=":mortar_board:",
    layout="wide",
    initial_sidebar_state="expanded",
)

from app.pages.agent_logs import agent_logs_page
from app.pages.dashboard import dashboard_page
from app.pages.offer_detail import offer_detail_page
from app.pages.tracker import tracker_page

page = st.navigation([
    st.Page(dashboard_page, title="Dashboard", icon=":material/dashboard:", default=True),
    st.Page(offer_detail_page, title="Offer Detail", icon=":material/description:"),
    st.Page(tracker_page, title="Tracker", icon=":material/track_changes:"),
    st.Page(agent_logs_page, title="Agent Logs", icon=":material/terminal:"),
])
page.run()

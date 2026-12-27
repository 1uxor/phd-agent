"""Streamlit entry point. Run: PYTHONPATH=. python -m uv run streamlit run app/main.py"""

import streamlit as st

st.set_page_config(
    page_title="PhD Agent",
    page_icon=":mortar_board:",
    layout="wide",
    initial_sidebar_state="expanded",
)

from app.theme import inject_theme

inject_theme()

from app.pages.agent_logs import agent_logs_page
from app.pages.dashboard import dashboard_page
from app.pages.offer_detail import offer_detail_page
from app.pages.tracker import tracker_page

pg_dashboard = st.Page(dashboard_page, title="Dashboard", icon=":material/dashboard:", default=True, url_path="dashboard")
pg_offer_detail = st.Page(offer_detail_page, title="Offer Detail", icon=":material/description:", url_path="offer_detail")
pg_tracker = st.Page(tracker_page, title="Tracker", icon=":material/track_changes:", url_path="tracker")
pg_agent_logs = st.Page(agent_logs_page, title="Agent Logs", icon=":material/terminal:", url_path="agent_logs")

# Store page objects so other pages can use st.switch_page(page_obj)
st.session_state["pages"] = {
    "dashboard": pg_dashboard,
    "offer_detail": pg_offer_detail,
    "tracker": pg_tracker,
    "agent_logs": pg_agent_logs,
}

page = st.navigation([pg_dashboard, pg_offer_detail, pg_tracker, pg_agent_logs])
page.run()

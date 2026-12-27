"""Agent logs viewer page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.helpers import get_recent_logs
from app.theme import inject_theme


def agent_logs_page() -> None:
    inject_theme()
    st.markdown(
        '<h2 style="color:#C1C2C5;font-weight:600;margin-bottom:0">Agent Logs</h2>',
        unsafe_allow_html=True,
    )

    logs = get_recent_logs(limit=500)

    if not logs:
        st.info("No agent logs yet. Logs are recorded when pipeline nodes execute.")
        return

    # Build dataframe
    rows = []
    for log in logs:
        rows.append({
            "Time": log.created_at.strftime("%Y-%m-%d %H:%M:%S") if log.created_at else "",
            "Run ID": log.run_id[:8] if log.run_id else "",
            "Node": log.node,
            "Offer ID": log.offer_id or "",
            "Status": log.status,
            "Message": (log.message or "")[:200],
            "Duration (s)": f"{log.duration_s:.1f}" if log.duration_s else "",
            "Tokens": log.tokens_used or "",
        })

    df = pd.DataFrame(rows)

    # Filters
    col1, col2, col3 = st.columns(3)
    with col1:
        nodes = sorted(df["Node"].unique())
        selected_nodes = st.multiselect("Filter by Node", nodes)
    with col2:
        statuses = sorted(df["Status"].unique())
        selected_statuses = st.multiselect("Filter by Status", statuses)
    with col3:
        run_ids = sorted(df["Run ID"].unique())
        selected_runs = st.multiselect("Filter by Run ID", run_ids)

    if selected_nodes:
        df = df[df["Node"].isin(selected_nodes)]
    if selected_statuses:
        df = df[df["Status"].isin(selected_statuses)]
    if selected_runs:
        df = df[df["Run ID"].isin(selected_runs)]

    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption(f"Showing {len(df)} log entries")

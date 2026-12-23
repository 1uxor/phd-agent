"""Kanban dashboard showing offers grouped by pipeline status."""

from __future__ import annotations

import streamlit as st

from app.helpers import (
    COLLAPSED_COLUMNS,
    STATUS_COLORS,
    STATUS_COLUMNS,
    get_offers_grouped,
)
from core.models import Offer

MAX_CARDS = 30


def _render_card(offer: Offer) -> None:
    """Render a single offer card inside a container."""
    with st.container(border=True):
        title = offer.these_titre_anglais or offer.these_titre or f"Offer #{offer.id}"
        if len(title) > 80:
            title = title[:77] + "..."
        st.markdown(f"**{title}**")

        parts = []
        if offer.match_score is not None:
            parts.append(f"Score: **{offer.match_score:.0f}**")
        if offer.etablissement_ville:
            parts.append(offer.etablissement_ville)
        if offer.date_limite_candidature:
            parts.append(f"Deadline: {offer.date_limite_candidature}")
        if parts:
            st.caption(" | ".join(parts))

        if st.button("View", key=f"view_{offer.id}", use_container_width=True):
            st.session_state["selected_offer_id"] = offer.id
            st.switch_page(st.session_state["pages"]["offer_detail"])


def dashboard_page() -> None:
    st.title("PhD Agent Dashboard")

    # --- Run pipeline button ---
    col_btn1, col_btn2, _ = st.columns([1, 1, 3])
    with col_btn1:
        if st.button("Run Refresh Pipeline", type="primary", use_container_width=True):
            st.session_state["_run_refresh"] = True
    with col_btn2:
        if st.button("Run Match Only", use_container_width=True):
            st.session_state["_run_match"] = True

    if st.session_state.pop("_run_refresh", False):
        with st.spinner("Running Scout → Filter → Matcher ..."):
            from agent.runner import run_refresh

            result = run_refresh()
        s = result.get("scout_stats", {})
        f = result.get("filter_stats", {})
        m = result.get("match_stats", {})
        st.success(
            f"Done! Scout: {s.get('new', 0)} new | "
            f"Filter: {f.get('eligible', 0)} eligible | "
            f"Matcher: {m.get('matched', 0)} matched"
        )
        st.rerun()

    if st.session_state.pop("_run_match", False):
        with st.spinner("Running Matcher ..."):
            from dotenv import load_dotenv

            load_dotenv()
            from core.db import get_session, init_db
            from core.matching import match_offers

            init_db()
            with get_session() as session:
                match_offers(session)
        st.success("Matcher complete!")
        st.rerun()

    grouped = get_offers_grouped()

    # Count summary
    total = sum(len(v) for v in grouped.values())
    cols_summary = st.columns(len(STATUS_COLUMNS) + 1)
    cols_summary[0].metric("Total", total)
    for i, (col_name, _) in enumerate(STATUS_COLUMNS.items()):
        count = len(grouped.get(col_name, []))
        cols_summary[i + 1].metric(col_name, count)

    st.divider()

    # Main Kanban columns
    cols = st.columns(len(STATUS_COLUMNS))
    for col_ui, (col_name, _) in zip(cols, STATUS_COLUMNS.items()):
        with col_ui:
            color = STATUS_COLORS.get(col_name, "#666")
            st.markdown(
                f'<h4 style="color:{color}">{col_name} '
                f'({len(grouped.get(col_name, []))})</h4>',
                unsafe_allow_html=True,
            )
            offers = grouped.get(col_name, [])
            for offer in offers[:MAX_CARDS]:
                _render_card(offer)
            if len(offers) > MAX_CARDS:
                st.caption(f"... and {len(offers) - MAX_CARDS} more")

    # Collapsed section for filtered out / low match
    for col_name in COLLAPSED_COLUMNS:
        offers = grouped.get(col_name, [])
        if offers:
            with st.expander(f"{col_name} ({len(offers)})"):
                for offer in offers[:MAX_CARDS]:
                    _render_card(offer)
                if len(offers) > MAX_CARDS:
                    st.caption(f"... and {len(offers) - MAX_CARDS} more")

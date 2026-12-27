"""Kanban dashboard showing offers grouped by pipeline status."""

from __future__ import annotations

import streamlit as st

from app.helpers import (
    COLLAPSED_COLUMNS,
    STATUS_COLORS,
    STATUS_COLUMNS,
    filter_offers_for_display,
    get_offers_grouped,
)
from app.theme import inject_theme
from core.models import Offer

MAX_CARDS = 30

_PROGRESS_STEPS = ["new", "eligible", "matched", "to_approve", "approved", "submitted"]


def _progress_bar(status: str) -> str:
    """Return HTML for a thin progress bar based on the offer's current status."""
    if status in _PROGRESS_STEPS:
        filled = _PROGRESS_STEPS.index(status) + 1
    else:
        filled = 0
    total = len(_PROGRESS_STEPS)
    segments = []
    for i in range(total):
        color = "#5E6AD2" if i < filled else "#2A2B2D"
        segments.append(f'<div style="flex:1;height:3px;background:{color};border-radius:1px"></div>')
    return (
        f'<div style="display:flex;gap:2px;margin:4px 0 2px 0">'
        + "".join(segments)
        + '</div>'
    )


def _score_indicator(score: float | None) -> str:
    """Return color-coded score HTML."""
    if score is None:
        return '<span style="color:#4A4B4D">--</span>'
    if score >= 80:
        color = "#3BA676"
    elif score >= 60:
        color = "#D4A338"
    elif score >= 40:
        color = "#4A90D9"
    else:
        color = "#6B6E73"
    return f'<span style="color:{color};font-weight:600">{score:.0f}</span>'


def _render_card(offer: Offer) -> None:
    """Render a single offer card inside a container."""
    with st.container(border=True):
        title = offer.these_titre_anglais or offer.these_titre or f"Offer #{offer.id}"
        if len(title) > 80:
            title = title[:77] + "..."

        # ID + score row
        score_html = _score_indicator(offer.match_score)
        st.markdown(
            f'<div style="display:flex;justify-content:space-between;align-items:center">'
            f'<span style="color:#4A4B4D;font-size:0.75rem">#{offer.id}</span>'
            f'<span style="font-size:0.85rem">{score_html}</span>'
            f"</div>",
            unsafe_allow_html=True,
        )

        # Title
        st.markdown(
            f'<p style="color:#C1C2C5;font-size:0.85rem;margin:4px 0 0 0;'
            f'font-weight:500;line-height:1.3">{title}</p>',
            unsafe_allow_html=True,
        )

        # Progress bar
        st.markdown(_progress_bar(offer.status), unsafe_allow_html=True)

        # Metadata
        parts = []
        if offer.etablissement_ville:
            parts.append(offer.etablissement_ville)
        if offer.date_limite_candidature:
            parts.append(str(offer.date_limite_candidature))
        if parts:
            st.markdown(
                f'<p style="color:#4A4B4D;font-size:0.72rem;margin:0">'
                f'{" &middot; ".join(parts)}</p>',
                unsafe_allow_html=True,
            )

        if st.button("View", key=f"view_{offer.id}", use_container_width=True):
            st.session_state["selected_offer_id"] = offer.id
            st.switch_page(st.session_state["pages"]["offer_detail"])


def dashboard_page() -> None:
    inject_theme()

    st.markdown(
        '<h2 style="color:#C1C2C5;font-weight:600;margin-bottom:0">PhD Agent</h2>',
        unsafe_allow_html=True,
    )

    # --- Pipeline buttons ---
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

    # --- Search & Filters ---
    search_col, city_col, domain_col, score_col = st.columns([3, 1, 1, 1])

    all_offers_flat = [o for offers in grouped.values() for o in offers]
    cities = sorted({o.etablissement_ville for o in all_offers_flat if o.etablissement_ville})
    domains = sorted({o.domaine for o in all_offers_flat if o.domaine})

    with search_col:
        search_query = st.text_input(
            "Search",
            placeholder="Search by title, keywords, city, lab...",
            label_visibility="collapsed",
            key="search_query",
        )
    with city_col:
        selected_city = st.selectbox("City", ["All"] + cities, key="filter_city", label_visibility="collapsed")
    with domain_col:
        selected_domain = st.selectbox("Domain", ["All"] + domains, key="filter_domain", label_visibility="collapsed")
    with score_col:
        score_min = st.number_input("Min Score", min_value=0, max_value=100, value=0, key="filter_score", label_visibility="collapsed")

    grouped = filter_offers_for_display(grouped, search_query, selected_city, selected_domain, score_min)

    # --- Summary metrics ---
    total = sum(len(v) for v in grouped.values())
    cols_summary = st.columns(len(STATUS_COLUMNS) + 1)
    cols_summary[0].metric("Total", total)
    for i, (col_name, _) in enumerate(STATUS_COLUMNS.items()):
        count = len(grouped.get(col_name, []))
        cols_summary[i + 1].metric(col_name, count)

    st.markdown('<div style="height:8px"></div>', unsafe_allow_html=True)

    # --- Kanban columns ---
    cols = st.columns(len(STATUS_COLUMNS))
    for col_ui, (col_name, _) in zip(cols, STATUS_COLUMNS.items()):
        with col_ui:
            color = STATUS_COLORS.get(col_name, "#6B6E73")
            count = len(grouped.get(col_name, []))
            st.markdown(
                f'<div style="font-size:0.85rem;font-weight:600;color:{color};'
                f'padding:8px 0;border-bottom:2px solid {color};margin-bottom:8px">'
                f'{col_name} <span style="color:#4A4B4D">({count})</span></div>',
                unsafe_allow_html=True,
            )
            offers = grouped.get(col_name, [])
            for offer in offers[:MAX_CARDS]:
                _render_card(offer)
            if len(offers) > MAX_CARDS:
                st.caption(f"... and {len(offers) - MAX_CARDS} more")

    # Collapsed sections
    for col_name in COLLAPSED_COLUMNS:
        offers = grouped.get(col_name, [])
        if offers:
            with st.expander(f"{col_name} ({len(offers)})"):
                for offer in offers[:MAX_CARDS]:
                    _render_card(offer)
                if len(offers) > MAX_CARDS:
                    st.caption(f"... and {len(offers) - MAX_CARDS} more")

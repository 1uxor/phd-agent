"""Tracker page: submissions, deadline alerts, follow-ups, daily summary."""

from __future__ import annotations

import streamlit as st

from app.helpers import get_session, update_offer_status
from app.theme import inject_theme
from core.tracker import (
    TRACKING_STATUSES,
    generate_follow_up_draft,
    get_daily_summary,
    get_deadline_alerts,
    get_follow_up_due,
)


def tracker_page() -> None:
    inject_theme()
    st.markdown(
        '<h2 style="color:#C1C2C5;font-weight:600;margin-bottom:0">Tracker</h2>',
        unsafe_allow_html=True,
    )

    session = get_session()
    summary = get_daily_summary(session)

    # --- Metrics row ---
    cols = st.columns(5)
    cols[0].metric("Total Offers", summary["total_offers"])
    cols[1].metric("Today's Submissions", summary["today_submissions"])
    cols[2].metric("Deadline Alerts", summary["deadline_alerts"])
    cols[3].metric("Follow-ups Due", summary["follow_ups_due"])
    matched = summary["status_counts"].get("matched", 0)
    cols[4].metric("Matched", matched)

    st.divider()

    # --- Status breakdown ---
    with st.expander("Status Breakdown", expanded=True):
        for status, count in sorted(
            summary["status_counts"].items(), key=lambda x: -x[1]
        ):
            label = status.replace("_", " ").title()
            st.markdown(f"- **{label}**: {count}")

    # --- Deadline alerts ---
    st.subheader("Deadline Alerts")
    alerts = get_deadline_alerts(session)
    if not alerts:
        st.info("No upcoming deadline alerts.")
    else:
        for alert in alerts:
            icon = '<span style="color:#D44848">&#9679;</span>' if alert["urgent"] else '<span style="color:#D4A338">&#9679;</span>'
            with st.container(border=True):
                col1, col2 = st.columns([3, 1])
                with col1:
                    title = alert["title"] or f"Offer #{alert['offer_id']}"
                    st.markdown(f"{icon} **{title[:70]}**", unsafe_allow_html=True)
                    st.caption(
                        f"Deadline: {alert['deadline']} | "
                        f"{alert['days_left']} days left | "
                        f"Status: {alert['status']}"
                    )
                with col2:
                    if st.button("View", key=f"alert_{alert['offer_id']}"):
                        st.session_state["selected_offer_id"] = alert["offer_id"]
                        st.switch_page(st.session_state["pages"]["offer_detail"])

    st.divider()

    # --- Follow-up reminders ---
    st.subheader("Follow-up Reminders")
    follow_ups = get_follow_up_due(session)
    if not follow_ups:
        st.info("No follow-ups due.")
    else:
        for fu in follow_ups:
            with st.container(border=True):
                title = fu["title"] or f"Offer #{fu['offer_id']}"
                st.markdown(f"**{title[:70]}**")
                st.caption(
                    f"Supervisor: {fu['supervisor']} | "
                    f"Submitted: {fu['submitted']} | "
                    f"{fu['days_overdue']} days overdue"
                )

                col1, col2 = st.columns(2)
                with col1:
                    if st.button(
                        "Show Follow-up Draft",
                        key=f"fu_draft_{fu['offer_id']}",
                    ):
                        from core.models import Offer

                        offer = session.get(Offer, fu["offer_id"])
                        if offer:
                            draft = generate_follow_up_draft(offer)
                            st.text_area(
                                "Draft (copy and send manually):",
                                value=draft,
                                height=250,
                                key=f"fu_text_{fu['offer_id']}",
                            )
                with col2:
                    if st.button("View Offer", key=f"fu_view_{fu['offer_id']}"):
                        st.session_state["selected_offer_id"] = fu["offer_id"]
                        st.switch_page(st.session_state["pages"]["offer_detail"])

    st.divider()

    # --- Update tracking status ---
    st.subheader("Update Offer Status")
    with st.form("tracking_form"):
        offer_id = st.number_input("Offer ID", min_value=1, step=1)
        new_status = st.selectbox("New Status", TRACKING_STATUSES)
        submitted = st.form_submit_button("Update")
        if submitted and offer_id:
            update_offer_status(int(offer_id), new_status)
            st.success(f"Offer {int(offer_id)} updated to {new_status}")
            st.rerun()

    session.close()

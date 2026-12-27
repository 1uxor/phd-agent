"""Offer detail page with 3 tabs: Info, Application Package, Actions."""

from __future__ import annotations

import difflib

import streamlit as st

from app.components.pdf_viewer import embed_pdf
from app.helpers import (
    generate_application_package,
    get_cv_tex,
    get_offer,
    get_original_cv_tex,
    get_pdf_path,
    get_results_json,
    save_approval,
    update_offer_status,
)
from app.theme import inject_theme


def offer_detail_page() -> None:
    inject_theme()
    offer_id = st.session_state.get("selected_offer_id") or st.query_params.get("offer_id")
    if not offer_id:
        st.warning("No offer selected. Go back to the dashboard.")
        if st.button("Back to Dashboard"):
            st.switch_page(st.session_state["pages"]["dashboard"])
        return

    offer_id = int(offer_id)
    offer = get_offer(offer_id)
    if not offer:
        st.error(f"Offer {offer_id} not found.")
        return

    # Header
    title = offer.these_titre_anglais or offer.these_titre or f"Offer #{offer.id}"
    st.markdown(
        f'<h2 style="color:#C1C2C5;font-weight:600;margin-bottom:4px">{title}</h2>',
        unsafe_allow_html=True,
    )

    status_label = offer.status.replace("_", " ").title()
    score_html = f'<span style="color:#5E6AD2;font-weight:600">Score: {offer.match_score:.0f}</span>' if offer.match_score else ""
    st.markdown(
        f'<div style="display:flex;gap:12px;align-items:center;margin-bottom:12px">'
        f'<span style="background:#191A1B;border:1px solid #2A2B2D;padding:4px 12px;'
        f'border-radius:4px;font-size:0.8rem;color:#C1C2C5">{status_label}</span>'
        f'{score_html}'
        f'<span style="color:#4A4B4D;font-size:0.8rem">ID: {offer.id}</span>'
        f"</div>",
        unsafe_allow_html=True,
    )

    if st.button("Back to Dashboard", key="back_top"):
        st.switch_page(st.session_state["pages"]["dashboard"])

    results = get_results_json(offer_id)

    # --- Tabs ---
    tab_names = ["Offer Info", "Application Package", "Actions"]
    tab_info, tab_package, tab_actions = st.tabs(tab_names)

    # ==================== TAB 1: Offer Info ====================
    with tab_info:
        _render_info_tab(offer)

    # ==================== TAB 2: Application Package ====================
    with tab_package:
        _render_package_tab(offer_id, results)

    # ==================== TAB 3: Actions ====================
    with tab_actions:
        _render_actions_tab(offer, results)


def _render_info_tab(offer) -> None:
    """Offer metadata and details."""
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**Institution:** {offer.etablissement_libelle or 'N/A'}")
        st.markdown(f"**City:** {offer.etablissement_ville or 'N/A'}")
        st.markdown(f"**Lab:** {offer.unite_recherche_libelle or 'N/A'}")
        st.markdown(f"**Doctoral School:** {offer.ecole_doctorale_libelle or 'N/A'}")
        st.markdown(f"**Domain:** {offer.domaine or 'N/A'}")
    with col2:
        supervisor = " ".join(
            filter(None, [offer.direction_these_prenom, offer.direction_these_nom])
        ) or "N/A"
        st.markdown(f"**Supervisor:** {supervisor}")
        st.markdown(f"**Email:** {offer.direction_these_email or 'N/A'}")
        st.markdown(f"**Funding:** {offer.financement_types or 'N/A'}")
        st.markdown(f"**French Level:** {offer.niveau_francais_requis or 'N/A'}")
        st.markdown(f"**English Level:** {offer.niveau_anglais_requis or 'N/A'}")

    st.markdown(f"**Deadline:** {offer.date_limite_candidature or 'N/A'}")
    st.markdown(f"**Start Date:** {offer.date_debut_these or 'N/A'}")

    if offer.mots_cles_anglais or offer.mots_cles:
        st.markdown(f"**Keywords:** {offer.mots_cles_anglais or offer.mots_cles}")

    # Expandable sections
    _expander_field("Abstract", offer.resume_anglais or offer.resume)
    _expander_field("Context", offer.contexte)
    _expander_field("Objective", offer.objectif)
    _expander_field("Methodology", offer.methode_de_travail)
    _expander_field(
        "Required Profile",
        offer.profil_recherche_anglais or offer.profil_recherche,
    )

    if offer.match_details:
        with st.expander("Match Analysis"):
            st.text(offer.match_details)

    # Links
    if offer.url_candidature:
        st.markdown(f"[Application URL]({offer.url_candidature})")
    if offer.url_infos_complementaires:
        st.markdown(f"[More Info]({offer.url_infos_complementaires})")


def _expander_field(label: str, value: str | None) -> None:
    if value:
        with st.expander(label):
            st.markdown(value)


def _render_package_tab(offer_id: int, results: dict | None) -> None:
    """Show generated application package: brief, message, PDFs, diff, critic."""
    if not results:
        st.info(
            "No application package generated yet. "
            "Run `cli apply` to generate one."
        )
        return

    # Researcher brief
    st.subheader("Researcher Brief")
    st.markdown(results.get("researcher_brief", "N/A"))

    st.divider()

    # Motivation message (read-only here)
    st.subheader("Motivation Message")
    st.text_area(
        "Message",
        value=results.get("motivation_message", ""),
        height=200,
        disabled=True,
        key="msg_readonly",
        label_visibility="collapsed",
    )

    st.divider()

    # PDFs side by side
    st.subheader("Generated Documents")
    pdf_col1, pdf_col2 = st.columns(2)
    with pdf_col1:
        st.markdown("**Adapted CV**")
        cv_path = get_pdf_path(offer_id, "cv.pdf")
        if cv_path:
            embed_pdf(cv_path)
        else:
            st.warning("CV PDF not found")
    with pdf_col2:
        st.markdown("**Aptitude Document**")
        apt_path = get_pdf_path(offer_id, "aptitude.pdf")
        if apt_path:
            embed_pdf(apt_path)
        else:
            st.warning("Aptitude PDF not found")

    st.divider()

    # CV diff
    st.subheader("CV Changes (Diff)")
    original = get_original_cv_tex()
    patched = get_cv_tex(offer_id)
    if original and patched:
        diff = difflib.unified_diff(
            original.splitlines(),
            patched.splitlines(),
            fromfile="original cv",
            tofile="adapted cv",
            lineterm="",
        )
        diff_text = "\n".join(diff)
        if diff_text:
            st.code(diff_text, language="diff")
        else:
            st.info("No differences found.")
    else:
        st.info("Cannot show diff (original or patched CV not found).")

    patches = results.get("cv_patches", [])
    if patches:
        st.caption(f"Sections modified: {', '.join(patches)}")

    st.divider()

    # Critic report
    st.subheader("Critic Report")
    if results.get("critic_pass"):
        st.success("All checks passed")
    else:
        issues = results.get("critic_issues", [])
        if issues:
            for issue in issues:
                st.error(f"- {issue}")
        else:
            st.warning("Critic did not pass (no details available)")


def _render_actions_tab(offer, results: dict | None) -> None:
    """Approval actions: approve, edit, regenerate, reject."""
    actionable = offer.status in ("to_approve", "needs_manual", "matched")

    # Generate application package (direct core calls, bypasses LangGraph interrupt)
    if offer.status == "matched" and not results:
        if st.button("Generate Application Package", type="primary", use_container_width=True):
            st.session_state["_run_apply"] = offer.id
        if st.session_state.pop("_run_apply", None) == offer.id:
            with st.spinner("Running Researcher → Writer → Critic ..."):
                result = generate_application_package(offer.id)
            if result.get("error"):
                st.error(f"Failed: {result['error']}")
            else:
                st.success("Application package generated!")
            st.rerun()
        st.divider()

    if not actionable:
        st.info(f"This offer has status **{offer.status}** -- no actions available.")
        # Manual override
        with st.expander("Manual status override"):
            new_status = st.selectbox(
                "Change status to:",
                ["matched", "to_approve", "approved", "rejected"],
                key="manual_status",
            )
            if st.button("Update status", key="manual_update"):
                update_offer_status(offer.id, new_status)
                st.success(f"Status updated to {new_status}")
                st.rerun()
        return

    if not results:
        st.warning(
            "No application package generated. "
            "Run `cli apply` first, then come back to approve."
        )
        return

    # Editable message
    st.subheader("Motivation Message")
    edited_message = st.text_area(
        "Edit the message before approving:",
        value=results.get("motivation_message", ""),
        height=250,
        key="edit_msg",
    )

    # Comment
    comment = st.text_area(
        "Comment (optional, used when regenerating):",
        height=100,
        key="action_comment",
    )

    st.divider()

    # Action buttons
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        if st.button("Approve", type="primary", use_container_width=True):
            original_msg = results.get("motivation_message", "")
            msg_edited = edited_message != original_msg
            save_approval(
                offer.id,
                "approve_edited" if msg_edited else "approve",
                comment,
                edited_message if msg_edited else None,
            )
            update_offer_status(offer.id, "approved")
            st.success("Approved!")
            st.rerun()

    with col2:
        if st.button("Regenerate", use_container_width=True):
            save_approval(offer.id, "regenerate", comment)
            update_offer_status(offer.id, "matched")
            st.warning("Reset to matched. Re-run `cli apply` to regenerate.")
            st.rerun()

    with col3:
        if st.button("Reject", use_container_width=True):
            save_approval(offer.id, "reject", comment)
            update_offer_status(offer.id, "rejected")
            st.error("Rejected.")
            st.rerun()

    with col4:
        if st.button("Back to Dashboard", key="back_actions", use_container_width=True):
            st.switch_page(st.session_state["pages"]["dashboard"])

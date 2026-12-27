"""LangGraph node functions for the 9-step pipeline."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from langgraph.types import interrupt
from sqlmodel import Session

from agent.state import PipelineState
from core.db import get_session, init_db
from core.filter import filter_offers
from core.models import AgentLog, Offer
from core.scout import scout


def _log(session: Session, run_id: str, node: str, offer_id: int | None,
         status: str, message: str, duration: float = 0, tokens: int = 0) -> None:
    """Write an entry to the agent_logs table."""
    session.add(AgentLog(
        run_id=run_id,
        node=node,
        offer_id=offer_id,
        status=status,
        message=message,
        duration_s=duration,
        tokens_used=tokens,
        created_at=datetime.now(UTC),
    ))
    session.commit()


def scout_node(state: PipelineState) -> dict[str, Any]:
    """Node 1: Fetch all offers from API and upsert into SQLite."""
    init_db()
    t0 = time.time()
    with get_session() as session:
        stats = scout(session)
        _log(session, "refresh", "scout", None, "success",
             f"Fetched {stats['total_fetched']}, new={stats['new']}, updated={stats['updated']}",
             time.time() - t0)
    return {"scout_stats": stats}


def filter_node(state: PipelineState) -> dict[str, Any]:
    """Node 2: Drop ineligible offers (pure Python, no LLM)."""
    t0 = time.time()
    with get_session() as session:
        stats = filter_offers(session)
        _log(session, "refresh", "filter", None, "success",
             f"Eligible={stats['eligible']}, filtered={stats['filtered_out']}",
             time.time() - t0)
    return {"filter_stats": stats}


def matcher_node(state: PipelineState) -> dict[str, Any]:
    """Node 3: TF-IDF similarity + LLM judge."""
    from core.matching import match_offers

    t0 = time.time()
    with get_session() as session:
        stats = match_offers(session)
        _log(session, "refresh", "matcher", None, "success",
             f"Matched={stats['matched']}, low_match={stats['low_match']}",
             time.time() - t0)
    return {"match_stats": stats}


def researcher_node(state: PipelineState) -> dict[str, Any]:
    """Node 4: Build supervisor & lab brief from public academic sources."""
    from core.researcher import research_supervisor

    offer_id = state.get("offer_id")
    if not offer_id:
        return {"researcher_brief": "No offer selected.", "researcher_sources": []}

    t0 = time.time()
    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            return {"researcher_brief": f"Offer {offer_id} not found.", "researcher_sources": []}

        print(f"  [Researcher] Offer {offer_id}: {offer.these_titre_anglais or offer.these_titre}")
        result = research_supervisor(offer)
        _log(session, f"apply_{offer_id}", "researcher", offer_id, "success",
             f"Found {len(result['publications'])} pubs, {len(result['theses'])} theses",
             time.time() - t0)

    return {
        "researcher_brief": result["brief"],
        "researcher_sources": result["facts"],
    }


def writer_node(state: PipelineState) -> dict[str, Any]:
    """Node 5: Produce application package (CV patch, message, aptitude doc)."""
    from core.writer import write_application_package

    offer_id = state.get("offer_id")
    if not offer_id:
        return {"cv_patch": {}, "motivation_message": "", "aptitude_doc_path": "", "cv_pdf_path": ""}

    researcher_brief = state.get("researcher_brief", "")
    critic_feedback = ""
    if state.get("critic_issues"):
        critic_feedback = "; ".join(state["critic_issues"])

    t0 = time.time()
    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            return {"cv_patch": {}, "motivation_message": "", "aptitude_doc_path": "", "cv_pdf_path": ""}

        print(f"  [Writer] Generating package for offer {offer_id}...")
        result = write_application_package(offer, researcher_brief, critic_feedback)

        _log(session, f"apply_{offer_id}", "writer", offer_id, "success",
             f"CV patches: {list(result['cv_patches'].keys())}, msg: {len(result['motivation_message'])} chars",
             time.time() - t0)

    return {
        "cv_patch": result["cv_patches"],
        "motivation_message": result["motivation_message"],
        "aptitude_doc_path": result["aptitude_pdf_path"],
        "cv_pdf_path": result["cv_pdf_path"],
        "cv_tex": result["cv_tex"],
        "aptitude_tex": result["aptitude_tex"],
    }


def critic_node(state: PipelineState) -> dict[str, Any]:
    """Node 6: Anti-hallucination checks + format validation."""
    from core.critic import critique_package

    offer_id = state.get("offer_id")
    if not offer_id:
        return {"critic_pass": True, "critic_issues": []}

    t0 = time.time()
    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            return {"critic_pass": False, "critic_issues": ["Offer not found"]}

        print(f"  [Critic] Checking package for offer {offer_id}...")
        result = critique_package(
            offer=offer,
            cv_tex=state.get("cv_tex", ""),
            cv_pdf_path=state.get("cv_pdf_path", ""),
            aptitude_pdf_path=state.get("aptitude_doc_path", ""),
            motivation_message=state.get("motivation_message", ""),
            researcher_brief=state.get("researcher_brief", ""),
        )

        loops = state.get("critic_loops", 0) + 1
        _log(session, f"apply_{offer_id}", "critic", offer_id,
             "pass" if result["pass"] else "fail",
             f"Loop {loops}: {len(result['issues'])} issues",
             time.time() - t0)

    return {
        "critic_pass": result["pass"],
        "critic_issues": result["issues"],
        "critic_loops": loops,
    }


def human_approval_node(state: PipelineState) -> dict[str, Any]:
    """Node 7: Human-in-the-loop approval via LangGraph interrupt."""
    offer_id = state.get("offer_id")

    # If critic failed after max loops, mark as needs_manual
    if not state.get("critic_pass") and state.get("critic_loops", 0) >= 2:
        with get_session() as session:
            if offer_id:
                from core.status import transition_status

                transition_status(session, offer_id, "needs_manual", "critic", "max loops reached")
                session.commit()

    value = interrupt({
        "offer_id": offer_id,
        "action_required": "Review the application package and approve, reject, or regenerate.",
        "cv_pdf_path": state.get("cv_pdf_path", ""),
        "aptitude_doc_path": state.get("aptitude_doc_path", ""),
        "motivation_message": state.get("motivation_message", ""),
        "critic_pass": state.get("critic_pass", False),
        "critic_issues": state.get("critic_issues", []),
        "researcher_brief": state.get("researcher_brief", ""),
    })

    action = value.get("action", "reject") if isinstance(value, dict) else "reject"
    comment = value.get("comment", "") if isinstance(value, dict) else ""

    # Update offer status
    if offer_id:
        with get_session() as session:
            from core.status import transition_status

            if action == "approve":
                transition_status(session, offer_id, "approved", "human", comment)
            elif action == "reject":
                transition_status(session, offer_id, "rejected", "human", comment)
            session.commit()

    return {
        "approved": action == "approve",
        "approval_action": action,
        "approval_comment": comment,
    }


def submitter_node(state: PipelineState) -> dict[str, Any]:
    """Node 8: Submit application via Playwright (dry-run by default)."""
    from core.submitter import submit_offer

    offer_id = state.get("offer_id")
    if not state.get("approved"):
        return {"submission_status": "skipped_not_approved"}

    if not offer_id:
        return {"submission_status": "submit_failed", "submission_screenshot": ""}

    t0 = time.time()
    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            return {"submission_status": "submit_failed", "submission_screenshot": ""}

        result = submit_offer(offer)

        # Update offer status
        from core.status import transition_status

        if result.status == "submitted":
            transition_status(session, offer_id, "submitted", "submitter", result.message)
        elif result.status == "needs_manual":
            transition_status(session, offer_id, "needs_manual", "submitter", result.message)
        elif result.status == "submit_failed":
            transition_status(session, offer_id, "submit_failed", "submitter", result.message)
        session.commit()

        _log(session, f"apply_{offer_id}", "submitter", offer_id,
             "success" if result.status in ("submitted", "dry_run_success") else "error",
             result.message,
             time.time() - t0)

    return {
        "submission_status": result.status,
        "submission_screenshot": result.screenshot_before,
    }


def tracker_node(state: PipelineState) -> dict[str, Any]:
    """Node 9: Record submission, compute follow-up dates."""
    from core.tracker import track_offer

    offer_id = state.get("offer_id")
    if not offer_id:
        return {"tracker_info": {}}

    t0 = time.time()
    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            return {"tracker_info": {}}

        tracker_info = track_offer(offer)

        _log(session, f"apply_{offer_id}", "tracker", offer_id, "success",
             f"Tracking: status={offer.status}, follow_up={tracker_info.get('follow_up_date')}",
             time.time() - t0)

    return {"tracker_info": tracker_info}

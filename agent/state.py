"""LangGraph state definition for the PhD agent pipeline."""

from __future__ import annotations

from typing import Any

from langgraph.graph import MessagesState


class PipelineState(MessagesState):
    """State shared across all nodes in the pipeline."""

    # Pipeline mode: "refresh" (Scout→Filter→Matcher) or "apply" (per-offer)
    mode: str = "refresh"

    # For per-offer runs
    offer_id: int | None = None

    # Scout results
    scout_stats: dict[str, Any] = {}

    # Filter results
    filter_stats: dict[str, Any] = {}

    # Matcher results
    match_stats: dict[str, Any] = {}

    # Researcher brief (per-offer)
    researcher_brief: str = ""
    researcher_sources: list[dict[str, str]] = []

    # Writer outputs (per-offer)
    cv_patch: dict[str, Any] = {}
    cv_tex: str = ""
    cv_pdf_path: str = ""
    motivation_message: str = ""
    aptitude_tex: str = ""
    aptitude_doc_path: str = ""

    # Critic results
    critic_pass: bool = False
    critic_issues: list[str] = []
    critic_loops: int = 0

    # Human approval
    approved: bool = False
    approval_action: str = ""  # approve, reject, regenerate
    approval_comment: str = ""

    # Submitter results
    submission_status: str = ""
    submission_screenshot: str = ""

    # Tracker
    tracker_info: dict[str, Any] = {}

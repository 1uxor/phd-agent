"""LangGraph StateGraph definition for the 9-step PhD agent pipeline."""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from agent.nodes import (
    critic_node,
    filter_node,
    human_approval_node,
    matcher_node,
    researcher_node,
    scout_node,
    submitter_node,
    tracker_node,
    writer_node,
)
from agent.state import PipelineState


def _route_after_matcher(state: PipelineState) -> str:
    """After matcher, end if this is a refresh run."""
    if state.get("mode") == "refresh":
        return END
    return "researcher"


def _route_after_critic(state: PipelineState) -> str:
    """After critic, loop back to writer if issues found (max 2 loops)."""
    if state.get("critic_pass"):
        return "human_approval"
    if state.get("critic_loops", 0) < 2:
        return "writer"
    return "human_approval"  # give up, let human see issues


def _route_after_approval(state: PipelineState) -> str:
    """After human approval, route based on action."""
    action = state.get("approval_action", "reject")
    if action == "approve":
        return "submitter"
    if action == "regenerate":
        return "writer"
    return END  # rejected


def build_refresh_graph() -> StateGraph:
    """Build the graph for Scout → Filter → Matcher (refresh mode)."""
    builder = StateGraph(PipelineState)

    builder.add_node("scout", scout_node)
    builder.add_node("filter", filter_node)
    builder.add_node("matcher", matcher_node)

    builder.set_entry_point("scout")
    builder.add_edge("scout", "filter")
    builder.add_edge("filter", "matcher")
    builder.add_edge("matcher", END)

    return builder


def build_application_graph() -> StateGraph:
    """Build the graph for per-offer application (Researcher → ... → Tracker)."""
    builder = StateGraph(PipelineState)

    builder.add_node("researcher", researcher_node)
    builder.add_node("writer", writer_node)
    builder.add_node("critic", critic_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("submitter", submitter_node)
    builder.add_node("tracker", tracker_node)

    builder.set_entry_point("researcher")
    builder.add_edge("researcher", "writer")
    builder.add_edge("writer", "critic")
    builder.add_conditional_edges("critic", _route_after_critic)
    builder.add_conditional_edges("human_approval", _route_after_approval)
    builder.add_edge("submitter", "tracker")
    builder.add_edge("tracker", END)

    return builder


def build_full_graph() -> StateGraph:
    """
    Build the complete 9-node graph.

    Scout → Filter → Matcher → Researcher → Writer → Critic → Human → Submitter → Tracker
    """
    builder = StateGraph(PipelineState)

    # All 9 nodes
    builder.add_node("scout", scout_node)
    builder.add_node("filter", filter_node)
    builder.add_node("matcher", matcher_node)
    builder.add_node("researcher", researcher_node)
    builder.add_node("writer", writer_node)
    builder.add_node("critic", critic_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("submitter", submitter_node)
    builder.add_node("tracker", tracker_node)

    # Edges
    builder.set_entry_point("scout")
    builder.add_edge("scout", "filter")
    builder.add_edge("filter", "matcher")
    builder.add_conditional_edges("matcher", _route_after_matcher)
    builder.add_edge("researcher", "writer")
    builder.add_edge("writer", "critic")
    builder.add_conditional_edges("critic", _route_after_critic)
    builder.add_conditional_edges("human_approval", _route_after_approval)
    builder.add_edge("submitter", "tracker")
    builder.add_edge("tracker", END)

    return builder


def compile_refresh_graph():
    """Compile the refresh graph (no checkpointer needed for simple runs)."""
    return build_refresh_graph().compile()


def compile_application_graph(checkpointer=None):
    """Compile the application graph with optional checkpointer for interrupt/resume."""
    return build_application_graph().compile(checkpointer=checkpointer)


def compile_full_graph(checkpointer=None):
    """Compile the full 9-node graph."""
    return build_full_graph().compile(checkpointer=checkpointer)

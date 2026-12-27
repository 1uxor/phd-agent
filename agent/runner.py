"""Graph runner: invoke LangGraph pipelines and populate agent_logs."""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

from dotenv import load_dotenv

from agent.graph import compile_application_graph, compile_refresh_graph
from core.db import get_session, init_db
from core.models import AgentLog

# Load .env early so LANGCHAIN_TRACING_V2 / LANGCHAIN_API_KEY are set
# before any LangGraph compilation or invocation.
load_dotenv()


def run_refresh() -> dict[str, Any]:
    """Run Scout -> Filter -> Matcher via LangGraph.

    Returns the final PipelineState dict with scout_stats, filter_stats, match_stats.
    """
    init_db()
    graph = compile_refresh_graph()

    print("=" * 60)
    print("RUNNING REFRESH PIPELINE (LangGraph)")
    print("  Scout -> Filter -> Matcher")
    print("=" * 60)

    t0 = time.time()
    result = graph.invoke({"mode": "refresh"})
    elapsed = time.time() - t0

    print(f"\nRefresh pipeline completed in {elapsed:.1f}s")
    if result.get("scout_stats"):
        s = result["scout_stats"]
        print(f"  Scout: {s.get('total_fetched', 0)} fetched, {s.get('new', 0)} new")
    if result.get("filter_stats"):
        f = result["filter_stats"]
        print(f"  Filter: {f.get('eligible', 0)} eligible, {f.get('filtered_out', 0)} filtered")
    if result.get("match_stats"):
        m = result["match_stats"]
        print(f"  Matcher: {m.get('matched', 0)} matched, {m.get('low_match', 0)} low")

    return result


def run_application(offer_id: int) -> dict[str, Any]:
    """Run Researcher -> Writer -> Critic for a single offer via LangGraph.

    The graph will run until it hits the human_approval interrupt node.
    Returns the state at the point of interruption (or completion if approval
    was already provided via resume).
    """
    from langgraph.checkpoint.sqlite import SqliteSaver

    init_db()

    db_path = "data/checkpoints.db"
    thread_id = f"apply_{offer_id}_{uuid.uuid4().hex[:8]}"

    print("=" * 60)
    print(f"RUNNING APPLICATION PIPELINE (LangGraph) -- Offer {offer_id}")
    print("  Researcher -> Writer -> Critic -> [Human Approval]")
    print("=" * 60)

    t0 = time.time()

    with SqliteSaver.from_conn_string(db_path) as checkpointer:
        graph = compile_application_graph(checkpointer=checkpointer)
        config = {"configurable": {"thread_id": thread_id}}

        try:
            result = graph.invoke(
                {"mode": "apply", "offer_id": offer_id},
                config=config,
            )
        except Exception as exc:  # noqa: BLE001
            elapsed = time.time() - t0
            # Log failure
            with get_session() as session:
                session.add(AgentLog(
                    run_id=thread_id,
                    node="pipeline",
                    offer_id=offer_id,
                    status="error",
                    message=str(exc)[:500],
                    duration_s=elapsed,
                ))
                session.commit()
            print(f"\nPipeline failed after {elapsed:.1f}s: {exc}")
            return {"error": str(exc), "offer_id": offer_id}

    elapsed = time.time() - t0
    print(f"\nApplication pipeline completed in {elapsed:.1f}s")

    if result.get("critic_pass"):
        print("  Critic: PASS -- ready for human approval")
    else:
        issues = result.get("critic_issues", [])
        print(f"  Critic: {len(issues)} issues found")

    return result

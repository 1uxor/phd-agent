"""CLI entry point: uv run python -m core.cli <command>"""

from __future__ import annotations

import sys
import time

from core.db import get_session, init_db
from core.filter import filter_offers
from core.scout import scout


def cmd_refresh() -> None:
    """Run Scout + Filter pipeline."""
    init_db()

    print("=" * 60)
    print("SCOUT: Fetching offers from doctorat.gouv.fr")
    print("=" * 60)

    t0 = time.time()
    with get_session() as session:
        scout_stats = scout(session)
    t1 = time.time()

    print(f"\nScout done in {t1 - t0:.1f}s")
    print(f"  Total fetched: {scout_stats['total_fetched']}")
    print(f"  New:           {scout_stats['new']}")
    print(f"  Updated:       {scout_stats['updated']}")
    print(f"  Unchanged:     {scout_stats['unchanged']}")

    print("\n" + "=" * 60)
    print("FILTER: Applying eligibility rules")
    print("=" * 60)

    t2 = time.time()
    with get_session() as session:
        filter_stats = filter_offers(session)
    t3 = time.time()

    print(f"\nFilter done in {t3 - t2:.1f}s")
    print(f"  Total checked: {filter_stats['total']}")
    print(f"  Eligible:      {filter_stats['eligible']}")
    print(f"  Filtered out:  {filter_stats['filtered_out']}")

    if filter_stats["reasons"]:
        print("\n  Exclusion reasons:")
        for reason, count in sorted(filter_stats["reasons"].items(), key=lambda x: -x[1]):
            print(f"    {count:>4}  {reason}")

    print(f"\nTotal time: {t3 - t0:.1f}s")


def cmd_match() -> None:
    """Run Matcher on eligible offers (requires MISTRAL_API_KEY in .env)."""
    from dotenv import load_dotenv

    load_dotenv()
    init_db()

    from core.matching import match_offers

    print("=" * 60)
    print("MATCHER: Embedding similarity + LLM judge")
    print("=" * 60)

    t0 = time.time()
    with get_session() as session:
        stats = match_offers(session)
    t1 = time.time()

    print(f"\nMatcher done in {t1 - t0:.1f}s")
    print(f"  Total eligible: {stats['total_eligible']}")
    print(f"  Judged (top):   {stats.get('judged', 0)}")
    print(f"  Matched:        {stats['matched']}")
    print(f"  Low match:      {stats['low_match']}")

    top = stats.get("top_matches", [])
    if top:
        print(f"\n{'='*60}")
        print(f"TOP {min(15, len(top))} MATCHES")
        print(f"{'='*60}")
        for i, m in enumerate(top[:15]):
            score_bar = "#" * (m["score"] // 5) + "." * (20 - m["score"] // 5)
            print(f"\n  {i + 1:>2}. [{m['score']:>3}] [{score_bar}]")
            print(f"      {m['title']}")
            print(f"      Lab: {m['lab'] or 'N/A'} | City: {m['city'] or 'N/A'}")
            print(f"      TF-IDF sim: {m.get('tfidf_similarity', m.get('embed_similarity', 0)):.3f}")
            print(f"      Pitch: {m['pitch']}")
            if m["gaps"]:
                print(f"      Gaps: {', '.join(m['gaps'][:3])}")


def cmd_apply(offer_id: int) -> None:
    """Run Researcher + Writer + Critic for a single offer."""
    import json

    from dotenv import load_dotenv

    load_dotenv()
    init_db()

    from core.critic import critique_package
    from core.models import Offer
    from core.researcher import research_supervisor
    from core.writer import write_application_package

    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            print(f"Offer {offer_id} not found in database.")
            sys.exit(1)

        print("=" * 60)
        print(f"APPLY: {offer.these_titre_anglais or offer.these_titre}")
        print(f"Lab: {offer.unite_recherche_libelle} | City: {offer.etablissement_ville}")
        print("=" * 60)

        # Step 1: Researcher
        print("\n[1/3] RESEARCHER")
        t0 = time.time()
        research = research_supervisor(offer)
        print(f"  Done in {time.time() - t0:.1f}s")
        print(f"\n  Brief:\n  {research['brief']}\n")

        # Step 2: Writer (with Critic loop)
        max_loops = 3
        critic_feedback = ""

        for loop in range(max_loops):
            print(f"\n[2/3] WRITER (loop {loop + 1}/{max_loops})")
            t1 = time.time()
            package = write_application_package(offer, research["brief"], critic_feedback)
            print(f"  Done in {time.time() - t1:.1f}s")
            print(f"  CV PDF:      {package['cv_pdf_path']}")
            print(f"  Aptitude PDF: {package['aptitude_pdf_path']}")
            print(f"  Message ({len(package['motivation_message'].split())} words):")
            print(f"  {package['motivation_message'][:300]}...")

            # Step 3: Critic
            print(f"\n[3/3] CRITIC (loop {loop + 1}/{max_loops})")
            t2 = time.time()
            critic_result = critique_package(
                offer=offer,
                cv_tex=package["cv_tex"],
                cv_pdf_path=package["cv_pdf_path"],
                aptitude_pdf_path=package["aptitude_pdf_path"],
                motivation_message=package["motivation_message"],
                researcher_brief=research["brief"],
            )
            print(f"  Done in {time.time() - t2:.1f}s")

            if critic_result["pass"]:
                print("\n  CRITIC: PASS")
                from core.status import transition_status

                transition_status(session, offer.id, "to_approve", "critic", "all checks passed")
                session.commit()
                break

            print(f"\n  CRITIC: FAIL ({len(critic_result['issues'])} issues)")
            for issue in critic_result["issues"]:
                print(f"    - {issue}")

            if loop < max_loops - 1:
                critic_feedback = "; ".join(critic_result["issues"])
                print("  Sending feedback to Writer for retry...")
            else:
                print("  Max loops reached. Marking as needs_manual.")
                from core.status import transition_status

                transition_status(session, offer.id, "needs_manual", "critic", "; ".join(critic_result["issues"]))
                session.commit()

        # Show diff summary
        if package.get("cv_patches"):
            print(f"\n{'='*60}")
            print("CV PATCHES APPLIED")
            print(f"{'='*60}")
            for section, content in package["cv_patches"].items():
                lines = content.strip().splitlines()
                print(f"  [{section}]: {len(lines)} lines")

        # Save results summary
        results_path = f"data/cv/generated/{offer_id}/results.json"
        results = {
            "offer_id": offer_id,
            "title": offer.these_titre_anglais or offer.these_titre,
            "researcher_brief": research["brief"],
            "cv_patches": list(package.get("cv_patches", {}).keys()),
            "motivation_message": package["motivation_message"],
            "cv_pdf_path": package["cv_pdf_path"],
            "aptitude_pdf_path": package["aptitude_pdf_path"],
            "critic_pass": critic_result["pass"],
            "critic_issues": critic_result["issues"],
        }
        from pathlib import Path

        Path(results_path).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nResults saved to {results_path}")


def cmd_submit(offer_id: int) -> None:
    """Run Submitter for a single approved offer (dry-run by default)."""
    from dotenv import load_dotenv

    load_dotenv()
    init_db()

    from core.models import Offer
    from core.submitter import submit_offer

    with get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            print(f"Offer {offer_id} not found in database.")
            sys.exit(1)

        print("=" * 60)
        print(f"SUBMIT: {offer.these_titre_anglais or offer.these_titre}")
        print(f"Status: {offer.status} | Online: {offer.candidature_en_ligne_possible}")
        print("=" * 60)

        t0 = time.time()
        result = submit_offer(offer)
        elapsed = time.time() - t0

        print(f"\nResult: {result.status} ({elapsed:.1f}s)")
        print(f"  Message: {result.message}")
        if result.screenshot_before:
            print(f"  Screenshot (before): {result.screenshot_before}")
        if result.screenshot_after:
            print(f"  Screenshot (after):  {result.screenshot_after}")

        # Update offer status in DB
        if result.status in ("submitted", "needs_manual", "submit_failed"):
            offer.status = result.status
            session.commit()
            print(f"  Offer status updated to: {result.status}")


def cmd_tracker() -> None:
    """Show daily summary: status counts, deadline alerts, follow-up reminders."""
    init_db()

    from core.models import Offer
    from core.tracker import generate_follow_up_draft, get_daily_summary

    with get_session() as session:
        summary = get_daily_summary(session)

    print("=" * 60)
    print(f"DAILY SUMMARY — {summary['date']}")
    print("=" * 60)

    print(f"\nTotal offers: {summary['total_offers']}")
    print(f"Today's submissions: {summary['today_submissions']}")
    print("\nStatus breakdown:")
    for status, count in sorted(summary["status_counts"].items(), key=lambda x: -x[1]):
        print(f"  {status:>20}: {count}")

    if summary["alerts"]:
        print(f"\nDEADLINE ALERTS ({summary['deadline_alerts']} offers):")
        for alert in summary["alerts"]:
            urgent = " URGENT" if alert["urgent"] else ""
            print(f"  [{alert['days_left']}d left{urgent}] {alert['title'][:60]}")
            print(f"    Status: {alert['status']} | Deadline: {alert['deadline']}")

    if summary["follow_ups"]:
        print(f"\nFOLLOW-UP DUE ({summary['follow_ups_due']}):")
        for fu in summary["follow_ups"]:
            print(f"  [{fu['days_overdue']}d overdue] {fu['title'][:60]}")
            print(f"    Supervisor: {fu['supervisor']} | Submitted: {fu['submitted']}")

    if not summary["alerts"] and not summary["follow_ups"]:
        print("\nNo urgent actions needed.")

    # Generate follow-up draft if requested
    if len(sys.argv) > 2 and sys.argv[2] == "followup":
        if len(sys.argv) < 4:
            print("\nUsage: python -m core.cli tracker followup <offer_id>")
            return
        offer_id = int(sys.argv[3])
        with get_session() as session:
            offer = session.get(Offer, offer_id)
            if offer:
                draft = generate_follow_up_draft(offer)
                print(f"\n{'='*60}")
                print(f"FOLLOW-UP DRAFT (offer {offer_id})")
                print(f"{'='*60}")
                print(draft)
            else:
                print(f"\nOffer {offer_id} not found.")


def cmd_graph() -> None:
    """Print the Mermaid graph diagram."""
    from agent.graph import build_full_graph

    graph = build_full_graph().compile()
    print(graph.get_graph().draw_mermaid())


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python -m core.cli <command>")
        print("Commands: refresh, match, apply <offer_id>, submit <offer_id>, tracker, run, codegen, graph, probe")
        sys.exit(1)

    command = sys.argv[1]
    if command == "refresh":
        cmd_refresh()
    elif command == "match":
        cmd_match()
    elif command == "apply":
        if len(sys.argv) < 3:
            print("Usage: python -m core.cli apply <offer_id>")
            sys.exit(1)
        cmd_apply(int(sys.argv[2]))
    elif command == "submit":
        if len(sys.argv) < 3:
            print("Usage: python -m core.cli submit <offer_id>")
            sys.exit(1)
        cmd_submit(int(sys.argv[2]))
    elif command == "tracker":
        cmd_tracker()
    elif command == "run":
        subcmd = sys.argv[2] if len(sys.argv) > 2 else ""
        if subcmd == "refresh":
            from dotenv import load_dotenv

            from agent.runner import run_refresh
            load_dotenv()
            run_refresh()
        elif subcmd == "apply":
            if len(sys.argv) < 4:
                print("Usage: python -m core.cli run apply <offer_id>")
                sys.exit(1)
            from dotenv import load_dotenv

            from agent.runner import run_application
            load_dotenv()
            run_application(int(sys.argv[3]))
        else:
            print("Usage: python -m core.cli run <refresh|apply <offer_id>>")
            sys.exit(1)
    elif command == "graph":
        cmd_graph()
    elif command == "codegen":
        import subprocess

        url = sys.argv[2] if len(sys.argv) > 2 else "https://app.doctorat.gouv.fr"
        print(f"Launching Playwright codegen for: {url}")
        print("Navigate to an offer page, find the contact form, and note the selectors.")
        subprocess.run(
            ["python", "-m", "uv", "run", "playwright", "codegen", url],
            check=False,
        )
    elif command == "probe":
        from scripts.probe_api import main as probe_main

        probe_main()
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()

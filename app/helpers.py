"""Database query helpers and file utilities for the Streamlit UI."""

from __future__ import annotations

import json
from pathlib import Path

from sqlmodel import Session, select

from core.db import init_db
from core.models import AgentLog, Offer, StatusHistory

GENERATED_DIR = Path(__file__).resolve().parent.parent / "data" / "cv" / "generated"
BASE_CV_PATH = Path(__file__).resolve().parent.parent / "data" / "cv" / "cv_saad_filali.tex"

# Kanban column definitions: display name -> list of DB statuses
STATUS_COLUMNS: dict[str, list[str]] = {
    "Matched": ["matched"],
    "To Approve": ["to_approve", "needs_manual"],
    "Approved": ["approved"],
    "Rejected": ["rejected"],
    "Eligible": ["eligible"],
    "New": ["new"],
}

COLLAPSED_COLUMNS: dict[str, list[str]] = {
    "Filtered Out": ["filtered_out", "low_match"],
}

STATUS_COLORS: dict[str, str] = {
    "Matched": "#5E6AD2",
    "To Approve": "#D4A338",
    "Approved": "#3BA676",
    "Rejected": "#D44848",
    "Eligible": "#4A90D9",
    "New": "#6B6E73",
    "Filtered Out": "#4A4B4D",
}


def filter_offers_for_display(
    grouped: dict[str, list[Offer]],
    search: str = "",
    city: str = "All",
    domain: str = "All",
    min_score: int = 0,
) -> dict[str, list[Offer]]:
    """Apply search/filter criteria to grouped offers."""
    result: dict[str, list[Offer]] = {}
    search_lower = search.lower().strip()

    for col_name, offers in grouped.items():
        filtered = []
        for o in offers:
            if min_score > 0 and (o.match_score or 0) < min_score:
                continue
            if city != "All" and o.etablissement_ville != city:
                continue
            if domain != "All" and o.domaine != domain:
                continue
            if search_lower:
                searchable = " ".join(
                    filter(
                        None,
                        [
                            o.these_titre,
                            o.these_titre_anglais,
                            o.mots_cles,
                            o.mots_cles_anglais,
                            o.etablissement_ville,
                            o.unite_recherche_libelle,
                            o.direction_these_nom,
                        ],
                    )
                ).lower()
                if search_lower not in searchable:
                    continue
            filtered.append(o)
        result[col_name] = filtered

    return result


def get_session() -> Session:
    engine = init_db()
    return Session(engine)


def get_offers_grouped() -> dict[str, list[Offer]]:
    """Query all offers and group by Kanban column."""
    session = get_session()
    all_columns = {**STATUS_COLUMNS, **COLLAPSED_COLUMNS}
    result: dict[str, list[Offer]] = {col: [] for col in all_columns}

    offers = session.exec(select(Offer)).all()
    session.close()

    # Reverse lookup
    status_to_col = {}
    for col_name, statuses in all_columns.items():
        for s in statuses:
            status_to_col[s] = col_name

    for offer in offers:
        col = status_to_col.get(offer.status)
        if col:
            result[col].append(offer)

    # Sort matched by score descending
    result["Matched"].sort(key=lambda o: o.match_score or 0, reverse=True)
    result["To Approve"].sort(key=lambda o: o.match_score or 0, reverse=True)

    return result


def get_offer(offer_id: int) -> Offer | None:
    session = get_session()
    offer = session.get(Offer, offer_id)
    session.close()
    return offer


def get_results_json(offer_id: int) -> dict | None:
    path = GENERATED_DIR / str(offer_id) / "results.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def get_pdf_path(offer_id: int, filename: str) -> Path | None:
    path = GENERATED_DIR / str(offer_id) / filename
    return path if path.exists() else None


def get_status_history(offer_id: int) -> list[StatusHistory]:
    session = get_session()
    history = session.exec(
        select(StatusHistory)
        .where(StatusHistory.offer_id == offer_id)
        .order_by(StatusHistory.created_at)  # type: ignore[union-attr]
    ).all()
    session.close()
    return list(history)


def get_cv_tex(offer_id: int) -> str | None:
    path = GENERATED_DIR / str(offer_id) / "cv.tex"
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def get_original_cv_tex() -> str | None:
    if not BASE_CV_PATH.exists():
        return None
    return BASE_CV_PATH.read_text(encoding="utf-8")


def update_offer_status(
    offer_id: int, new_status: str, changed_by: str = "human", comment: str | None = None
) -> None:
    from core.status import transition_status

    session = get_session()
    transition_status(session, offer_id, new_status, changed_by, comment)
    session.commit()
    session.close()


def save_approval(
    offer_id: int,
    action: str,
    comment: str = "",
    edited_message: str | None = None,
) -> None:
    """Write approval.json alongside results.json for audit trail."""
    out_dir = GENERATED_DIR / str(offer_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "action": action,
        "comment": comment,
    }
    if edited_message is not None:
        data["edited_message"] = edited_message
    (out_dir / "approval.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def generate_application_package(offer_id: int) -> dict:
    """Run Researcher + Writer + Critic directly (bypasses LangGraph interrupt).

    Mirrors the logic in core/cli.py cmd_apply but returns a dict for the UI.
    """
    from dotenv import load_dotenv

    load_dotenv()
    init_db()

    from core.critic import critique_package
    from core.db import get_session as core_get_session
    from core.researcher import research_supervisor
    from core.writer import write_application_package

    with core_get_session() as session:
        offer = session.get(Offer, offer_id)
        if not offer:
            return {"error": f"Offer {offer_id} not found"}

        # Step 1: Researcher
        research = research_supervisor(offer)

        # Step 2+3: Writer + Critic loop (max 3 iterations)
        max_loops = 3
        critic_feedback = ""
        package: dict = {}
        critic_result: dict = {"pass": False, "issues": []}

        for loop in range(max_loops):
            package = write_application_package(offer, research["brief"], critic_feedback)
            critic_result = critique_package(
                offer=offer,
                cv_tex=package["cv_tex"],
                cv_pdf_path=package["cv_pdf_path"],
                aptitude_pdf_path=package["aptitude_pdf_path"],
                motivation_message=package["motivation_message"],
                researcher_brief=research["brief"],
            )

            if critic_result["pass"]:
                from core.status import transition_status

                transition_status(session, offer.id, "to_approve", "critic", "all checks passed")
                session.commit()
                break

            if loop < max_loops - 1:
                critic_feedback = "; ".join(critic_result["issues"])
            else:
                from core.status import transition_status

                transition_status(session, offer.id, "needs_manual", "critic", "; ".join(critic_result["issues"]))
                session.commit()

        # Save results.json
        results = {
            "offer_id": offer_id,
            "title": offer.these_titre_anglais or offer.these_titre,
            "researcher_brief": research["brief"],
            "cv_patches": list(package.get("cv_patches", {}).keys()),
            "motivation_message": package.get("motivation_message", ""),
            "cv_pdf_path": package.get("cv_pdf_path", ""),
            "aptitude_pdf_path": package.get("aptitude_pdf_path", ""),
            "critic_pass": critic_result["pass"],
            "critic_issues": critic_result["issues"],
        }

        out_dir = GENERATED_DIR / str(offer_id)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        return results


def _load_results(offer_id: int) -> dict | None:
    """Load existing results.json for an offer."""
    path = GENERATED_DIR / str(offer_id) / "results.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _save_results(offer_id: int, results: dict) -> None:
    """Write updated results.json for an offer."""
    out_dir = GENERATED_DIR / str(offer_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def regenerate_motivation_message(offer_id: int, instruction: str) -> dict:
    """Re-run only the motivation message writer with a user instruction."""
    from dotenv import load_dotenv

    load_dotenv()

    from core.writer import generate_motivation_message

    offer = get_offer(offer_id)
    if not offer:
        return {"error": f"Offer {offer_id} not found"}

    results = _load_results(offer_id)
    if not results:
        return {"error": "No application package found. Generate one first."}

    brief = results.get("researcher_brief", "")
    new_message = generate_motivation_message(offer, brief, instruction)

    results["motivation_message"] = new_message
    _save_results(offer_id, results)
    return {"ok": True, "motivation_message": new_message}


def regenerate_cv_patches(offer_id: int, instruction: str) -> dict:
    """Re-run CV patches + recompile PDF with a user instruction."""
    from dotenv import load_dotenv

    load_dotenv()

    from core.latex import compile_offer_cv
    from core.writer import (
        SOURCE_CV_PATH,
        apply_cv_patches,
        extract_sections,
        generate_cv_patches,
    )

    offer = get_offer(offer_id)
    if not offer:
        return {"error": f"Offer {offer_id} not found"}

    results = _load_results(offer_id)
    if not results:
        return {"error": "No application package found. Generate one first."}

    brief = results.get("researcher_brief", "")
    source_cv = SOURCE_CV_PATH.read_text(encoding="utf-8")
    source_sections = extract_sections(source_cv)

    patches = generate_cv_patches(offer, source_sections, brief, instruction)
    adapted_cv = apply_cv_patches(source_cv, patches)
    cv_pdf_path = compile_offer_cv(offer.id, adapted_cv)

    results["cv_patches"] = list(patches.keys())
    results["cv_pdf_path"] = str(cv_pdf_path)
    _save_results(offer_id, results)
    return {"ok": True}


def regenerate_aptitude_doc(offer_id: int, instruction: str) -> dict:
    """Re-run aptitude document generation + recompile PDF."""
    from dotenv import load_dotenv

    load_dotenv()

    from core.latex import compile_aptitude_doc
    from core.writer import generate_aptitude_doc

    offer = get_offer(offer_id)
    if not offer:
        return {"error": f"Offer {offer_id} not found"}

    results = _load_results(offer_id)
    if not results:
        return {"error": "No application package found. Generate one first."}

    brief = results.get("researcher_brief", "")
    aptitude_tex = generate_aptitude_doc(offer, brief, instruction)
    aptitude_pdf_path = compile_aptitude_doc(offer.id, aptitude_tex)

    results["aptitude_pdf_path"] = str(aptitude_pdf_path)
    _save_results(offer_id, results)
    return {"ok": True}


def regenerate_researcher(offer_id: int) -> dict:
    """Re-run the researcher to get a fresh brief."""
    from dotenv import load_dotenv

    load_dotenv()

    from core.researcher import research_supervisor

    offer = get_offer(offer_id)
    if not offer:
        return {"error": f"Offer {offer_id} not found"}

    results = _load_results(offer_id)
    if not results:
        return {"error": "No application package found. Generate one first."}

    research = research_supervisor(offer)
    results["researcher_brief"] = research["brief"]
    _save_results(offer_id, results)
    return {"ok": True, "researcher_brief": research["brief"]}


def dispatch_coordinator_action(offer_id: int, coordinator_result: dict) -> dict:
    """Execute the coordinator's routing decision."""
    intent = coordinator_result.get("intent", "unknown")
    instruction = coordinator_result.get("instruction", "")

    dispatch = {
        "motivation_message": lambda: regenerate_motivation_message(offer_id, instruction),
        "cv_patches": lambda: regenerate_cv_patches(offer_id, instruction),
        "aptitude_doc": lambda: regenerate_aptitude_doc(offer_id, instruction),
        "researcher": lambda: regenerate_researcher(offer_id),
        "full_regeneration": lambda: generate_application_package(offer_id),
    }

    handler = dispatch.get(intent)
    if handler is None:
        return {"error": f"Unknown intent: {intent}"}
    return handler()


def get_recent_logs(limit: int = 200) -> list[AgentLog]:
    session = get_session()
    logs = session.exec(
        select(AgentLog).order_by(AgentLog.created_at.desc()).limit(limit)  # type: ignore[union-attr]
    ).all()
    session.close()
    return list(logs)


def get_logs_for_offer(offer_id: int) -> list[AgentLog]:
    session = get_session()
    logs = session.exec(
        select(AgentLog)
        .where(AgentLog.offer_id == offer_id)
        .order_by(AgentLog.created_at.asc())  # type: ignore[union-attr]
    ).all()
    session.close()
    return list(logs)

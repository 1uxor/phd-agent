"""Database query helpers and file utilities for the Streamlit UI."""

from __future__ import annotations

import json
from pathlib import Path

from sqlmodel import Session, select

from core.db import init_db
from core.models import AgentLog, Offer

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


def get_cv_tex(offer_id: int) -> str | None:
    path = GENERATED_DIR / str(offer_id) / "cv.tex"
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def get_original_cv_tex() -> str | None:
    if not BASE_CV_PATH.exists():
        return None
    return BASE_CV_PATH.read_text(encoding="utf-8")


def update_offer_status(offer_id: int, new_status: str) -> None:
    session = get_session()
    offer = session.get(Offer, offer_id)
    if offer:
        offer.status = new_status
        session.add(offer)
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
                offer.status = "to_approve"
                session.commit()
                break

            if loop < max_loops - 1:
                critic_feedback = "; ".join(critic_result["issues"])
            else:
                offer.status = "needs_manual"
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

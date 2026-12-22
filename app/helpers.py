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
    "Matched": "#2ecc71",
    "To Approve": "#f39c12",
    "Approved": "#1abc9c",
    "Rejected": "#e74c3c",
    "Eligible": "#3498db",
    "New": "#95a5a6",
    "Filtered Out": "#7f8c8d",
}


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

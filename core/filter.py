"""Filter node: drops ineligible offers using pure Python rules (no LLM)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml
from sqlmodel import Session, select

from core.models import Offer

PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.yaml"

# CEFR levels ordered
CEFR_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]


def _cefr_index(level: str | None) -> int:
    """Return the index of a CEFR level, -1 if unknown."""
    if level is None:
        return -1
    level = level.strip().upper()
    for i, l in enumerate(CEFR_ORDER):
        if level.startswith(l):
            return i
    return -1


def _load_profile() -> dict:
    if PROFILE_PATH.exists():
        return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8")) or {}
    return {}


def _check_language(required: str | None, my_level: str) -> str | None:
    """Return exclusion reason if required level is above mine."""
    if not required:
        return None
    req_idx = _cefr_index(required)
    my_idx = _cefr_index(my_level)
    if req_idx > my_idx:
        return f"Language required: {required}, mine: {my_level}"
    return None


def _check_funding(offer: Offer, excluded: list[str]) -> str | None:
    """Return exclusion reason if funding is exclusively from excluded sources."""
    if not offer.financement_types and not offer.financement_origine:
        return None
    excluded_lower = {e.lower() for e in excluded}

    # Check financement_origine
    if offer.financement_origine and offer.financement_origine.strip().lower() in excluded_lower:
        return f"Excluded funding: {offer.financement_origine}"

    # Check financement_types (comma-separated after our parsing)
    if offer.financement_types:
        types = [t.strip() for t in offer.financement_types.split(",")]
        if all(t.lower() in excluded_lower for t in types if t):
            return f"Excluded funding types: {offer.financement_types}"

    return None


def filter_offers(session: Session) -> dict:
    """
    Apply filter rules to all 'new' offers.
    Returns stats: {total, eligible, filtered_out, reasons: {reason: count}}.
    """
    profile = _load_profile()
    my_french = profile.get("french_level", "B2")
    my_english = profile.get("english_level", "B2")
    excluded_funding = profile.get("excluded_funding", [])
    today = date.today()

    stats = {"total": 0, "eligible": 0, "filtered_out": 0, "reasons": {}}

    statement = select(Offer).where(Offer.status == "new")
    offers = session.exec(statement).all()
    stats["total"] = len(offers)

    for offer in offers:
        reason = _apply_rules(offer, today, my_french, my_english, excluded_funding)

        if reason:
            from core.status import transition_status

            transition_status(session, offer.id, "filtered_out", "filter", reason)
            offer.exclusion_reason = reason
            stats["filtered_out"] += 1
            stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1
        else:
            from core.status import transition_status

            transition_status(session, offer.id, "eligible", "filter")
            stats["eligible"] += 1

    session.commit()
    return stats


def _apply_rules(
    offer: Offer,
    today: date,
    my_french: str,
    my_english: str,
    excluded_funding: list[str],
) -> str | None:
    """Return the first exclusion reason, or None if eligible."""

    # 1. Deadline passed
    if offer.date_limite_candidature and offer.date_limite_candidature < today:
        return "Deadline passed"

    # 2. Subject already attributed
    if offer.sujet_attribue and offer.sujet_attribue.lower() == "oui":
        return "Subject already attributed"

    # 3. French level too high
    fr_reason = _check_language(offer.niveau_francais_requis, my_french)
    if fr_reason:
        return fr_reason

    # 4. English level too high
    en_reason = _check_language(offer.niveau_anglais_requis, my_english)
    if en_reason:
        return en_reason

    # 5. Excluded funding
    fund_reason = _check_funding(offer, excluded_funding)
    if fund_reason:
        return fund_reason

    return None
